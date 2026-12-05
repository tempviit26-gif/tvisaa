"""
Tests for Task 1: Atomic Stock Reservation, CheckConstraint, StockMovement,
Email on_commit, Expiry Job, and Concurrent Oversell Prevention.
"""
import hashlib
import hmac
import importlib
import json
import os
import tempfile
import threading
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.apps import apps
from django.contrib.admin.sites import site as admin_site
from django.core.management import call_command
from django.db import IntegrityError, connection, connections, transaction
from django.db.models import F
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from django_q.models import Schedule
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from apps.cart.models import Cart, CartItem
from apps.orders.admin import OrderAdmin, StockMovementAdmin
from apps.orders.models import Order, OrderItem, PaymentHistory, StockMovement
from apps.orders.stock import OutOfStockError, release_stock, reserve_stock
from apps.orders.tasks import release_expired_pending_orders
from apps.orders.views import fulfill_paid_order
from apps.products.models import ProductVariant
from .helpers import (
    AuthMixin,
    make_address,
    make_cart_with_item,
    make_category,
    make_pending_order,
    make_product,
    make_variant,
    make_verified_user,
)

NO_THROTTLE = override_settings(
    REST_FRAMEWORK={
        'DEFAULT_THROTTLE_CLASSES': [],
        'DEFAULT_THROTTLE_RATES': {},
    }
)


class CheckConstraintAndMigrationTests(TransactionTestCase):
    """Test DB CheckConstraint on ProductVariant.stock and migration helpers."""

    def setUp(self):
        self.category = make_category(name='Rings-CC', slug='rings-cc')
        self.product = make_product(self.category, name='Constraint Ring')
        self.variant = make_variant(self.product, stock=2, sku='CC-SKU-001')

    def test_check_constraint_rejects_negative_stock_on_create(self):
        with self.assertRaises(IntegrityError):
            ProductVariant.objects.create(
                product=self.product,
                metal_type='18k Gold',
                price=Decimal('1000.00'),
                stock=-1,
                sku='CC-NEG-001',
            )

    def test_check_constraint_rejects_negative_stock_on_atomic_update(self):
        with self.assertRaises(IntegrityError):
            ProductVariant.objects.filter(id=self.variant.id).update(stock=F('stock') - 5)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 2)

    def test_pre_cleanup_migration_clamps_negative_stock_and_logs(self):
        if connection.vendor != 'sqlite':
            self.skipTest('SQLite-specific PRAGMA check constraint bypass')
        migration_mod = importlib.import_module(
            'apps.products.migrations.0014_variant_stock_non_negative'
        )
        # Temporarily bypass SQLite CHECK constraint to seed legacy negative stock
        with connection.cursor() as cursor:
            cursor.execute('PRAGMA ignore_check_constraints = ON;')
            try:
                neg_variant = ProductVariant.objects.create(
                    product=self.product,
                    metal_type='Silver',
                    price=Decimal('500.00'),
                    stock=-3,
                    sku='NEG-LEGACY-SKU',
                )
            finally:
                cursor.execute('PRAGMA ignore_check_constraints = OFF;')

        with self.assertLogs('apps.products', level='WARNING') as cm:
            with connection.schema_editor() as schema_editor:
                migration_mod.clamp_negative_variant_stock(apps, schema_editor)

        neg_variant.refresh_from_db()
        self.assertEqual(neg_variant.stock, 0)
        log_output = '\n'.join(cm.output)
        self.assertIn(str(neg_variant.id), log_output)
        self.assertIn('NEG-LEGACY-SKU', log_output)

    def test_backfill_stock_reserved_migration(self):
        migration_mod = importlib.import_module(
            'apps.orders.migrations.0005_task1_stock_reservation'
        )
        user = make_verified_user(email='backfill@test.com')
        address = make_address(user)

        reserved_statuses = ['payment_received', 'preparing', 'packed_shipped', 'delivered']
        unreserved_statuses = ['payment_not_received', 'payment_failed', 'cancelled', 'refunded']

        created_orders = {}
        for st in reserved_statuses + unreserved_statuses:
            created_orders[st] = Order.objects.create(
                user=user,
                address=address,
                status=st,
                subtotal_amount=Decimal('1000.00'),
                discount_amount=Decimal('0.00'),
                total_amount=Decimal('1000.00'),
                stock_reserved=False,
            )

        with connection.schema_editor() as schema_editor:
            migration_mod.backfill_stock_reserved(apps, schema_editor)

        for st in reserved_statuses:
            created_orders[st].refresh_from_db()
            self.assertTrue(created_orders[st].stock_reserved, f'Expected True for {st}')

        for st in unreserved_statuses:
            created_orders[st].refresh_from_db()
            self.assertFalse(created_orders[st].stock_reserved, f'Expected False for {st}')


