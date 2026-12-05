from django.db import transaction
from django.db.models import F

from apps.products.models import ProductVariant
from .models import StockMovement


class OutOfStockError(Exception):
    """Raised when atomic stock reservation fails due to insufficient stock."""

    def __init__(self, variant_id, product_name='', variant_label='', message=None):
        self.variant_id = variant_id
        self.product_name = product_name
        self.variant_label = variant_label
        if message is None:
            if product_name and variant_label:
                message = f'{product_name} ({variant_label}) is out of stock'
            elif product_name:
                message = f'{product_name} is out of stock'
            else:
                message = f'Variant {variant_id} is out of stock'
        super().__init__(message)


def _format_variant_label(variant):
    if not variant:
        return ''
    parts = [variant.metal_type]
    if variant.size:
        parts.append(f'Size {variant.size}')
    return ', '.join(p for p in parts if p)


@transaction.atomic
def reserve_stock(items, *, order=None, actor=None, reason='sale'):
    """Atomically reserve stock for each item, sorted by variant_id to avoid deadlocks."""
    sorted_items = sorted(items, key=lambda item: str(item.variant_id or ''))
    for item in sorted_items:
        if item.quantity <= 0:
            raise ValueError(f'Stock quantity must be positive, got {item.quantity}')
        if not item.variant_id:
            raise OutOfStockError(variant_id=None, product_name='Deleted Product')

        updated = ProductVariant.objects.filter(
            id=item.variant_id,
            stock__gte=item.quantity,
        ).update(stock=F('stock') - item.quantity)

        if updated == 0:
            variant = (
                ProductVariant.objects.select_related('product')
                .filter(id=item.variant_id)
                .first()
            )
            product_name = variant.product.name if variant else ''
            variant_label = _format_variant_label(variant)
            raise OutOfStockError(
                variant_id=item.variant_id,
                product_name=product_name,
                variant_label=variant_label,
            )

        StockMovement.objects.create(
            variant_id=item.variant_id,
            delta=-item.quantity,
            reason=reason,
            order=order,
            actor=actor,
        )


@transaction.atomic
def release_stock(items, *, order=None, actor=None, reason='cancel'):
    """Atomically release reserved stock for each item and record StockMovement."""
    sorted_items = sorted(items, key=lambda item: str(item.variant_id or ''))
    for item in sorted_items:
        if item.quantity <= 0:
            raise ValueError(f'Stock quantity must be positive, got {item.quantity}')
        if not item.variant_id:
            continue

        updated = ProductVariant.objects.filter(id=item.variant_id).update(
            stock=F('stock') + item.quantity
        )
        if updated:
            StockMovement.objects.create(
                variant_id=item.variant_id,
                delta=item.quantity,
                reason=reason,
                order=order,
                actor=actor,
            )
