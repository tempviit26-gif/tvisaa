import io
import os
import shutil
import tempfile
import uuid
from decimal import Decimal
from PIL import Image, ImageOps

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings

from apps.products.image_pipeline import (
    ImagePipelineService,
    validate_image_file,
    detect_transparency,
    classify_image,
    generate_responsive_variants,
    sanitize_svg,
    ImageClassification,
)
from apps.products.models import (
    Category,
    CategoryVariant,
    Product,
    ProductImage,
    ProductImageVariant,
    HeroSlider,
    HeroSliderVariant,
)
from apps.tests.helpers import make_category, make_product


def create_test_image(format='JPEG', size=(800, 600), color=(200, 100, 50), mode='RGB', is_photo=False):
    """Helper to generate in-memory test image files."""
    buf = io.BytesIO()
    img = Image.new(mode, size, color)
    if is_photo:
        w, h = size
        pixels = [(x * 3 % 256, y * 5 % 256, (x + y) * 7 % 256) for y in range(h) for x in range(w)]
        img.putdata(pixels)

    if format.upper() == 'JPEG':
        img.save(buf, format='JPEG', quality=85)
    elif format.upper() == 'PNG':
        img.save(buf, format='PNG')
    elif format.upper() == 'WEBP':
        img.save(buf, format='WEBP', quality=85)
    elif format.upper() == 'AVIF':
        img.save(buf, format='AVIF', quality=75, speed=6)
    elif format.upper() == 'GIF':
        img.save(buf, format='GIF')
    buf.seek(0)
    ext = format.lower()
    return SimpleUploadedFile(f'test.{ext}', buf.getvalue(), content_type=f'image/{ext}')


class ImagePipelineValidationTests(TestCase):
    """Tests for image validation: file types, sizes, decompression bomb, and sanitization."""

    def test_valid_jpeg_passes_validation(self):
        file = create_test_image('JPEG')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'jpeg')
        self.assertEqual(result['width'], 800)
        self.assertEqual(result['height'], 600)

    def test_valid_png_passes_validation(self):
        file = create_test_image('PNG')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'png')

    def test_valid_webp_passes_validation(self):
        file = create_test_image('WEBP')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'webp')

    def test_valid_avif_passes_validation(self):
        file = create_test_image('AVIF')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'avif')

    def test_valid_gif_passes_validation(self):
        file = create_test_image('GIF')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'gif')

    def test_valid_svg_passes_validation(self):
        svg_content = b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><circle cx="50" cy="50" r="40"/></svg>'
        file = SimpleUploadedFile('test.svg', svg_content, content_type='image/svg+xml')
        result = validate_image_file(file)
        self.assertEqual(result['format'], 'svg')

    def test_svg_sanitization_removes_scripts(self):
        malicious_svg = (
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)">'
            b'<script>alert("xss")</script>'
            b'<circle cx="50" cy="50" r="40"/>'
            b'</svg>'
        )
        clean = sanitize_svg(malicious_svg)
        self.assertNotIn(b'<script>', clean.lower())
        self.assertNotIn(b'onload', clean.lower())
        self.assertIn(b'<circle', clean.lower())

    def test_svg_entity_injection_rejected(self):
        xxe_svg = b'<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg>&xxe;</svg>'
        with self.assertRaises(ValidationError) as ctx:
            sanitize_svg(xxe_svg)
        self.assertIn('disallowed entity declarations', str(ctx.exception))

    def test_palette_image_with_transparency_preserves_alpha(self):
        # Create a palette image with transparency
        img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        # Draw opaque circle in center
        for x in range(30, 70):
            for y in range(30, 70):
                img.putpixel((x, y), (255, 0, 0, 255))
        p_img = img.convert("P")
        variants = generate_responsive_variants(p_img, classification=ImageClassification.CUTOUT, target_widths=[100])
        self.assertTrue(any(v['format'] == 'png' for v in variants))
        self.assertTrue(any(v['format'] == 'webp' for v in variants))

    def test_disguised_non_image_raises_validation_error(self):
        fake_image = SimpleUploadedFile('malicious.jpg', b'Not a real image file content', content_type='image/jpeg')
        with self.assertRaises(ValidationError) as ctx:
            validate_image_file(fake_image)
        self.assertIn('Invalid or corrupt', str(ctx.exception))

    def test_oversize_file_raises_validation_error(self):
        file = create_test_image('JPEG')
        # Simulate max 1KB limit for test
        with self.assertRaises(ValidationError) as ctx:
            validate_image_file(file, max_size_bytes=100)
        self.assertIn('exceeds maximum allowed size', str(ctx.exception))

    def test_decompression_bomb_protection(self):
        # 10000x6000 image = 60MP > 50MP limit
        file = create_test_image('JPEG', size=(10000, 6000))
        with self.assertRaises(ValidationError) as ctx:
            validate_image_file(file, max_pixels=50_000_000)
        self.assertIn('exceed maximum safe limit', str(ctx.exception).lower())