class StockHelperTests(TestCase):
    """Unit tests for reserve_stock and release_stock."""

    def setUp(self):
        self.user = make_verified_user(email='stockhelper@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Bracelets', slug='bracelets')
        prod = make_product(cat, name='Diamond Bracelet')
        self.v1 = make_variant(prod, metal_type='18k Gold', stock=5, sku='SH-1')
        self.v2 = make_variant(prod, metal_type='Platinum', stock=1, sku='SH-2')

    def test_reserve_stock_rolls_back_partial_on_out_of_stock(self):
        order = Order.objects.create(
            user=self.user,
            address=self.address,
            status='payment_not_received',
            subtotal_amount=Decimal('5000.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('5000.00'),
        )
        i1 = OrderItem.objects.create(
            order=order, variant=self.v1, quantity=2, price_at_purchase=self.v1.price
        )
        i2 = OrderItem.objects.create(
            order=order, variant=self.v2, quantity=3, price_at_purchase=self.v2.price
        )

        with self.assertRaises(OutOfStockError) as ctx:
            reserve_stock([i1, i2], order=order, actor=self.user, reason='sale')

        self.assertEqual(ctx.exception.variant_id, self.v2.id)
        self.assertEqual(ctx.exception.product_name, 'Diamond Bracelet')
        self.assertEqual(ctx.exception.variant_label, 'Platinum')

        self.v1.refresh_from_db()
        self.v2.refresh_from_db()
        self.assertEqual(self.v1.stock, 5)
        self.assertEqual(self.v2.stock, 1)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_release_stock_skips_none_variant_and_records_movement(self):
        order = Order.objects.create(
            user=self.user,
            address=self.address,
            status='payment_not_received',
            subtotal_amount=Decimal('2500.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('2500.00'),
        )
        i1 = OrderItem.objects.create(
            order=order, variant=self.v1, quantity=2, price_at_purchase=self.v1.price
        )
        i_deleted = OrderItem.objects.create(
            order=order, variant=None, quantity=1, price_at_purchase=Decimal('500.00')
        )

        release_stock([i1, i_deleted], order=order, actor=self.user, reason='cancel')
        self.v1.refresh_from_db()
        self.assertEqual(self.v1.stock, 7)
        movements = list(StockMovement.objects.filter(order=order))
        self.assertEqual(len(movements), 1)
        self.assertEqual(movements[0].delta, 2)
        self.assertEqual(movements[0].reason, 'cancel')

    def test_reserve_and_release_stock_reject_non_positive_quantity(self):
        order = Order.objects.create(
            user=self.user,
            address=self.address,
            status='payment_not_received',
            subtotal_amount=Decimal('0.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('0.00'),
        )
        bad_item = OrderItem(order=order, variant=self.v1, quantity=0, price_at_purchase=self.v1.price)
        with self.assertRaises(ValueError):
            reserve_stock([bad_item], order=order, actor=self.user)
        with self.assertRaises(ValueError):
            release_stock([bad_item], order=order, actor=self.user)


@NO_THROTTLE
class CreateOrderStockTests(APITestCase, AuthMixin):
    URL = '/api/orders/create/'

    def setUp(self):
        self.user = make_verified_user(email='create-stock@test.com')
        cat = make_category(name='Earrings', slug='earrings')
        prod = make_product(cat, name='Pearl Studs')
        self.variant = make_variant(prod, metal_type='Rose Gold', stock=4, price=Decimal('1500.00'))
        self.address = make_address(self.user)
        make_cart_with_item(self.user, self.variant, quantity=2)
        self.login_as(self.user)

    @patch('apps.orders.views.get_razorpay_client')
    def test_razorpay_order_reserves_stock_and_creates_movement(self, mock_rzp):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_rzp_res_1'}
        mock_rzp.return_value = mock_client

        res = self.client.post(self.URL, {
            'address_id': str(self.address.id),
            'payment_method': 'razorpay',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        order = Order.objects.get(id=res.data['data']['order_id'])
        self.assertTrue(order.stock_reserved)
        self.assertEqual(order.status, 'payment_not_received')

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 2)

        movement = StockMovement.objects.get(order=order)
        self.assertEqual(movement.variant_id, self.variant.id)
        self.assertEqual(movement.delta, -2)
        self.assertEqual(movement.reason, 'sale')
        self.assertEqual(movement.actor_id, self.user.id)

    @patch('apps.orders.views.get_razorpay_client')
    def test_cod_order_reserves_stock_and_bypasses_razorpay_idempotency(self, mock_rzp):
        mock_client = MagicMock()
        mock_client.order.create.return_value = {'id': 'order_rzp_recent'}
        mock_rzp.return_value = mock_client

        # Create a recent pending Razorpay order first
        res1 = self.client.post(self.URL, {
            'address_id': str(self.address.id),
            'payment_method': 'razorpay',
        }, format='json')
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Now place a COD order within 30s — must NOT return the pending Razorpay order
        res2 = self.client.post(self.URL, {
            'address_id': str(self.address.id),
            'payment_method': 'COD',
        }, format='json')
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res2.data['data']['payment_method'], 'COD')
        self.assertNotEqual(res1.data['data']['order_id'], res2.data['data']['order_id'])

        cod_order = Order.objects.get(id=res2.data['data']['order_id'])
        self.assertEqual(cod_order.status, 'preparing')
        self.assertTrue(cod_order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 0)
        self.assertFalse(Cart.objects.get(user=self.user).items.exists())

    def test_out_of_stock_returns_409_with_product_and_variant_name(self):
        cat = make_category(name='Pendants', slug='pendants')
        prod2 = make_product(cat, name='Ruby Pendant')
        v_empty = make_variant(prod2, metal_type='White Gold', stock=0, price=Decimal('3000.00'))
        cart = Cart.objects.get(user=self.user)
        CartItem.objects.create(cart=cart, variant=v_empty, quantity=1)

        res = self.client.post(self.URL, {
            'address_id': str(self.address.id),
            'payment_method': 'razorpay',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(res.data['details']['variant_id'], str(v_empty.id))
        self.assertIn('Ruby Pendant', res.data['error'])
        self.assertIn('White Gold', res.data['error'])
        # Atomic rollback: no order created, first variant's stock untouched
        self.assertEqual(Order.objects.filter(user=self.user).count(), 0)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 4)
        self.assertEqual(StockMovement.objects.count(), 0)

    @patch('apps.notifications.email.send_order_email')
    @patch('apps.orders.views.get_razorpay_client')
    def test_razorpay_api_error_marks_payment_failed_releases_stock_and_suppresses_email(
        self, mock_rzp, mock_customer_email
    ):
        mock_client = MagicMock()
        mock_client.order.create.side_effect = RuntimeError('Razorpay down')
        mock_rzp.return_value = mock_client

        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(self.URL, {
                'address_id': str(self.address.id),
                'payment_method': 'razorpay',
            }, format='json')

        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        # Order is NOT deleted; instead marked payment_failed and stock released
        order = Order.objects.get(user=self.user)
        self.assertEqual(order.status, 'payment_failed')
        self.assertEqual(order.cancel_reason, 'payment_failed')
        self.assertFalse(order.stock_reserved)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 4)

        reasons = list(
            StockMovement.objects.filter(order=order).order_by('created_at').values_list('reason', 'delta')
        )
        self.assertEqual(reasons, [('sale', -2), ('payment_failed', 2)])
        mock_customer_email.assert_not_called()


class FulfillPaidOrderTests(TestCase):
    def setUp(self):
        self.user = make_verified_user(email='fulfill@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Necklaces', slug='necklaces')
        prod = make_product(cat, name='Sapphire Necklace')
        self.variant = make_variant(prod, stock=5)
        make_cart_with_item(self.user, self.variant, quantity=2)

    def test_fulfill_paid_order_idempotent_no_double_decrement(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)

        with self.captureOnCommitCallbacks(execute=True):
            result1 = fulfill_paid_order(order, razorpay_payment_id='pay_111')
        self.assertTrue(result1)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_received')
        self.assertEqual(order.razorpay_payment_id, 'pay_111')
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)  # Not double-decremented
        self.assertFalse(Cart.objects.get(user=self.user).items.exists())

        # Second call is idempotent no-op
        result2 = fulfill_paid_order(order, razorpay_payment_id='pay_111')
        self.assertFalse(result2)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)

    def test_late_capture_on_expired_order_re_reserves_when_available(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=False)
        order.status = 'payment_failed'
        order.cancel_reason = 'expired'
        order.save()

        result = fulfill_paid_order(order, razorpay_payment_id='pay_late_ok')
        self.assertTrue(result)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_received')
        self.assertEqual(order.cancel_reason, '')
        self.assertTrue(order.stock_reserved)
        self.assertFalse(order.needs_attention)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)

        movement = StockMovement.objects.get(order=order)
        self.assertEqual(movement.delta, -2)
        self.assertEqual(movement.reason, 'sale')

    @patch('apps.notifications.email.send_order_email')
    @patch('apps.notifications.email.send_admin_attention_email')
    def test_late_capture_on_expired_order_stock_exhausted_sets_needs_attention(
        self, mock_admin_attention, mock_customer_email
    ):
        self.variant.stock = 1
        self.variant.save()
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=False)
        order.status = 'payment_failed'
        order.cancel_reason = 'expired'
        order.save()

        with self.captureOnCommitCallbacks(execute=True):
            result = fulfill_paid_order(order, razorpay_payment_id='pay_late_oos')

        self.assertFalse(result)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_received')
        self.assertTrue(order.needs_attention)
        self.assertFalse(order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 1)

        mock_customer_email.assert_not_called()
        mock_admin_attention.assert_called_once()
        _, kwargs = mock_admin_attention.call_args
        self.assertEqual(kwargs.get('reason'), 'Payment captured after stock exhausted')

    @patch('apps.notifications.email.send_order_email')
    @patch('apps.notifications.email.send_admin_attention_email')
    def test_late_capture_on_user_cancelled_order_sets_needs_attention_without_reviving(
        self, mock_admin_attention, mock_customer_email
    ):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=False)
        order.status = 'cancelled'
        order.cancel_reason = 'user'
        order.save()

        with self.captureOnCommitCallbacks(execute=True):
            result = fulfill_paid_order(order, razorpay_payment_id='pay_after_cancel')

        self.assertFalse(result)
        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')
        self.assertTrue(order.needs_attention)
        self.assertFalse(order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)

        mock_customer_email.assert_not_called()
        mock_admin_attention.assert_called_once()
        _, kwargs = mock_admin_attention.call_args
        self.assertEqual(kwargs.get('reason'), 'Payment captured after order cancellation')

        # Duplicate late capture on the same already-flagged cancelled order does not spam admin
        mock_admin_attention.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            result2 = fulfill_paid_order(order, razorpay_payment_id='pay_after_cancel')
        self.assertFalse(result2)
        mock_admin_attention.assert_not_called()

    @patch('apps.notifications.email.send_admin_attention_email')
    def test_late_capture_on_admin_cancelled_reason_sets_needs_attention(self, mock_admin_attention):
        order = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=False)
        order.status = 'payment_failed'
        order.cancel_reason = 'admin'
        order.save()

        with self.captureOnCommitCallbacks(execute=True):
            result = fulfill_paid_order(order, razorpay_payment_id='pay_after_admin_cancel')

        self.assertFalse(result)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_failed')
        self.assertTrue(order.needs_attention)
        mock_admin_attention.assert_called_once()


