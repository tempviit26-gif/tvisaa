import uuid
from django.db import models


def image_field_url(field):
    if not field:
        return ''
    try:
        return field.url
    except ValueError:
        return ''


class Category(models.Model):
    """Top-level product category (e.g. Rings, Necklaces, Bangles)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    image = models.ImageField(upload_to='categories/', null=True, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    file_size = models.PositiveIntegerField(null=True, blank=True)
    format = models.CharField(max_length=10, blank=True, default='')
    has_alpha = models.BooleanField(default=False)
    content_hash = models.CharField(max_length=64, blank=True, default='')
    is_active = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'categories'
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name

    @property
    def image_url(self):
        return image_field_url(self.image)

    @property
    def fallback_url(self):
        fallbacks = [v for v in self.variants.all() if v.format in ('jpeg', 'png')]
        if fallbacks:
            return max(fallbacks, key=lambda v: v.width).image_url
        return self.image_url

    @property
    def variants_dict(self):
        grouped = {}
        for v in self.variants.all():
            grouped.setdefault(v.format, []).append({
                'width': v.width,
                'height': v.height,
                'url': v.image_url,
                'size': v.file_size,
            })
        return grouped

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        has_new_image = False
        old_image_name = None
        if is_new and self.image:
            has_new_image = True
        elif not is_new and self.image:
            orig = Category.objects.filter(pk=self.pk).values('image').first()
            if orig and orig['image'] != self.image.name:
                has_new_image = True
                old_image_name = orig['image']

        super().save(*args, **kwargs)

        if old_image_name:
            try:
                from django.core.files.storage import default_storage
                default_storage.delete(old_image_name)
            except Exception:
                pass

        if has_new_image:
            from .image_pipeline import ImagePipelineService
            ImagePipelineService.enqueue_or_process(self, image_field_name='image', folder_prefix='categories')

    def delete(self, *args, **kwargs):
        from .image_pipeline import ImagePipelineService
        ImagePipelineService.cleanup_instance_images(self, image_field_name='image')
        super().delete(*args, **kwargs)


class CategoryVariant(models.Model):
    """Generated responsive variant for a category image."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='variants')
    image = models.ImageField(upload_to='categories/variants/')
    format = models.CharField(max_length=10)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    file_size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def image_url(self):
        return image_field_url(self.image)

    class Meta:
        db_table = 'category_variants'
        verbose_name = 'Category Variant'
        verbose_name_plural = 'Category Variants'
        unique_together = ('category', 'format', 'width')
        ordering = ['width', 'format']

    def __str__(self):
        return f"{self.category.name} ({self.format} {self.width}w)"


