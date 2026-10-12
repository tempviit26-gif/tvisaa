import enum
import hashlib
import io
import logging
import os
import re
from typing import Dict, List, Optional, Tuple, Any

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.text import slugify
from PIL import Image, ImageOps

logger = logging.getLogger('apps.products.image_pipeline')

# Initialize HEIF/HEIC support if available
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


class ImageClassification(str, enum.Enum):
    PHOTO = 'photo'
    CUTOUT = 'cutout'
    FLAT_GRAPHIC = 'flat_graphic'
    SVG = 'svg'


import xml.etree.ElementTree as ET

# Register SVG namespace so serialized output doesn't get prefixed with ns0:
ET.register_namespace('', 'http://www.w3.org/2000/svg')
ET.register_namespace('xlink', 'http://www.w3.org/1999/xlink')

def sanitize_svg(content: bytes) -> bytes:
    """
    Sanitize SVG markup by parsing XML structure and removing all
    disallowed tags (script, object, embed, foreignObject, iframe),
    inline on* event handlers, and javascript: URIs.
    Rejects entity declarations to prevent XXE attacks.
    """
    # Reject entity / DOCTYPE expansion attacks
    content_upper = content.upper()
    if b'<!ENTITY' in content_upper or b'SYSTEM' in content_upper:
        raise ValidationError("SVG contains disallowed entity declarations.")

    try:
        text = content.decode('utf-8')
    except UnicodeDecodeError:
        text = content.decode('latin-1')

    # Remove DOCTYPE declaration
    text = re.sub(r'<!DOCTYPE[^>]*>', '', text, flags=re.IGNORECASE)

    try:
        root = ET.fromstring(text)
    except Exception as e:
        raise ValidationError(f"Invalid or malformed SVG: {e}")

    disallowed_tags = {'script', 'object', 'embed', 'foreignobject', 'applet', 'iframe'}

    def clean_element(elem):
        children_to_remove = []
        for child in list(elem):
            tag_name = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
            if tag_name in disallowed_tags:
                children_to_remove.append(child)
            else:
                clean_element(child)

        for child in children_to_remove:
            elem.remove(child)

        attrs_to_remove = []
        for attr, val in elem.attrib.items():
            attr_name = attr.split('}')[-1].lower() if '}' in attr else attr.lower()
            if attr_name.startswith('on'):
                attrs_to_remove.append(attr)
            elif attr_name in ('href', 'src') or 'href' in attr_name:
                cleaned_val = re.sub(r'\s+', '', str(val).lower())
                if cleaned_val.startswith(('javascript:', 'data:text/html', 'vbscript:')):
                    attrs_to_remove.append(attr)

        for attr in attrs_to_remove:
            del elem.attrib[attr]

    clean_element(root)

    return ET.tostring(root, encoding='utf-8')