class ImageClassificationAndOutputRulesTests(TestCase):
    """Tests for image analysis: transparency detection, flat graphics vs photos, and output rules."""

    def test_detect_transparency_true_when_alpha_present(self):
        # Image with alpha values < 255
        img = Image.new('RGBA', (100, 100), (255, 0, 0, 0)) # fully transparent
        self.assertTrue(detect_transparency(img))

    def test_detect_transparency_false_when_all_pixels_opaque(self):
        # RGBA image but all alpha values are 255
        img = Image.new('RGBA', (100, 100), (255, 0, 0, 255))
        self.assertFalse(detect_transparency(img))

    def test_classification_cutout_for_transparent_image(self):
        img = Image.new('RGBA', (100, 100), (255, 0, 0, 128))
        classification = classify_image(img, original_format='png')
        self.assertEqual(classification, ImageClassification.CUTOUT)

    def test_classification_photo_for_opaque_high_color_image(self):
        # Standard RGB image with thousands of distinct colors
        img = Image.new('RGB', (100, 100))
        pixels = [(x * 2 % 256, y * 2 % 256, (x + y) * 2 % 256) for y in range(100) for x in range(100)]
        img.putdata(pixels)
        classification = classify_image(img, original_format='jpeg')
        self.assertEqual(classification, ImageClassification.PHOTO)

    def test_classification_flat_graphic_for_low_color_image(self):
        # Simple flat 2-color graphic
        img = Image.new('RGB', (100, 100), (255, 255, 255))
        classification = classify_image(img, original_format='png')
        self.assertEqual(classification, ImageClassification.FLAT_GRAPHIC)

    def test_variants_generation_photo_rules(self):
        # Photo -> AVIF + WebP + JPEG fallback, no upscale
        img = Image.new('RGB', (1000, 800), (200, 100, 50))
        variants = generate_responsive_variants(img, ImageClassification.PHOTO, target_widths=[400, 800, 1200, 1600])
        # Since original width is 1000, only 400, 800, and 1000 (never 1200 or 1600)
        widths = sorted(list(set(v['width'] for v in variants)))
        self.assertEqual(widths, [400, 800, 1000])

        formats = set(v['format'] for v in variants)
        self.assertEqual(formats, {'avif', 'webp', 'jpeg'})

    def test_variants_generation_cutout_rules(self):
        # Cutout -> AVIF + WebP + PNG fallback
        img = Image.new('RGBA', (600, 600), (255, 0, 0, 128))
        variants = generate_responsive_variants(img, ImageClassification.CUTOUT, target_widths=[400, 800])
        formats = set(v['format'] for v in variants)
        self.assertEqual(formats, {'avif', 'webp', 'png'})

    def test_variants_generation_flat_graphic_rules(self):
        # Flat graphic -> Lossless WebP + PNG fallback (no AVIF per adjustment)
        img = Image.new('RGB', (500, 500), (255, 255, 255))
        variants = generate_responsive_variants(img, ImageClassification.FLAT_GRAPHIC, target_widths=[400])
        formats = set(v['format'] for v in variants)
        self.assertEqual(formats, {'webp', 'png'})
        self.assertNotIn('avif', formats)


