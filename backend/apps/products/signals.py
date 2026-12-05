import logging
from concurrent.futures import ThreadPoolExecutor
import requests
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.conf import settings

logger = logging.getLogger(__name__)

# Reusable HTTP session with connection pooling for revalidation requests
_revalidate_session = requests.Session()

# Bounded thread pool executor to prevent thread exhaustion during bulk updates
_REVALIDATE_EXECUTOR = ThreadPoolExecutor(
    max_workers=4,
    thread_name_prefix="NextJS-Revalidate",
)


def _clean_env_value(value):
    """Normalize env/config strings (trim spaces + accidental quotes)."""
    if value is None:
        return ''
    if not isinstance(value, str):
        return str(value)
    return value.strip().strip('"').strip("'")


def revalidate_nextjs(tags):
    """
    Calls the Next.js /api/revalidate endpoint to purge its ISR cache
    for the given tags in a single batch HTTP payload.
    """
    if not tags:
        return

    # Normalize and deduplicate tags while preserving order
    clean_tags = list(dict.fromkeys(str(t).strip() for t in tags if t and str(t).strip()))
    if not clean_tags:
        return

    frontend_url = _clean_env_value(getattr(settings, 'FRONTEND_URL', ''))
    secret = _clean_env_value(getattr(settings, 'REVALIDATION_SECRET', ''))

    # Fallback: if FRONTEND_URL is missing, use the first CORS origin.
    if not frontend_url:
        cors_origins = getattr(settings, 'CORS_ALLOWED_ORIGINS', []) or []
        if cors_origins:
            frontend_url = _clean_env_value(cors_origins[0])

    if not frontend_url or not secret:
        missing = []
        if not frontend_url:
            missing.append('FRONTEND_URL')
        if not secret:
            missing.append('REVALIDATION_SECRET')
        logger.warning(
            "Next.js revalidation skipped: missing %s.",
            ", ".join(missing),
        )
        return

    if not frontend_url.startswith(('http://', 'https://')):
        frontend_url = f"https://{frontend_url}"

    frontend_url = frontend_url.rstrip('/')

    try:
        # Send consolidated batch payload with backwards compatibility for single 'tag'
        payload = {
            "secret": secret,
            "tags": clean_tags,
            "tag": clean_tags[0],
        }
        response = _revalidate_session.post(
            f"{frontend_url}/api/revalidate",
            json=payload,
            timeout=5,
        )
        if response.status_code == 200:
            logger.info("Revalidated Next.js cache tags: %s", clean_tags)
        elif response.status_code == 401:
            logger.error(
                "Revalidation unauthorized for tags %s. "
                "Check that REVALIDATION_SECRET matches on both Django and Vercel.",
                clean_tags,
            )
        else:
            logger.warning(
                "Revalidation returned %s for tags %s: %s",
                response.status_code,
                clean_tags,
                response.text,
            )
    except requests.exceptions.ConnectionError:
        logger.error(
            "Could not connect to Next.js frontend at %s to revalidate tags %s. "
            "Is FRONTEND_URL set correctly?",
            frontend_url,
            clean_tags,
        )
    except Exception as e:
        logger.error("Unexpected error revalidating tags %s: %s", clean_tags, e)


def revalidate_after_commit(tags):
    """
    Clear local homepage payload cache and run Next.js cache invalidation
    in a bounded thread pool worker after the database transaction commits.
    """
    cache.delete('products:homepage:all')
    transaction.on_commit(lambda: _REVALIDATE_EXECUTOR.submit(revalidate_nextjs, tags))


# Product signals
from .models import Product, Category, Subcategory, ProductVariant, ProductImage, InstagramPost, HeroSlider  # noqa: E402


@receiver([post_save, post_delete], sender=Product)
@receiver([post_save, post_delete], sender=ProductVariant)
@receiver([post_save, post_delete], sender=ProductImage)
def product_changed(sender, instance, **kwargs):
    """
    Purge product lists and the specific product detail page cache (hybrid granularity)
    when product data, variants, or images change.
    """
    product_identifier = None
    if isinstance(instance, Product):
        product_identifier = getattr(instance, 'slug', None) or str(instance.pk)
    elif hasattr(instance, 'product_id') and instance.product_id:
        product_obj = getattr(instance, 'product', None)
        product_identifier = getattr(product_obj, 'slug', None) if product_obj else None
        if not product_identifier:
            product_identifier = str(instance.product_id)
    elif hasattr(instance, 'product') and instance.product:
        product_identifier = getattr(instance.product, 'slug', None) or str(instance.product.pk)

    tags = ['products']
    if product_identifier:
        tags.append(f'product-{product_identifier}')

    revalidate_after_commit(tags)


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Subcategory)
def category_changed(sender, instance, **kwargs):
    """Purge categories and products when navigation structure changes."""
    slug = getattr(instance, 'slug', None)
    prefix = 'category' if isinstance(instance, Category) else 'subcategory'
    tags = ['categories', 'products']
    if slug:
        tags.append(f'{prefix}-{slug}')
    revalidate_after_commit(tags)


@receiver([post_save, post_delete], sender=InstagramPost)
def instagram_post_changed(sender, instance, **kwargs):
    """Purge the instagram gallery section."""
    revalidate_after_commit(['instagram'])


@receiver([post_save, post_delete], sender=HeroSlider)
def hero_slider_changed(sender, instance, **kwargs):
    """Purge the hero slider section."""
    revalidate_after_commit(['hero'])