def validate_image_file(
    file_obj,
    max_size_bytes: int = 15 * 1024 * 1024,
    max_pixels: int = 50_000_000
) -> Dict[str, Any]:
    """
    Validate uploaded image for real file type, size limits, and decompression bombs.
    Supports JPEG, PNG, WebP, AVIF, GIF, HEIC/HEIF, and SVG.
    """
    # 1. Size check
    file_size = getattr(file_obj, 'size', None)
    if file_size is None:
        file_obj.seek(0, os.SEEK_END)
        file_size = file_obj.tell()
        file_obj.seek(0)

    if file_size > max_size_bytes:
        raise ValidationError(
            f'Image size ({file_size / (1024 * 1024):.1f}MB) exceeds maximum allowed size ({max_size_bytes / (1024 * 1024):.0f}MB).'
        )

    file_obj.seek(0)
    content = file_obj.read()
    file_obj.seek(0)

    # 2. SVG detection & validation
    stripped_start = content.lstrip()[:1000].lower()
    if b'<svg' in stripped_start or (b'<?xml' in stripped_start and b'<svg' in content[:4096].lower()):
        if b'<svg' not in content.lower():
            raise ValidationError('Invalid or corrupt SVG file.')
        sanitized_content = sanitize_svg(content)
        return {
            'format': 'svg',
            'width': None,
            'height': None,
            'is_svg': True,
            'content': sanitized_content,
            'file_size': len(sanitized_content),
        }

    # 3. Raster image validation
    try:
        # Enforce decompression bomb limit
        old_max_pixels = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = max_pixels

        buf = io.BytesIO(content)
        img = Image.open(buf)
        img.load()  # Read full pixel data to verify against corruption

        width, height = img.size
        pixel_count = width * height
        if pixel_count > max_pixels:
            raise ValidationError(
                f'Image dimensions ({width}x{height} = {pixel_count} pixels) exceed maximum safe limit ({max_pixels} pixels).'
            )

        format_name = (img.format or '').lower()
        allowed_formats = {'jpeg', 'png', 'webp', 'avif', 'gif', 'heif', 'heic'}
        if format_name not in allowed_formats:
            raise ValidationError(f'Unsupported image format: {img.format}.')

        return {
            'format': format_name,
            'width': width,
            'height': height,
            'is_svg': False,
            'image': img,
            'content': content,
            'file_size': len(content),
        }
    except ValidationError:
        raise
    except Image.DecompressionBombError as e:
        raise ValidationError(f'Image dimensions exceed maximum safe limit: {e}')
    except Exception as e:
        raise ValidationError(f'Invalid or corrupt image file: {e}')
    finally:
        Image.MAX_IMAGE_PIXELS = old_max_pixels


def detect_transparency(img: Image.Image) -> bool:
    """
    Check if an image actually contains visible transparent pixels.
    Returns True only if the image has an alpha channel AND at least one pixel with alpha < 255.
    """
    if img.mode in ('RGBA', 'LA'):
        alpha = img.getchannel('A')
        min_alpha, _ = alpha.getextrema()
        return min_alpha < 255

    if img.mode == 'P':
        # Palette mode with transparency info
        if 'transparency' in img.info:
            return True
        converted = img.convert('RGBA')
        return detect_transparency(converted)

    return False


def classify_image(img: Image.Image, original_format: str = 'jpeg') -> ImageClassification:
    """Classify image into PHOTO, CUTOUT, FLAT_GRAPHIC, or SVG."""
    if original_format.lower() == 'svg':
        return ImageClassification.SVG

    # Check transparency
    if detect_transparency(img):
        return ImageClassification.CUTOUT

    # Check for flat graphics (few unique colors)
    try:
        sample = img.convert('RGB')
        colors = sample.getcolors(maxcolors=257)
        if colors is not None and len(colors) <= 256:
            return ImageClassification.FLAT_GRAPHIC
    except Exception:
        pass

    return ImageClassification.PHOTO


def normalize_image(img: Image.Image) -> Image.Image:
    """
    Normalize image: apply EXIF orientation transpose, convert color spaces to sRGB/RGB,
    and strip unnecessary metadata.
    """
    img = ImageOps.exif_transpose(img)

    # Normalize color mode
    if img.mode in ('RGBA', 'LA', 'PA'):
        # Keep RGBA for transparent images
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
    elif img.mode == 'P':
        if detect_transparency(img):
            img = img.convert('RGBA')
        else:
            img = img.convert('RGB')
    elif img.mode in ('CMYK', '1', 'L', 'LAB'):
        img = img.convert('RGB')

    # Strip metadata dict
    img.info = {}
    return img