class ImagePipelineModelIntegrationTests(TestCase):
    """Tests for model creation, variant generation, storage cleanup, and API serialization."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.storage_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.FileSystemStorage",
                },
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                },
            }
        )
        self.storage_override.enable()
        self.cat = make_category(name='Necklaces', slug='necklaces')
        self.product = make_product(self.cat, name='Diamond Necklace')

    def tearDown(self):
        self.storage_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_product_image_save_generates_variants(self):
        file = create_test_image('JPEG', size=(1200, 1200), is_photo=True)
        prod_img = ProductImage.objects.create(
            product=self.product,
            image=file,
            is_primary=True,
        )

        variants = prod_img.variants.all()
        self.assertTrue(variants.exists())

        # Verify widths present: 400, 800, 1200
        widths = set(v.width for v in variants)
        self.assertEqual(widths, {400, 800, 1200})

        # Verify formats: avif, webp, jpeg
        formats = set(v.format for v in variants)
        self.assertEqual(formats, {'avif', 'webp', 'jpeg'})

        # Verify image properties stored on parent
        self.assertEqual(prod_img.width, 1200)
        self.assertEqual(prod_img.height, 1200)
        self.assertTrue(prod_img.content_hash)

    def test_product_image_delete_cleans_up_storage(self):
        file = create_test_image('PNG', size=(400, 400))
        prod_img = ProductImage.objects.create(
            product=self.product,
            image=file,
        )
        variant_paths = [v.image.name for v in prod_img.variants.all()]
        original_path = prod_img.image.name

        from django.core.files.storage import default_storage
        self.assertTrue(default_storage.exists(original_path))
        for vp in variant_paths:
            self.assertTrue(default_storage.exists(vp))

        # Delete model instance
        prod_img.delete()

        # Confirm all files removed from storage
        self.assertFalse(default_storage.exists(original_path))
        for vp in variant_paths:
            self.assertFalse(default_storage.exists(vp))


class CategoryImagePipelineTests(TestCase):
    """Tests for Category model image pipeline processing and cleanup."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.storage_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
            Q_CLUSTER={'sync': True},
        )
        self.storage_override.enable()

    def tearDown(self):
        self.storage_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_category_save_generates_variants_and_cleanup_on_delete(self):
        file = create_test_image('JPEG', size=(800, 600), is_photo=True)
        cat = Category.objects.create(
            name="Earrings",
            slug="earrings",
            image=file,
        )

        variants = cat.variants.all()
        self.assertTrue(variants.exists())
        widths = set(v.width for v in variants)
        self.assertEqual(widths, {400, 800})

        self.assertTrue(cat.fallback_url)
        self.assertIn('webp', cat.variants_dict)
        self.assertIn('avif', cat.variants_dict)

        original_path = cat.image.name
        variant_paths = [v.image.name for v in cat.variants.all()]

        from django.core.files.storage import default_storage
        self.assertTrue(default_storage.exists(original_path))
        for vp in variant_paths:
            self.assertTrue(default_storage.exists(vp))

        cat.delete()
        self.assertFalse(default_storage.exists(original_path))
        for vp in variant_paths:
            self.assertFalse(default_storage.exists(vp))


class HeroSliderImagePipelineTests(TestCase):
    """Tests for HeroSlider desktop and mobile image pipeline processing and cleanup."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.storage_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
            Q_CLUSTER={'sync': True},
        )
        self.storage_override.enable()

    def tearDown(self):
        self.storage_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_hero_slider_desktop_and_mobile_variants(self):
        desktop_file = create_test_image('JPEG', size=(1600, 900), is_photo=True)
        mobile_file = create_test_image('JPEG', size=(800, 1000), is_photo=True)

        hero = HeroSlider.objects.create(
            title="Spring Collection",
            image=desktop_file,
            mobile_image=mobile_file,
        )

        desktop_variants = hero.variants.filter(variant_type='desktop')
        mobile_variants = hero.variants.filter(variant_type='mobile')

        self.assertTrue(desktop_variants.exists())
        self.assertTrue(mobile_variants.exists())

        self.assertEqual(set(v.width for v in desktop_variants), {400, 800, 1200, 1600})
        self.assertEqual(set(v.width for v in mobile_variants), {400, 800})

        self.assertTrue(hero.fallback_url)
        self.assertTrue(hero.mobile_fallback_url)
        self.assertIn('webp', hero.variants_dict)
        self.assertIn('webp', hero.mobile_variants_dict)

        from django.core.files.storage import default_storage
        d_orig = hero.image.name
        m_orig = hero.mobile_image.name
        d_vars = [v.image.name for v in desktop_variants]
        m_vars = [v.image.name for v in mobile_variants]

        hero.delete()
        self.assertFalse(default_storage.exists(d_orig))
        self.assertFalse(default_storage.exists(m_orig))
        for p in d_vars + m_vars:
            self.assertFalse(default_storage.exists(p))


class ProcessProductImagesManagementCommandTests(TestCase):
    """Tests for the process_product_images backfill management command."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.storage_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            STORAGES={
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
            },
            Q_CLUSTER={'sync': True},
        )
        self.storage_override.enable()

        self.category = make_category(name='Rings', slug='rings')
        self.product = make_product(name='Diamond Ring', category=self.category)

    def tearDown(self):
        self.storage_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_management_command_backfill(self):
        from django.core.management import call_command
        # Create an image without auto-generating variants (clear variants)
        file = create_test_image('JPEG', size=(800, 600), is_photo=True)
        prod_img = ProductImage.objects.create(
            product=self.product,
            image=file,
        )
        prod_img.variants.all().delete()
        self.assertEqual(prod_img.variants.count(), 0)

        out = io.StringIO()
        call_command('process_product_images', '--model=products', stdout=out)
        output_text = out.getvalue()

        self.assertIn("Notice: Existing images were previously stored and flattened to JPEG", output_text)
        self.assertIn("Total images processed: 1", output_text)
        self.assertTrue(prod_img.variants.exists())


