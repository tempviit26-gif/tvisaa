import json
from rest_framework import permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from django.db import transaction

from .models import Category, Subcategory, Product, ProductVariant, ProductImage, CoatingType
from .serializers import ProductDetailSerializer


class IsAdminOrStaff(permissions.BasePermission):
    """Ensure user is staff or superuser."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser))


class AdminProductCreateUpdateView(APIView):
    """
    POST /api/products/admin/ — Create a new product with variants and optional images
    PATCH /api/products/admin/<uuid:pk>/ — Update an existing product
    DELETE /api/products/admin/<uuid:pk>/ — Delete a product
    """
    permission_classes = [IsAdminOrStaff]

    @transaction.atomic
    def post(self, request):
        data = request.data
        name = data.get('name')
        category_id = data.get('category')
        base_price = data.get('base_price')

        if not name or not category_id or not base_price:
            return Response(
                {'error': 'Name, category, and base_price are required fields.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        category = get_object_or_404(Category, id=category_id)
        subcategory = None
        if data.get('subcategory'):
            subcategory = Subcategory.objects.filter(id=data.get('subcategory')).first()

        product = Product.objects.create(
            name=name,
            category=category,
            subcategory=subcategory,
            description=data.get('description', ''),
            styling=data.get('styling', ''),
            base_price=base_price,
            discounted_price=data.get('discounted_price') or None,
            discount_text=data.get('discount_text', ''),
            is_active=str(data.get('is_active', 'true')).lower() in ('true', '1'),
            is_bestseller=str(data.get('is_bestseller', 'false')).lower() in ('true', '1'),
            is_quick_pick=str(data.get('is_quick_pick', 'false')).lower() in ('true', '1'),
            is_new_arrival=str(data.get('is_new_arrival', 'false')).lower() in ('true', '1'),
        )

        # Handle Variants
        variants_raw = data.get('variants')
        if variants_raw:
            if isinstance(variants_raw, str):
                try:
                    variants_list = json.loads(variants_raw)
                except Exception:
                    variants_list = []
            elif isinstance(variants_raw, list):
                variants_list = variants_raw
            else:
                variants_list = []

            for var in variants_list:
                sku = var.get('sku') or f"{product.id.hex[:6].upper()}-{var.get('metal_type', 'STD')[:3].upper()}-{var.get('size', '0')}"
                coating = None
                if var.get('coating_id'):
                    coating = CoatingType.objects.filter(id=var.get('coating_id')).first()

                ProductVariant.objects.create(
                    product=product,
                    coating=coating,
                    metal_type=var.get('metal_type', 'Standard'),
                    size=var.get('size', ''),
                    price=var.get('price') or base_price,
                    stock=int(var.get('stock', 0)),
                    sku=sku,
                )
        else:
            # Default standard variant if none specified
            ProductVariant.objects.create(
                product=product,
                metal_type='Standard',
                price=base_price,
                stock=int(data.get('stock', 0)),
                sku=f"PRD-{product.id.hex[:8].upper()}",
            )

        # Handle Uploaded Images
        images = request.FILES.getlist('images')
        for idx, img_file in enumerate(images):
            ProductImage.objects.create(
                product=product,
                image=img_file,
                is_primary=(idx == 0),
                display_order=idx,
            )

        serializer = ProductDetailSerializer(product)
        return Response({'success': True, 'data': serializer.data}, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def patch(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        data = request.data

        if 'name' in data:
            product.name = data['name']
        if 'category' in data:
            product.category = get_object_or_404(Category, id=data['category'])
        if 'subcategory' in data:
            product.subcategory = Subcategory.objects.filter(id=data['subcategory']).first() if data['subcategory'] else None
        if 'description' in data:
            product.description = data['description']
        if 'styling' in data:
            product.styling = data['styling']
        if 'base_price' in data:
            product.base_price = data['base_price']
        if 'discounted_price' in data:
            product.discounted_price = data['discounted_price'] or None
        if 'discount_text' in data:
            product.discount_text = data['discount_text']
        if 'is_active' in data:
            product.is_active = str(data['is_active']).lower() in ('true', '1')
        if 'is_bestseller' in data:
            product.is_bestseller = str(data['is_bestseller']).lower() in ('true', '1')
        if 'is_quick_pick' in data:
            product.is_quick_pick = str(data['is_quick_pick']).lower() in ('true', '1')
        if 'is_new_arrival' in data:
            product.is_new_arrival = str(data['is_new_arrival']).lower() in ('true', '1')

        product.save()

        # Update or add variants if provided
        variants_raw = data.get('variants')
        if variants_raw:
            if isinstance(variants_raw, str):
                try:
                    variants_list = json.loads(variants_raw)
                except Exception:
                    variants_list = []
            elif isinstance(variants_raw, list):
                variants_list = variants_raw
            else:
                variants_list = []

            for var in variants_list:
                if var.get('id'):
                    variant_obj = ProductVariant.objects.filter(id=var['id'], product=product).first()
                    if variant_obj:
                        if 'metal_type' in var:
                            variant_obj.metal_type = var['metal_type']
                        if 'size' in var:
                            variant_obj.size = var['size']
                        if 'price' in var:
                            variant_obj.price = var['price']
                        if 'stock' in var:
                            variant_obj.stock = int(var['stock'])
                        if 'sku' in var:
                            variant_obj.sku = var['sku']
                        variant_obj.save()
                else:
                    ProductVariant.objects.create(
                        product=product,
                        metal_type=var.get('metal_type', 'Standard'),
                        size=var.get('size', ''),
                        price=var.get('price') or product.base_price,
                        stock=int(var.get('stock', 0)),
                        sku=var.get('sku') or f"{product.id.hex[:6].upper()}-{var.get('metal_type', 'STD')[:3].upper()}-{var.get('size', '0')}",
                    )

        # Upload new images if attached
        images = request.FILES.getlist('images')
        curr_count = product.images.count()
        for idx, img_file in enumerate(images):
            ProductImage.objects.create(
                product=product,
                image=img_file,
                is_primary=(curr_count == 0 and idx == 0),
                display_order=curr_count + idx,
            )

        serializer = ProductDetailSerializer(product)
        return Response({'success': True, 'data': serializer.data})

    def delete(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        product.delete()
        return Response({'success': True, 'message': 'Product deleted successfully.'})