def generate_responsive_variants(
    img: Image.Image,
    classification: ImageClassification,
    target_widths: List[int] = [400, 800, 1200, 1600],
    avif_speed: int = 7,
) -> List[Dict[str, Any]]:
    """
    Generate responsive variants for the given image based on its classification.
    Never upscales beyond the original image width.
    """
    if classification == ImageClassification.SVG:
        return []

    norm_img = normalize_image(img)
    if classification == ImageClassification.PHOTO and norm_img.mode != 'RGB':
        norm_img = norm_img.convert('RGB')

    orig_w, orig_h = norm_img.size

    # Filter target widths <= original width; ensure original width is included if not present
    widths = [w for w in target_widths if w < orig_w]
    if orig_w not in widths:
        widths.append(orig_w)
    widths = sorted(widths)

    variants = []

    for w in widths:
        if w == orig_w:
            resized = norm_img
            h = orig_h
        else:
            h = max(1, round(orig_h * (w / orig_w)))
            resized = norm_img.resize((w, h), Image.Resampling.LANCZOS)

        # Output rule 1: Standard Photos -> WebP + AVIF + Progressive JPEG
        if classification == ImageClassification.PHOTO:
            # 1. AVIF
            avif_buf = io.BytesIO()
            resized.save(avif_buf, format='AVIF', quality=75, speed=avif_speed)
            variants.append({
                'format': 'avif',
                'width': w,
                'height': h,
                'content': avif_buf.getvalue(),
                'file_size': len(avif_buf.getvalue()),
            })

            # 2. WebP
            webp_buf = io.BytesIO()
            resized.save(webp_buf, format='WEBP', quality=82, method=4)
            variants.append({
                'format': 'webp',
                'width': w,
                'height': h,
                'content': webp_buf.getvalue(),
                'file_size': len(webp_buf.getvalue()),
            })

            # 3. JPEG fallback
            jpeg_buf = io.BytesIO()
            resized.convert('RGB').save(jpeg_buf, format='JPEG', quality=80, progressive=True, optimize=True)
            variants.append({
                'format': 'jpeg',
                'width': w,
                'height': h,
                'content': jpeg_buf.getvalue(),
                'file_size': len(jpeg_buf.getvalue()),
            })

        # Output rule 2: Transparent Cutouts -> WebP + AVIF with alpha + PNG fallback
        elif classification == ImageClassification.CUTOUT:
            # 1. AVIF with alpha
            avif_buf = io.BytesIO()
            resized.save(avif_buf, format='AVIF', quality=75, speed=avif_speed)
            variants.append({
                'format': 'avif',
                'width': w,
                'height': h,
                'content': avif_buf.getvalue(),
                'file_size': len(avif_buf.getvalue()),
            })

            # 2. WebP with alpha
            webp_buf = io.BytesIO()
            resized.save(webp_buf, format='WEBP', quality=82, method=4)
            variants.append({
                'format': 'webp',
                'width': w,
                'height': h,
                'content': webp_buf.getvalue(),
                'file_size': len(webp_buf.getvalue()),
            })

            # 3. PNG fallback
            png_buf = io.BytesIO()
            resized.save(png_buf, format='PNG', optimize=True)
            variants.append({
                'format': 'png',
                'width': w,
                'height': h,
                'content': png_buf.getvalue(),
                'file_size': len(png_buf.getvalue()),
            })

        # Output rule 3: Flat Graphics -> Lossless WebP + PNG fallback (no AVIF per adjustment)
        elif classification == ImageClassification.FLAT_GRAPHIC:
            # 1. Lossless WebP
            webp_buf = io.BytesIO()
            resized.save(webp_buf, format='WEBP', lossless=True)
            variants.append({
                'format': 'webp',
                'width': w,
                'height': h,
                'content': webp_buf.getvalue(),
                'file_size': len(webp_buf.getvalue()),
            })

            # 2. PNG fallback
            png_buf = io.BytesIO()
            resized.save(png_buf, format='PNG', optimize=True)
            variants.append({
                'format': 'png',
                'width': w,
                'height': h,
                'content': png_buf.getvalue(),
                'file_size': len(png_buf.getvalue()),
            })

    return variants


def process_image_task(
    app_label: str,
    model_name: str,
    instance_id: str,
    image_field_name: str,
    folder_prefix: str,
    variant_type: str = 'desktop',
):
    """Async task run by django-q2 worker cluster."""
    from django.apps import apps
    try:
        model = apps.get_model(app_label, model_name)
        instance = model.objects.filter(pk=instance_id).first()
        if not instance:
            logger.warning("process_image_task: %s %s not found.", model_name, instance_id)
            return
        ImagePipelineService.process_and_save_variants(
            instance=instance,
            image_field_name=image_field_name,
            folder_prefix=folder_prefix,
            variant_type=variant_type,
        )
    except Exception as e:
        logger.error("process_image_task error for %s %s: %s", model_name, instance_id, e, exc_info=True)
        raise