class Subcategory(models.Model):
    """Subcategory under a top-level category."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='subcategories')
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    image = models.ImageField(upload_to='subcategories/', null=True, blank=True)
    is_active = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'subcategories'
        verbose_name = 'Subcategory'
        verbose_name_plural = 'Subcategories'
        ordering = ['display_order', 'name']

    def __str__(self):
        return f'{self.category.name} → {self.name}'

    @property
    def image_url(self):
        return image_field_url(self.image)


class CoatingType(models.Model):
    """Database of available coating types (e.g. 18kt Yellow Gold)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True, help_text="Name of the coating (e.g., 18kt Yellow Gold)")
    color_rgb = models.CharField(max_length=50, blank=True, default='#CCCCCC', help_text="Hex or RGB value (e.g., #E5A01D)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'coating_types'
        verbose_name = 'Coating Type'
        verbose_name_plural = 'Coating Types'
        ordering = ['name']

    def __str__(self):
        return self.name


class Product(models.Model):
    """A jewelry product."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    subcategory = models.ForeignKey(
        Subcategory, on_delete=models.SET_NULL, null=True, blank=True, related_name='products'
    )
    name = models.CharField(max_length=255)
    description = models.TextField()
    styling = models.TextField(blank=True, default='')
    base_price = models.DecimalField(max_digits=12, decimal_places=2)
    discounted_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, help_text='Set this to override base_price with a discount')
    discount_text = models.CharField(max_length=50, blank=True, default='', help_text='e.g. "Save 20%", "Sale"')
    is_active = models.BooleanField(default=True)
    is_bestseller = models.BooleanField(default=False)
    is_quick_pick = models.BooleanField(default=False)
    is_new_arrival = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'products'
        verbose_name = 'Product'
        verbose_name_plural = 'Products'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['is_active', 'is_bestseller', '-updated_at', '-created_at'], name='idx_product_bestseller'),
            models.Index(fields=['is_active', 'is_quick_pick', '-updated_at', '-created_at'], name='idx_product_quickpick'),
            models.Index(fields=['is_active', 'is_new_arrival', '-updated_at', '-created_at'], name='idx_product_newarrival'),
            models.Index(fields=['is_active', '-created_at'], name='idx_product_active_created'),
        ]

    def __str__(self):
        return self.name

    @property
    def primary_image(self):
        img = self.images.filter(is_primary=True).first()
        if not img:
            img = self.images.first()
        return img.image_url if img else ''

    @property
    def min_price(self):
        variant = self.variants.order_by('price').first()
        return variant.price if variant else self.base_price

    @property
    def total_stock(self):
        return self.variants.aggregate(total=models.Sum('stock'))['total'] or 0


class ProductVariant(models.Model):
    """Variant of a product (different metal, size, etc.)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    coating = models.ForeignKey(CoatingType, on_delete=models.SET_NULL, null=True, blank=True, related_name='variants')
    metal_type = models.CharField(max_length=100, help_text='e.g. 18k Rose Gold, 22k Gold')
    size = models.CharField(max_length=50, blank=True, default='', help_text='Ring size, bangle diameter, etc.')
    price = models.DecimalField(max_digits=12, decimal_places=2)
    stock = models.IntegerField(default=0)
    sku = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'product_variants'
        verbose_name = 'Product Variant'
        verbose_name_plural = 'Product Variants'
        constraints = [
            models.CheckConstraint(
                check=models.Q(stock__gte=0),
                name='variant_stock_non_negative',
            ),
        ]

    def __str__(self):
        parts = [self.metal_type]
        if self.size:
            parts.append(f'Size {self.size}')
        return f'{self.product.name} — {", ".join(parts)}'

    def save(self, *args, **kwargs):
        import logging
        logger = logging.getLogger('apps.products')
        super().save(*args, **kwargs)
        if self.stock < 5:
            logger.warning(
                f'LOW STOCK ALERT: {self.product.name} ({self.sku}) — only {self.stock} left'
            )


class ProductImage(models.Model):
    """Image for a product, stored on the configured media storage."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/')
    is_primary = models.BooleanField(default=False)
    display_order = models.IntegerField(default=0)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    file_size = models.PositiveIntegerField(null=True, blank=True)
    format = models.CharField(max_length=20, blank=True, default='')
    has_alpha = models.BooleanField(default=False)
    content_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def image_url(self):
        return image_field_url(self.image)

    @property
    def fallback_url(self):
        fallbacks = [v for v in self.variants.all() if v.format in ('jpeg', 'png')]
        if fallbacks:
            return max(fallbacks, key=lambda v: v.width).image_url
        return self.image_url

    @property
    def variants_dict(self):
        grouped = {}
        for v in self.variants.all():
            grouped.setdefault(v.format, []).append({
                'width': v.width,
                'height': v.height,
                'url': v.image_url,
                'size': v.file_size,
            })
        return grouped

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        has_new_image = False
        old_image_name = None
        if is_new and self.image:
            has_new_image = True
        elif not is_new and self.image:
            orig = ProductImage.objects.filter(pk=self.pk).values('image').first()
            if orig and orig['image'] != self.image.name:
                has_new_image = True
                old_image_name = orig['image']

        super().save(*args, **kwargs)

        if old_image_name:
            try:
                from django.core.files.storage import default_storage
                default_storage.delete(old_image_name)
            except Exception:
                pass

        if has_new_image:
            from .image_pipeline import ImagePipelineService
            ImagePipelineService.enqueue_or_process(self, image_field_name='image', folder_prefix='products')

    def delete(self, *args, **kwargs):
        from .image_pipeline import ImagePipelineService
        ImagePipelineService.cleanup_instance_images(self)
        super().delete(*args, **kwargs)

    class Meta:
        db_table = 'product_images'
        verbose_name = 'Product Image'
        verbose_name_plural = 'Product Images'
        ordering = ['display_order']

    def __str__(self):
        return f"{self.product.name} Image"


class ProductImageVariant(models.Model):
    """Generated responsive variant (format + width) for a product image."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product_image = models.ForeignKey(ProductImage, on_delete=models.CASCADE, related_name='variants')
    image = models.ImageField(upload_to='products/variants/')
    format = models.CharField(max_length=10)  # 'avif', 'webp', 'jpeg', 'png', 'svg'
    width = models.PositiveIntegerField()     # 400, 800, 1200, 1600
    height = models.PositiveIntegerField()
    file_size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def image_url(self):
        return image_field_url(self.image)

    class Meta:
        db_table = 'product_image_variants'
        verbose_name = 'Product Image Variant'
        verbose_name_plural = 'Product Image Variants'
        unique_together = ('product_image', 'format', 'width')
        ordering = ['width', 'format']

    def __str__(self):
        return f"{self.product_image} ({self.format} {self.width}w)"


class HeroSlider(models.Model):
    """Dynamic hero images for the homepage."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ImageField(upload_to='hero_sliders/')
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    file_size = models.PositiveIntegerField(null=True, blank=True)
    format = models.CharField(max_length=10, blank=True, default='')
    has_alpha = models.BooleanField(default=False)
    content_hash = models.CharField(max_length=64, blank=True, default='')

    mobile_image = models.ImageField(
        upload_to='hero_sliders/mobile/',
        null=True,
        blank=True,
        help_text='Optional mobile-optimized hero image (recommended portrait ratio like 3:4).',
    )
    mobile_width = models.PositiveIntegerField(null=True, blank=True)
    mobile_height = models.PositiveIntegerField(null=True, blank=True)
    mobile_file_size = models.PositiveIntegerField(null=True, blank=True)
    mobile_format = models.CharField(max_length=10, blank=True, default='')
    mobile_has_alpha = models.BooleanField(default=False)
    mobile_content_hash = models.CharField(max_length=64, blank=True, default='')

    title = models.CharField(max_length=255, blank=True, default='')
    subtitle = models.CharField(max_length=255, blank=True, default='')
    link_url = models.CharField(max_length=500, blank=True, default='')
    is_active = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'hero_sliders'
        verbose_name = 'Hero Slider'
        verbose_name_plural = 'Hero Sliders'
        ordering = ['display_order']

    def __str__(self):
        return self.title or f"Slider {self.display_order}"

    @property
    def image_url(self):
        return image_field_url(self.image)

    @property
    def fallback_url(self):
        fallbacks = [v for v in self.variants.all() if v.variant_type == 'desktop' and v.format in ('jpeg', 'png')]
        if fallbacks:
            return max(fallbacks, key=lambda v: v.width).image_url
        return self.image_url

    @property
    def variants_dict(self):
        grouped = {}
        for v in self.variants.all():
            if v.variant_type == 'desktop':
                grouped.setdefault(v.format, []).append({
                    'width': v.width,
                    'height': v.height,
                    'url': v.image_url,
                    'size': v.file_size,
                })
        return grouped

    @property
    def mobile_image_url(self):
        # Fallback to desktop image when a mobile-specific asset is not set.
        if self.mobile_image:
            return image_field_url(self.mobile_image)
        return self.image_url

    @property
    def mobile_fallback_url(self):
        if not self.mobile_image:
            return self.fallback_url
        fallbacks = [v for v in self.variants.all() if v.variant_type == 'mobile' and v.format in ('jpeg', 'png')]
        if fallbacks:
            return max(fallbacks, key=lambda v: v.width).image_url
        return self.mobile_image_url

    @property
    def mobile_variants_dict(self):
        if not self.mobile_image:
            return self.variants_dict
        grouped = {}
        for v in self.variants.all():
            if v.variant_type == 'mobile':
                grouped.setdefault(v.format, []).append({
                    'width': v.width,
                    'height': v.height,
                    'url': v.image_url,
                    'size': v.file_size,
                })
        return grouped

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        has_new_desktop = False
        has_new_mobile = False
        old_desktop_name = None
        old_mobile_name = None
        if is_new:
            if self.image:
                has_new_desktop = True
            if self.mobile_image:
                has_new_mobile = True
        else:
            orig = HeroSlider.objects.filter(pk=self.pk).values('image', 'mobile_image').first()
            if orig:
                if self.image and orig['image'] != self.image.name:
                    has_new_desktop = True
                    old_desktop_name = orig['image']
                if self.mobile_image and orig['mobile_image'] != self.mobile_image.name:
                    has_new_mobile = True
                    old_mobile_name = orig['mobile_image']

        super().save(*args, **kwargs)

        if old_desktop_name or old_mobile_name:
            try:
                from django.core.files.storage import default_storage
                if old_desktop_name:
                    default_storage.delete(old_desktop_name)
                if old_mobile_name:
                    default_storage.delete(old_mobile_name)
            except Exception:
                pass

        from .image_pipeline import ImagePipelineService
        if has_new_desktop:
            ImagePipelineService.enqueue_or_process(
                self, image_field_name='image', folder_prefix='hero_sliders', variant_type='desktop'
            )
        if has_new_mobile:
            ImagePipelineService.enqueue_or_process(
                self, image_field_name='mobile_image', folder_prefix='hero_sliders/mobile', variant_type='mobile'
            )

    def delete(self, *args, **kwargs):
        from .image_pipeline import ImagePipelineService
        ImagePipelineService.cleanup_instance_images(self, image_field_name='image', variant_type='desktop')
        ImagePipelineService.cleanup_instance_images(self, image_field_name='mobile_image', variant_type='mobile')
        super().delete(*args, **kwargs)


class HeroSliderVariant(models.Model):
    """Generated responsive variant for hero slider images."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    hero_slider = models.ForeignKey(HeroSlider, on_delete=models.CASCADE, related_name='variants')
    variant_type = models.CharField(max_length=20, default='desktop')  # 'desktop' or 'mobile'
    image = models.ImageField(upload_to='hero_sliders/variants/')
    format = models.CharField(max_length=10)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    file_size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def image_url(self):
        return image_field_url(self.image)

    class Meta:
        db_table = 'hero_slider_variants'
        verbose_name = 'Hero Slider Variant'
        verbose_name_plural = 'Hero Slider Variants'
        unique_together = ('hero_slider', 'variant_type', 'format', 'width')
        ordering = ['variant_type', 'width', 'format']

    def __str__(self):
        return f"{self.hero_slider} [{self.variant_type}] ({self.format} {self.width}w)"


class InstagramPost(models.Model):
    """Instagram gallery images for the homepage."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image = models.ImageField(upload_to='instagram_gallery/')
    link_url = models.CharField(max_length=500, blank=True, default='')
    is_active = models.BooleanField(default=True)
    display_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'instagram_posts'
        verbose_name = 'Instagram Post'
        verbose_name_plural = 'Instagram Posts'
        ordering = ['display_order']

    def __str__(self):
        return f"Instagram Post {self.display_order}"

    @property
    def image_url(self):
        return image_field_url(self.image)


# Load signals to ensure Next.js cache is purged on save
import apps.products.signals