class SerializersImageVariantsTests(TestCase):
    """Tests for serializers exposing fallback_url and variants while keeping image_url intact."""

    def setUp(self):
        self.category = make_category(name='Necklaces', slug='necklaces')
        self.product = make_product(name='Gold Necklace', category=self.category)

    def test_product_image_serializer_fields(self):
        from apps.products.serializers import ProductImageSerializer
        prod_img = ProductImage.objects.create(
            product=self.product,
            image=create_test_image('JPEG', size=(800, 600), is_photo=True),
        )
        serializer = ProductImageSerializer(prod_img)
        data = serializer.data

        self.assertIn('image_url', data)
        self.assertIn('fallback_url', data)
        self.assertIn('variants', data)
        self.assertIn('webp', data['variants'])
        self.assertIn('avif', data['variants'])

    def test_category_serializer_fields(self):
        from apps.products.serializers import CategorySerializer, CategoryListSerializer
        cat = Category.objects.create(
            name='Bangles',
            slug='bangles',
            image=create_test_image('JPEG', size=(800, 600), is_photo=True),
        )
        data1 = CategorySerializer(cat).data
        data2 = CategoryListSerializer(cat).data

        self.assertIn('image_url', data1)
        self.assertIn('fallback_url', data1)
        self.assertIn('variants', data1)

        self.assertIn('image_url', data2)
        self.assertIn('fallback_url', data2)
        self.assertIn('variants', data2)

    def test_hero_slider_serializer_fields(self):
        from apps.products.serializers import HeroSliderSerializer
        hero = HeroSlider.objects.create(
            title='Summer Glam',
            image=create_test_image('JPEG', size=(1200, 800), is_photo=True),
            mobile_image=create_test_image('JPEG', size=(800, 800), is_photo=True),
        )
        data = HeroSliderSerializer(hero).data

        self.assertIn('image_url', data)
        self.assertIn('fallback_url', data)
        self.assertIn('variants', data)
        self.assertIn('mobile_image_url', data)
        self.assertIn('mobile_fallback_url', data)
        self.assertIn('mobile_variants', data)

    def test_missing_variants_graceful_fallbacks(self):
        """
        Verify that if variants are missing (e.g. background worker not running or job failed),
        models and serializers still return a usable fallback image URL and empty variants.
        """
        from apps.products.serializers import (
            ProductImageSerializer,
            CategorySerializer,
            HeroSliderSerializer,
            ProductListSerializer,
        )

        # 1. ProductImage without variants
        prod_img = ProductImage.objects.create(
            product=self.product,
            image=create_test_image('JPEG', size=(800, 600)),
        )
        prod_img.variants.all().delete()
        self.assertEqual(prod_img.variants.count(), 0)
        self.assertEqual(prod_img.fallback_url, prod_img.image_url)

        img_data = ProductImageSerializer(prod_img).data
        self.assertEqual(img_data['fallback_url'], prod_img.image_url)
        self.assertEqual(img_data['variants'], {})

        # 2. Product in listing without variants
        list_data = ProductListSerializer(self.product).data
        self.assertTrue(list_data['primary_image'])
        self.assertEqual(list_data['primary_image_fallback'], list_data['primary_image'])
        self.assertEqual(list_data['primary_image_variants'], {})

        # 3. Category without variants
        cat = Category.objects.create(
            name='Pendants',
            slug='pendants',
            image=create_test_image('JPEG', size=(600, 600)),
        )
        cat.variants.all().delete()
        self.assertEqual(cat.fallback_url, cat.image_url)
        cat_data = CategorySerializer(cat).data
        self.assertEqual(cat_data['fallback_url'], cat.image_url)
        self.assertEqual(cat_data['variants'], {})

        # 4. HeroSlider without variants
        hero = HeroSlider.objects.create(
            title='Autumn Edit',
            image=create_test_image('JPEG', size=(1200, 600)),
            mobile_image=create_test_image('JPEG', size=(600, 800)),
        )
        hero.variants.all().delete()
        self.assertEqual(hero.fallback_url, hero.image_url)
        self.assertEqual(hero.mobile_fallback_url, hero.mobile_image_url)
        hero_data = HeroSliderSerializer(hero).data
        self.assertEqual(hero_data['fallback_url'], hero.image_url)
        self.assertEqual(hero_data['mobile_fallback_url'], hero.mobile_image_url)
        self.assertEqual(hero_data['variants'], {})
        self.assertEqual(hero_data['mobile_variants'], {})