class ImagePipelineService:
    """
    Reusable processing service for ProductImage, HeroSlider, and Category uploads.
    Handles validation, normalization, responsive variant creation, storage, and cleanup.
    """

    @classmethod
    def enqueue_or_process(
        cls,
        instance,
        image_field_name: str = 'image',
        folder_prefix: str = 'products',
        variant_type: str = 'desktop',
        sync: bool = False,
    ):
        """
        Dispatches processing to django-q2 async queue on transaction commit,
        or runs synchronously if sync=True or in test/sync mode.
        """
        from django.conf import settings
        is_sync = sync or getattr(settings, 'Q_CLUSTER', {}).get('sync', False)

        if is_sync:
            cls.process_and_save_variants(
                instance=instance,
                image_field_name=image_field_name,
                folder_prefix=folder_prefix,
                variant_type=variant_type,
            )
        else:
            from django_q.tasks import async_task
            from django.db import transaction

            app_label = instance._meta.app_label
            model_name = instance._meta.model_name
            pk = str(instance.pk)

            def _dispatch():
                async_task(
                    'apps.products.image_pipeline.process_image_task',
                    app_label,
                    model_name,
                    pk,
                    image_field_name,
                    folder_prefix,
                    variant_type,
                )

            transaction.on_commit(_dispatch)

    @staticmethod
    def process_and_save_variants(
        instance,
        image_field_name: str = 'image',
        folder_prefix: str = 'products',
        target_widths: List[int] = [400, 800, 1200, 1600],
        variant_type: str = 'desktop',
        avif_speed: int = 7,
    ):
        """Process image upload on model instance and persist variants."""
        image_file = getattr(instance, image_field_name, None)
        if not image_file or not hasattr(image_file, 'file'):
            return

        validated = validate_image_file(image_file)
        try:
            image_file.close()
        except Exception:
            pass
        content_hash = hashlib.sha256(validated['content']).hexdigest()[:16]

        created_files = []

        try:
            from apps.products.models import (
                ProductImage,
                Category,
                HeroSlider,
                ProductImageVariant,
                CategoryVariant,
                HeroSliderVariant,
            )

            is_hero_mobile = isinstance(instance, HeroSlider) and variant_type == 'mobile'

            if validated['is_svg']:
                if image_file and image_file.name:
                    try:
                        default_storage.delete(image_file.name)
                    except Exception:
                        pass
                    default_storage.save(image_file.name, ContentFile(validated['content']))

                if is_hero_mobile:
                    instance.mobile_format = 'svg'
                    instance.mobile_width = None
                    instance.mobile_height = None
                    instance.mobile_has_alpha = True
                    instance.mobile_file_size = validated['file_size']
                    instance.mobile_content_hash = content_hash
                    instance.save(update_fields=[
                        'mobile_format', 'mobile_width', 'mobile_height',
                        'mobile_has_alpha', 'mobile_file_size', 'mobile_content_hash'
                    ])
                else:
                    instance.format = 'svg'
                    instance.width = None
                    instance.height = None
                    instance.has_alpha = True
                    instance.file_size = validated['file_size']
                    instance.content_hash = content_hash
                    instance.save(update_fields=[
                        'format', 'width', 'height', 'has_alpha', 'file_size', 'content_hash'
                    ])
                return

            img = validated['image']
            classification = classify_image(img, original_format=validated['format'])

            if is_hero_mobile:
                instance.mobile_width = validated['width']
                instance.mobile_height = validated['height']
                instance.mobile_format = validated['format']
                instance.mobile_has_alpha = (classification == ImageClassification.CUTOUT)
                instance.mobile_file_size = validated['file_size']
                instance.mobile_content_hash = content_hash
            else:
                instance.width = validated['width']
                instance.height = validated['height']
                instance.format = validated['format']
                instance.has_alpha = (classification == ImageClassification.CUTOUT)
                instance.file_size = validated['file_size']
                instance.content_hash = content_hash

            # Generate variants
            variants_data = generate_responsive_variants(
                img,
                classification=classification,
                target_widths=target_widths,
                avif_speed=avif_speed,
            )

            # Persist files to storage first
            saved_variants = []
            for v in variants_data:
                variant_filename = f"{folder_prefix}/variants/{instance.pk}_{content_hash}_{v['width']}w.{v['format']}"
                saved_path = default_storage.save(variant_filename, ContentFile(v['content']))
                created_files.append(saved_path)
                saved_variants.append({
                    'path': saved_path,
                    'format': v['format'],
                    'width': v['width'],
                    'height': v['height'],
                    'file_size': v['file_size'],
                })

            # Atomically update DB and cleanup old variant records
            from django.db import transaction
            with transaction.atomic():
                if hasattr(instance, 'variants'):
                    if isinstance(instance, HeroSlider):
                        existing_variants = instance.variants.filter(variant_type=variant_type)
                    else:
                        existing_variants = instance.variants.all()

                    for old_v in existing_variants:
                        if old_v.image and old_v.image.name:
                            try:
                                if hasattr(old_v.image, 'close'):
                                    old_v.image.close()
                                if hasattr(old_v.image, 'file') and hasattr(old_v.image.file, 'close'):
                                    old_v.image.file.close()
                            except Exception:
                                pass
                            try:
                                default_storage.delete(old_v.image.name)
                            except Exception:
                                pass
                    existing_variants.delete()

                for sv in saved_variants:
                    if isinstance(instance, ProductImage):
                        ProductImageVariant.objects.create(
                            product_image=instance,
                            image=sv['path'],
                            format=sv['format'],
                            width=sv['width'],
                            height=sv['height'],
                            file_size=sv['file_size'],
                        )
                    elif isinstance(instance, Category):
                        CategoryVariant.objects.create(
                            category=instance,
                            image=sv['path'],
                            format=sv['format'],
                            width=sv['width'],
                            height=sv['height'],
                            file_size=sv['file_size'],
                        )
                    elif isinstance(instance, HeroSlider):
                        HeroSliderVariant.objects.create(
                            hero_slider=instance,
                            variant_type=variant_type,
                            image=sv['path'],
                            format=sv['format'],
                            width=sv['width'],
                            height=sv['height'],
                            file_size=sv['file_size'],
                        )

                # Update instance metadata in DB
                if is_hero_mobile:
                    instance.save(update_fields=[
                        'mobile_width', 'mobile_height', 'mobile_format',
                        'mobile_has_alpha', 'mobile_file_size', 'mobile_content_hash'
                    ])
                else:
                    instance.save(update_fields=[
                        'width', 'height', 'format', 'has_alpha', 'file_size', 'content_hash'
                    ])

        except Exception as e:
            # Clean up partially created files on failure
            for path in created_files:
                try:
                    default_storage.delete(path)
                except Exception:
                    pass
            logger.error("Image pipeline failed for %s: %s", folder_prefix, e)
            raise

    @staticmethod
    def cleanup_instance_images(instance, image_field_name: str = 'image', variant_type: str = None):
        """Delete original and all variants when image record is deleted."""
        image_field = getattr(instance, image_field_name, None)
        if image_field:
            try:
                if hasattr(image_field, 'close'):
                    image_field.close()
                if hasattr(image_field, 'file') and hasattr(image_field.file, 'close'):
                    image_field.file.close()
            except Exception:
                pass

        if image_field and image_field.name:
            try:
                default_storage.delete(image_field.name)
            except Exception as e:
                logger.warning("Failed to delete original image %s: %s", image_field.name, e)

        # Delete variants
        if hasattr(instance, 'variants'):
            query = instance.variants.filter(variant_type=variant_type) if variant_type else instance.variants.all()
            for variant in query:
                if variant.image:
                    try:
                        if hasattr(variant.image, 'close'):
                            variant.image.close()
                        if hasattr(variant.image, 'file') and hasattr(variant.image.file, 'close'):
                            variant.image.file.close()
                    except Exception:
                        pass
                    if variant.image.name:
                        try:
                            default_storage.delete(variant.image.name)
                        except Exception as e:
                            logger.warning("Failed to delete variant %s: %s", variant.image.name, e)
            query.delete()