@NO_THROTTLE
class PaymentFailedTests(APITestCase, AuthMixin):
    def setUp(self):
        self.user = make_verified_user(email='payfail@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Bangles', slug='bangles')
        prod = make_product(cat, name='Gold Bangle')
        self.variant = make_variant(prod, stock=3)
        self.login_as(self.user)

    def test_payment_failed_view_keeps_pending_status_and_reserved_stock(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)

        res = self.client.post('/api/orders/payment-failed/', {
            'razorpay_order_id': order.razorpay_order_id,
            'razorpay_payment_id': 'pay_fail_1',
            'error_description': 'Card declined',
        }, format='json')

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_not_received')
        self.assertTrue(order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 3)

        ph = PaymentHistory.objects.get(order=order)
        self.assertEqual(ph.status, 'failed')
        self.assertEqual(ph.failure_reason, 'Card declined')

    def test_payment_failed_view_ignores_paid_and_cancelled_orders(self):
        for terminal_status in ('payment_received', 'cancelled'):
            order = Order.objects.create(
                user=self.user,
                address=self.address,
                status=terminal_status,
                subtotal_amount=Decimal('1000.00'),
                discount_amount=Decimal('0.00'),
                total_amount=Decimal('1000.00'),
                razorpay_order_id=f'rzp_{terminal_status}',
                stock_reserved=(terminal_status == 'payment_received'),
            )
            res = self.client.post('/api/orders/payment-failed/', {
                'razorpay_order_id': order.razorpay_order_id,
                'razorpay_payment_id': f'pay_stale_{terminal_status}',
                'error_description': 'Stale failure',
            }, format='json')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            order.refresh_from_db()
            self.assertEqual(order.status, terminal_status)
            self.assertEqual(PaymentHistory.objects.filter(order=order).count(), 0)

    @override_settings(RAZORPAY_WEBHOOK_SECRET='test_webhook_secret')
    def test_webhook_payment_failed_keeps_pending_and_ignores_paid(self):
        pending = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)
        pending.razorpay_order_id = 'rzp_wh_pending'
        pending.save()

        paid = Order.objects.create(
            user=self.user,
            address=self.address,
            status='payment_received',
            subtotal_amount=Decimal('1000.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('1000.00'),
            razorpay_order_id='rzp_wh_paid',
            stock_reserved=True,
        )

        for rzp_oid in ('rzp_wh_pending', 'rzp_wh_paid'):
            body = json.dumps({
                'event': 'payment.failed',
                'payload': {
                    'payment': {
                        'entity': {
                            'id': f'pay_{rzp_oid}',
                            'order_id': rzp_oid,
                            'error_description': 'Bank error',
                        }
                    }
                },
            })
            sig = hmac.new(b'test_webhook_secret', body.encode('utf-8'), hashlib.sha256).hexdigest()
            res = self.client.post(
                '/api/orders/webhook/',
                data=body,
                content_type='application/json',
                HTTP_X_RAZORPAY_SIGNATURE=sig,
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)

        pending.refresh_from_db()
        self.assertEqual(pending.status, 'payment_not_received')
        self.assertTrue(pending.stock_reserved)
        self.assertEqual(PaymentHistory.objects.get(order=pending).status, 'failed')

        paid.refresh_from_db()
        self.assertEqual(paid.status, 'payment_received')
        self.assertEqual(PaymentHistory.objects.filter(order=paid).count(), 0)

    @override_settings(RAZORPAY_WEBHOOK_SECRET='test_webhook_secret')
    def test_webhook_payment_captured_missing_order_id_does_not_touch_cod_order(self):
        cod_order = Order.objects.create(
            user=self.user,
            address=self.address,
            status='preparing',
            subtotal_amount=Decimal('1000.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('1000.00'),
            razorpay_order_id=None,
            stock_reserved=True,
        )
        body = json.dumps({
            'event': 'payment.captured',
            'payload': {'payment': {'entity': {'id': 'pay_orphan_1', 'order_id': None}}},
        })
        sig = hmac.new(b'test_webhook_secret', body.encode('utf-8'), hashlib.sha256).hexdigest()
        res = self.client.post(
            '/api/orders/webhook/',
            data=body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sig,
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        cod_order.refresh_from_db()
        self.assertEqual(cod_order.status, 'preparing')
        self.assertIsNone(cod_order.razorpay_payment_id)
        self.assertEqual(PaymentHistory.objects.filter(order=cod_order).count(), 0)

    @override_settings(RAZORPAY_WEBHOOK_SECRET='')
    def test_webhook_fails_closed_when_secret_empty(self):
        res = self.client.post(
            '/api/orders/webhook/',
            data=json.dumps({'event': 'payment.captured', 'payload': {}}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)

    @override_settings(RAZORPAY_WEBHOOK_SECRET='test_webhook_secret')
    def test_webhook_rejects_non_utf8_raw_body_with_400(self):
        raw_bytes = b'\xff\xfe\xfd\x80invalid-utf8'
        res = self.client.post(
            '/api/orders/webhook/',
            data=raw_bytes,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='bad_sig',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    @patch('apps.orders.views.get_razorpay_client')
    def test_verify_payment_signature_failure_does_not_overwrite_success_payment(self, mock_rzp):
        import razorpay

        order = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)
        order.razorpay_order_id = 'rzp_sig_guard'
        order.save()
        success_ph = PaymentHistory.objects.create(
            order=order,
            user=self.user,
            razorpay_order_id='rzp_sig_guard',
            razorpay_payment_id='pay_ok_1',
            amount=order.total_amount,
            status='success',
        )
        init_ph = PaymentHistory.objects.create(
            order=order,
            user=self.user,
            razorpay_order_id='rzp_sig_guard',
            amount=order.total_amount,
            status='initiated',
        )

        mock_client = MagicMock()
        mock_client.utility.verify_payment_signature.side_effect = razorpay.errors.SignatureVerificationError('bad')
        mock_rzp.return_value = mock_client

        res = self.client.post('/api/orders/verify-payment/', {
            'razorpay_order_id': 'rzp_sig_guard',
            'razorpay_payment_id': 'pay_tampered',
            'razorpay_signature': 'bad_sig',
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        success_ph.refresh_from_db()
        init_ph.refresh_from_db()
        self.assertEqual(success_ph.status, 'success')
        self.assertEqual(init_ph.status, 'failed')


@NO_THROTTLE
class OrderCancelStockTests(APITestCase, AuthMixin):
    def setUp(self):
        self.user = make_verified_user(email='cancelstock@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Anklets', slug='anklets')
        prod = make_product(cat, name='Silver Anklet')
        self.variant = make_variant(prod, stock=5)
        self.login_as(self.user)

    def test_cancel_releases_stock_once_when_reserved(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)

        res = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(order.cancel_reason, 'user')
        self.assertFalse(order.stock_reserved)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 7)

        movement = StockMovement.objects.get(order=order)
        self.assertEqual(movement.delta, 2)
        self.assertEqual(movement.reason, 'cancel')

        # Second cancel attempt is rejected
        res2 = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 7)

    def test_cancel_does_not_inflate_stock_when_stock_reserved_false_or_needs_attention(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=False)
        order.status = 'payment_received'
        order.needs_attention = True
        order.save()

        res = self.client.post(f'/api/orders/{order.id}/cancel/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        order.refresh_from_db()
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(order.cancel_reason, 'user')
        self.assertFalse(order.stock_reserved)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)
        self.assertEqual(StockMovement.objects.filter(order=order).count(), 0)


class ExpiryJobAndScheduleTests(TestCase):
    def setUp(self):
        self.user = make_verified_user(email='expiry@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Chains', slug='chains')
        prod = make_product(cat, name='Gold Chain')
        self.variant = make_variant(prod, stock=5)

    def _age_order(self, order, minutes=35):
        Order.objects.filter(pk=order.pk).update(
            created_at=timezone.now() - timedelta(minutes=minutes)
        )

    def test_release_expired_pending_orders_without_razorpay_id(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = ''
        order.save()
        self._age_order(order, minutes=35)

        summary = release_expired_pending_orders()
        self.assertEqual(summary['expired'], 1)

        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_failed')
        self.assertEqual(order.cancel_reason, 'expired')
        self.assertFalse(order.stock_reserved)

        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 7)
        mv = StockMovement.objects.get(order=order)
        self.assertEqual(mv.reason, 'expired')
        self.assertEqual(mv.delta, 2)

    def test_release_expired_pending_orders_skips_recent_orders(self):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = ''
        order.save()
        self._age_order(order, minutes=10)

        summary = release_expired_pending_orders()
        self.assertEqual(summary['expired'], 0)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_not_received')
        self.assertTrue(order.stock_reserved)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_fulfills_captured_payment(self, mock_rzp):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = 'rzp_captured_exp'
        order.save()
        self._age_order(order, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.return_value = {
            'items': [{'id': 'pay_cap_999', 'status': 'captured'}]
        }
        mock_rzp.return_value = mock_client

        summary = release_expired_pending_orders()
        self.assertEqual(summary['fulfilled'], 1)
        self.assertEqual(summary['expired'], 0)

        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_received')
        self.assertEqual(order.razorpay_payment_id, 'pay_cap_999')
        self.assertTrue(order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 5)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_skips_authorized_payment(self, mock_rzp):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = 'rzp_auth_exp'
        order.save()
        self._age_order(order, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.return_value = {
            'items': [{'id': 'pay_auth_1', 'status': 'authorized'}]
        }
        mock_rzp.return_value = mock_client

        summary = release_expired_pending_orders()
        self.assertEqual(summary['skipped'], 1)
        self.assertEqual(summary['expired'], 0)

        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_not_received')
        self.assertTrue(order.stock_reserved)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_skips_on_razorpay_api_error(self, mock_rzp):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = 'rzp_err_exp'
        order.save()
        self._age_order(order, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.side_effect = ConnectionError('timeout')
        mock_rzp.return_value = mock_client

        with self.assertLogs('apps.orders', level='WARNING'):
            summary = release_expired_pending_orders()

        self.assertEqual(summary['skipped'], 1)
        self.assertEqual(summary['expired'], 0)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_not_received')
        self.assertTrue(order.stock_reserved)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_expires_when_only_failed_payments(self, mock_rzp):
        order = make_pending_order(self.user, self.address, self.variant, quantity=2, stock_reserved=True)
        order.razorpay_order_id = 'rzp_failed_exp'
        order.save()
        self._age_order(order, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.return_value = {
            'items': [{'id': 'pay_f_1', 'status': 'failed'}]
        }
        mock_rzp.return_value = mock_client

        summary = release_expired_pending_orders()
        self.assertEqual(summary['expired'], 1)
        order.refresh_from_db()
        self.assertEqual(order.status, 'payment_failed')
        self.assertEqual(order.cancel_reason, 'expired')
        self.assertFalse(order.stock_reserved)
        self.variant.refresh_from_db()
        self.assertEqual(self.variant.stock, 7)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_counts_skipped_when_fulfill_returns_false(self, mock_rzp):
        order = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)
        order.razorpay_order_id = 'rzp_already_cancelled'
        order.cancel_reason = 'user'
        order.save()
        self._age_order(order, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.return_value = {
            'items': [{'id': 'pay_late_cancelled', 'status': 'captured'}]
        }
        mock_rzp.return_value = mock_client

        summary = release_expired_pending_orders()
        self.assertEqual(summary['fulfilled'], 0)
        self.assertEqual(summary['skipped'], 1)
        self.assertEqual(summary['expired'], 0)

    @patch('apps.orders.tasks.get_razorpay_client')
    def test_release_expired_pending_orders_authorized_does_not_starve_later_orders(self, mock_rzp):
        auth_order = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)
        auth_order.razorpay_order_id = 'rzp_auth_first'
        auth_order.save()
        self._age_order(auth_order, minutes=50)

        expirable = make_pending_order(self.user, self.address, self.variant, quantity=1, stock_reserved=True)
        expirable.razorpay_order_id = ''
        expirable.save()
        self._age_order(expirable, minutes=40)

        mock_client = MagicMock()
        mock_client.order.payments.return_value = {
            'items': [{'id': 'pay_auth_wait', 'status': 'authorized'}]
        }
        mock_rzp.return_value = mock_client

        summary = release_expired_pending_orders(batch_size=1)
        self.assertEqual(summary['skipped'], 1)
        self.assertEqual(summary['expired'], 1)

        auth_order.refresh_from_db()
        expirable.refresh_from_db()
        self.assertEqual(auth_order.status, 'payment_not_received')
        self.assertEqual(expirable.status, 'payment_failed')
        self.assertEqual(expirable.cancel_reason, 'expired')

    def test_setup_order_schedules_command_creates_and_updates_schedule(self):
        call_command('setup_order_schedules')
        sched = Schedule.objects.get(name='release_expired_pending_orders')
        self.assertEqual(sched.func, 'apps.orders.tasks.release_expired_pending_orders')
        self.assertEqual(sched.schedule_type, Schedule.MINUTES)
        self.assertEqual(sched.minutes, 5)
        self.assertEqual(sched.repeats, -1)

        # Idempotent update on re-run
        sched.minutes = 15
        sched.save()
        call_command('setup_order_schedules')
        sched.refresh_from_db()
        self.assertEqual(sched.minutes, 5)
        self.assertEqual(Schedule.objects.filter(name='release_expired_pending_orders').count(), 1)


class EmailOnCommitTests(TestCase):
    def setUp(self):
        self.user = make_verified_user(email='oncommit@test.com')
        self.address = make_address(self.user)
        cat = make_category(name='Brooches', slug='brooches')
        prod = make_product(cat, name='Pearl Brooch')
        self.variant = make_variant(prod, stock=5)

    @patch('apps.notifications.email.send_admin_order_email')
    @patch('apps.notifications.email.send_order_email')
    def test_email_dispatched_on_commit(self, mock_customer, mock_admin):
        with self.captureOnCommitCallbacks(execute=True):
            order = make_pending_order(self.user, self.address, self.variant)
            order.status = 'payment_received'
            order.save()

        mock_customer.assert_called_once()
        self.assertEqual(mock_customer.call_args.kwargs['template'], 'payment_received')
        mock_admin.assert_called_once()

    @patch('apps.notifications.email.send_admin_order_email')
    @patch('apps.notifications.email.send_order_email')
    def test_email_not_dispatched_on_rollback(self, mock_customer, mock_admin):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    order = make_pending_order(self.user, self.address, self.variant)
                    order.status = 'preparing'
                    order.save()
                    raise RuntimeError('Simulated rollback')
            except RuntimeError:
                pass

        mock_customer.assert_not_called()
        mock_admin.assert_not_called()

    @patch('apps.notifications.email.send_admin_order_email')
    @patch('apps.notifications.email.send_order_email')
    def test_email_suppressed_when_needs_attention_or_suppress_flag(self, mock_customer, mock_admin):
        with self.captureOnCommitCallbacks(execute=True):
            order1 = make_pending_order(self.user, self.address, self.variant)
            order1.needs_attention = True
            order1.status = 'payment_received'
            order1.save()

            order2 = make_pending_order(self.user, self.address, self.variant)
            order2._suppress_customer_email = True
            order2.status = 'payment_received'
            order2.save()

        mock_customer.assert_not_called()
        mock_admin.assert_not_called()

    @override_settings(RESEND_API_KEY='re_test_key', DEFAULT_FROM_EMAIL='noreply@test.com')
    @patch('apps.notifications.email.resend.Emails.send')
    def test_send_admin_attention_email_sends_alert(self, mock_resend_send):
        from apps.notifications.email import send_admin_attention_email

        mock_resend_send.return_value = {'id': 'email_attn_1'}
        order = make_pending_order(self.user, self.address, self.variant)
        order.needs_attention = True
        order.cancel_reason = 'user'
        order.save()

        sent = send_admin_attention_email(order, reason='Payment captured after order cancellation')
        self.assertTrue(sent)
        mock_resend_send.assert_called_once()
        params = mock_resend_send.call_args[0][0]
        self.assertIn('[ACTION REQUIRED]', params['subject'])
        self.assertIn('Payment captured after order cancellation', params['html'])
        self.assertEqual(params['to'], ['tvisaasupport@gmail.com'])


class AdminRegistrationTests(TestCase):
    def test_order_admin_and_stock_movement_admin_configuration(self):
        order_admin = admin_site._registry[Order]
        self.assertIsInstance(order_admin, OrderAdmin)
        self.assertIn('needs_attention_badge', order_admin.list_display)
        self.assertIn('needs_attention', order_admin.list_filter)

        sm_admin = admin_site._registry[StockMovement]
        self.assertIsInstance(sm_admin, StockMovementAdmin)
        req = RequestFactory().get('/admin/')
        self.assertFalse(sm_admin.has_add_permission(req))
        self.assertFalse(sm_admin.has_change_permission(req))
        self.assertFalse(sm_admin.has_delete_permission(req))


@NO_THROTTLE
class ConcurrentOversellTests(TransactionTestCase):
    """Verify multi-threaded checkouts cannot oversell stock=1."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmpdir = None
        cls._orig_db_config = None
        # SQLite :memory: / shared-cache memory DB uses table-level locking across threads;
        # swap to a temporary file-backed SQLite DB in WAL mode for real concurrent locking.
        db_config = connections.databases['default']
        if db_config['ENGINE'] == 'django.db.backends.sqlite3' and (
            db_config['NAME'] == ':memory:' or 'mode=memory' in str(db_config['NAME'])
        ):
            cls._tmpdir = tempfile.TemporaryDirectory()
            cls._orig_db_config = {
                'NAME': db_config['NAME'],
                'OPTIONS': dict(db_config.get('OPTIONS', {})),
            }
            temp_db_path = os.path.join(cls._tmpdir.name, 'concurrent_test.sqlite3')
            connections.close_all()
            db_config['NAME'] = temp_db_path
            db_config['OPTIONS'] = {**db_config.get('OPTIONS', {}), 'timeout': 20}
            # Clear cached wrapper on main thread so it picks up the new settings_dict
            del connections['default']
            with connections['default'].cursor() as cursor:
                cursor.execute('PRAGMA journal_mode=WAL;')
                cursor.execute('PRAGMA busy_timeout=20000;')
            call_command('migrate', run_syncdb=True, verbosity=0)

    @classmethod
    def tearDownClass(cls):
        if cls._orig_db_config is not None:
            connections.close_all()
            connections.databases['default']['NAME'] = cls._orig_db_config['NAME']
            connections.databases['default']['OPTIONS'] = cls._orig_db_config['OPTIONS']
            del connections['default']
            cls._tmpdir.cleanup()
        super().tearDownClass()

    @patch('apps.orders.views.get_razorpay_client')
    def test_concurrent_checkouts_stock_1_never_oversells(self, mock_rzp):
        mock_client = MagicMock()
        mock_client.order.create.side_effect = lambda payload: {
            'id': f'rzp_conc_{payload["receipt"]}'
        }
        mock_rzp.return_value = mock_client

        cat = make_category(name='Solitaires', slug='solitaires')
        prod = make_product(cat, name='Solitaire Ring')
        variant = make_variant(prod, stock=1, sku='CONC-SOL-1')

        users = []
        addresses = []
        for idx in range(5):
            u = make_verified_user(email=f'conc_{idx}@test.com', name=f'User {idx}')
            addr = make_address(u, full_name=f'User {idx}')
            make_cart_with_item(u, variant, quantity=1)
            users.append(u)
            addresses.append(addr)

        # Ensure SQLite connection is closed on main thread before spawning workers
        connections.close_all()

        from django.db.backends.sqlite3.base import DatabaseWrapper as SQLiteDatabaseWrapper

        def _begin_immediate(db_self):
            db_self.cursor().execute('BEGIN IMMEDIATE')

        barrier = threading.Barrier(len(users))
        results = []
        errors = []
        lock = threading.Lock()

        def worker(user, address):
            client = APIClient()
            from rest_framework_simplejwt.tokens import RefreshToken
            token = RefreshToken.for_user(user).access_token
            client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
            try:
                barrier.wait(timeout=10)
                res = client.post('/api/orders/create/', {
                    'address_id': str(address.id),
                    'payment_method': 'razorpay',
                }, format='json')
                with lock:
                    results.append(res.status_code)
            except Exception as exc:
                with lock:
                    errors.append(repr(exc))
            finally:
                connections.close_all()

        with patch.object(
            SQLiteDatabaseWrapper,
            '_start_transaction_under_autocommit',
            _begin_immediate,
        ):
            threads = [
                threading.Thread(target=worker, args=(u, a))
                for u, a in zip(users, addresses)
            ]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 5)
        self.assertEqual(results.count(status.HTTP_201_CREATED), 1)
        self.assertEqual(results.count(status.HTTP_409_CONFLICT), 4)

        variant.refresh_from_db()
        self.assertEqual(variant.stock, 0)
        self.assertEqual(Order.objects.filter(stock_reserved=True).count(), 1)
        self.assertEqual(StockMovement.objects.filter(variant=variant, reason='sale').count(), 1)
