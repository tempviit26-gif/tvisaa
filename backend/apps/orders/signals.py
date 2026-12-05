import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Order, OrderStatusHistory

logger = logging.getLogger('apps.orders')


EMAIL_STATUS_TEMPLATES = {
    'payment_received': 'payment_received',
    'payment_failed': 'payment_failed',
    'preparing': 'preparing',
    'packed_shipped': 'packed_shipped',
    'delivered': 'delivered',
}


@receiver(post_save, sender=OrderStatusHistory)
def handle_status_change(sender, instance, created, **kwargs):
    """Trigger customer and admin emails after the enclosing transaction commits."""
    if not created:
        return

    order = instance.order
    status_val = instance.status

    template = EMAIL_STATUS_TEMPLATES.get(status_val)
    if not template:
        return

    order_id = order.id
    user_id = order.user_id
    suppress_customer = bool(
        getattr(order, '_suppress_customer_email', False) or order.needs_attention
    )

    notify_admin = False
    if status_val in ('payment_received', 'preparing') and not suppress_customer:
        past_confirmed = OrderStatusHistory.objects.filter(
            order_id=order_id,
            status__in=['payment_received', 'preparing'],
            created_at__lt=instance.created_at,
        ).exists()
        notify_admin = not past_confirmed

    def _dispatch_emails(
        oid=order_id,
        uid=user_id,
        tpl=template,
        suppress=suppress_customer,
        send_admin=notify_admin,
    ):
        from apps.notifications.email import send_admin_order_email, send_order_email

        User = get_user_model()
        committed_order = (
            Order.objects.select_related('address', 'user')
            .prefetch_related('items__variant__product')
            .filter(pk=oid)
            .first()
        )
        committed_user = User.objects.filter(pk=uid).first()
        if not committed_order or not committed_user:
            return

        if not (suppress or committed_order.needs_attention):
            try:
                send_order_email(
                    template=tpl,
                    order=committed_order,
                    user=committed_user,
                )
            except Exception as e:
                logger.error(f'Email notification failed for order #{str(oid)[:8]}: {e}')

        if send_admin and not committed_order.needs_attention:
            try:
                send_admin_order_email(committed_order, committed_user)
            except Exception as e:
                logger.error(f'Admin email notification failed for order #{str(oid)[:8]}: {e}')

    transaction.on_commit(_dispatch_emails)
