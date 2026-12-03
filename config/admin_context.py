"""
Materio Admin Site custom index provider for Lumière Jewels.
Injects real commerce analytics into the Django admin index dashboard.
"""
import logging
from decimal import Decimal
from django.contrib import admin
from django.db.models import Count, Q, Sum

logger = logging.getLogger(__name__)


def patch_admin_site():
    """Enhance Django admin.site with Materio dashboard context."""
    admin.site.site_header = "Lumière Jewels Admin"
    admin.site.site_title = "Lumière Jewels Admin"
    admin.site.index_title = "Store Dashboard & Analytics"

    if getattr(admin.site, '_materio_patched', False):
        return

    original_index = admin.site.index

    def custom_admin_index(request, extra_context=None):
        extra_context = extra_context or {}
        try:
            from apps.orders.models import Order
            from apps.products.models import Product, Category
            from apps.users.models import User

            # Single consolidated round-trip query for order analytics
            order_stats = Order.objects.aggregate(
                total_revenue=Sum(
                    'total_amount',
                    filter=Q(status__in=['payment_received', 'preparing', 'packed_shipped', 'delivered'])
                ),
                total_orders=Count('id'),
                pending_orders=Count('id', filter=Q(status='payment_not_received')),
                confirmed_orders=Count('id', filter=Q(status__in=['payment_received', 'preparing'])),
                shipped_orders=Count('id', filter=Q(status='packed_shipped')),
                delivered_orders=Count('id', filter=Q(status='delivered')),
            )

            extra_context.update({
                'total_revenue': order_stats['total_revenue'] or Decimal('0.00'),
                'total_orders': order_stats['total_orders'] or 0,
                'pending_orders': order_stats['pending_orders'] or 0,
                'confirmed_orders': order_stats['confirmed_orders'] or 0,
                'shipped_orders': order_stats['shipped_orders'] or 0,
                'delivered_orders': order_stats['delivered_orders'] or 0,
                'total_products': Product.objects.count(),
                'total_categories': Category.objects.count(),
                'total_customers': User.objects.filter(is_staff=False).count(),
                'recent_orders': (
                    Order.objects.select_related('user')
                    .order_by('-created_at')[:8]
                ),
            })
        except Exception as exc:
            logger.warning("Failed to aggregate admin dashboard commerce metrics: %s", exc, exc_info=True)

        return original_index(request, extra_context=extra_context)

    admin.site.index = custom_admin_index
    admin.site._materio_patched = True
