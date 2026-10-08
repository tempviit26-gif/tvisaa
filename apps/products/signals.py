import logging
import threading
import requests
from django.db import transaction
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django.conf import settings

logger = logging.getLogger(__name__)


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
        response = requests.post(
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
    Run Next.js cache invalidation in a non-blocking background daemon thread
    after the database transaction successfully commits.
    """
    def _dispatch_in_background(tags_to_purge):
        worker = threading.Thread(
            target=revalidate_nextjs,
            args=(tags_to_purge,),
            daemon=True,
            name="NextJS-Revalidate-Worker",
        )
        worker.start()

    transaction.on_commit(lambda: _dispatch_in_background(tags))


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
    slug = None
    if isinstance(instance, Product):
        slug = instance.slug
    elif hasattr(instance, 'product') and instance.product:
        slug = instance.product.slug

    tags = ['products']
    if slug:
        tags.append(f'product-{slug}')

    revalidate_after_commit(tags)


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Subcategory)
def category_changed(sender, instance, **kwargs):
    """Purge categories and products when navigation structure changes."""
    revalidate_after_commit(['categories', 'products'])


@receiver([post_save, post_delete], sender=InstagramPost)
def instagram_post_changed(sender, instance, **kwargs):
    """Purge the instagram gallery section."""
    revalidate_after_commit(['instagram'])


@receiver([post_save, post_delete], sender=HeroSlider)
def hero_slider_changed(sender, instance, **kwargs):
    """Purge the hero slider section."""
    revalidate_after_commit(['hero'])
