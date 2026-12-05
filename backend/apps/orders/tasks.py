import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Order
from .stock import release_stock
from .views import fulfill_paid_order, get_razorpay_client

logger = logging.getLogger('apps.orders')


def release_expired_pending_orders(batch_size=100):
    """
    Release reserved stock for pending orders older than 30 minutes.

    Checks Razorpay payment status before expiring orders that have a
    razorpay_order_id so late captures or authorized payments are never
    prematurely expired. Skipped/authorized orders do not starve newer
    expirable orders within the run.
    """
    cutoff = timezone.now() - timedelta(minutes=30)
    expired_count = 0
    fulfilled_count = 0
    skipped_count = 0
    seen_ids = set()
    max_batches = 5

    for _ in range(max_batches):
        remaining = batch_size - (expired_count + fulfilled_count)
        if remaining <= 0:
            break

        qs = Order.objects.filter(
            status='payment_not_received',
            stock_reserved=True,
            created_at__lte=cutoff,
        )
        if seen_ids:
            qs = qs.exclude(id__in=seen_ids)

        expired_candidates = list(qs.order_by('created_at')[:batch_size])
        if not expired_candidates:
            break

        for order in expired_candidates:
            seen_ids.add(order.id)

            if order.razorpay_order_id:
                try:
                    client = get_razorpay_client()
                    payments_response = client.order.payments(order.razorpay_order_id)
                except Exception as exc:
                    logger.warning(
                        'Failed to fetch Razorpay payments for expired order %s (%s): %s',
                        order.id,
                        order.razorpay_order_id,
                        exc,
                    )
                    skipped_count += 1
                    continue

                items = (
                    payments_response.get('items', [])
                    if isinstance(payments_response, dict)
                    else []
                )
                captured_item = next(
                    (item for item in items if item.get('status') == 'captured'),
                    None,
                )
                if captured_item:
                    if fulfill_paid_order(order, razorpay_payment_id=captured_item.get('id')):
                        fulfilled_count += 1
                    else:
                        skipped_count += 1
                    continue

                if any(item.get('status') == 'authorized' for item in items):
                    skipped_count += 1
                    continue

            with transaction.atomic():
                locked_order = Order.objects.select_for_update().get(pk=order.pk)
                if (
                    locked_order.status != 'payment_not_received'
                    or not locked_order.stock_reserved
                ):
                    skipped_count += 1
                    continue

                release_stock(
                    list(locked_order.items.all()),
                    order=locked_order,
                    reason='expired',
                )
                locked_order.stock_reserved = False
                locked_order.status = 'payment_failed'
                locked_order.cancel_reason = 'expired'
                locked_order.save()
                expired_count += 1

            if expired_count + fulfilled_count >= batch_size:
                break

        if len(expired_candidates) < batch_size:
            break

    return {
        'expired': expired_count,
        'fulfilled': fulfilled_count,
        'skipped': skipped_count,
    }
