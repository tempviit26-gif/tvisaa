"""
Tests for Materio Bootstrap 5 Django Admin Template integration and analytics dashboard.
"""
from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from apps.orders.models import Order
from apps.products.models import Category, Product

User = get_user_model()


class MaterioAdminIntegrationTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin_user = User.objects.create_superuser(
            email='materioadmin@example.com',
            name='Admin User',
            password='Password123!'
        )
        self.regular_user = User.objects.create_user(
            email='regularcustomer@example.com',
            name='Regular Customer',
            password='Password123!'
        )

    def test_admin_login_page_renders_with_materio(self):
        """Verify that admin login page loads and contains Materio styling."""
        response = self.client.get('/admin/login/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Lumière Jewels')
        self.assertContains(response, 'auth-card')
        self.assertContains(response, 'auth-basic-mask-light.png')

    def test_admin_index_accessible_by_superuser_with_materio_dashboard(self):
        """Verify that authenticated superuser can load the Materio dashboard."""
        self.client.force_login(self.admin_user)
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Store Statistics')
        self.assertContains(response, 'Recent Orders')
        self.assertContains(response, 'Materio Admin')
        self.assertContains(response, 'trophy.png')

    def test_admin_index_computes_real_metrics_correctly(self):
        """Verify that admin context aggregates commerce analytics correctly."""
        category = Category.objects.create(name='Rings', slug='rings', is_active=True)
        Product.objects.create(
            category=category,
            name='Diamond Solitaire',
            base_price=Decimal('4999.00'),
            is_active=True
        )
        Order.objects.create(
            user=self.regular_user,
            subtotal_amount=Decimal('4999.00'),
            shipping_charge=Decimal('100.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('5099.00'),
            status='payment_received'
        )

        self.client.force_login(self.admin_user)
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_orders'], 1)
        self.assertEqual(response.context['total_revenue'], Decimal('5099.00'))
        self.assertEqual(response.context['confirmed_orders'], 1)
        self.assertEqual(response.context['pending_orders'], 0)
        self.assertEqual(response.context['delivered_orders'], 0)
        self.assertEqual(response.context['total_products'], 1)
        self.assertEqual(response.context['total_categories'], 1)
        self.assertEqual(len(response.context['recent_orders']), 1)
        self.assertContains(response, '₹5099.00')

    def test_admin_index_forbidden_for_regular_user(self):
        """Verify that non-staff users cannot access admin."""
        self.client.force_login(self.regular_user)
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response.url)

    def test_model_changelist_pages_render_with_materio(self):
        """Verify that key model changelists render successfully with Materio card structure."""
        self.client.force_login(self.admin_user)
        for url in ['/admin/products/product/', '/admin/orders/order/', '/admin/users/user/']:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'card shadow-sm')
