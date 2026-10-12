import time
from django.core.management.base import BaseCommand
from apps.products.models import ProductImage, Category, HeroSlider
from apps.products.image_pipeline import ImagePipelineService


class Command(BaseCommand):
    help = "Backfill responsive image variants (AVIF, WebP, JPEG/PNG) for existing images."

    def add_arguments(self, parser):
        parser.add_argument(
            '--model',
            type=str,
            default='all',
            choices=['all', 'products', 'categories', 'heroes'],
            help='Specify which model to process (all, products, categories, heroes). Default is all.',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Re-process images even if responsive variants already exist.',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Inspect and display what would be processed without modifying storage or database.',
        )

    def handle(self, *args, **options):
        model_choice = options['model']
        force = options['force']
        dry_run = options['dry_run']

        self.stdout.write(self.style.MIGRATE_HEADING("=== RESPONSIVE IMAGE PIPELINE BACKFILL ==="))
        self.stdout.write(
            self.style.WARNING(
                "Notice: Existing images were previously stored and flattened to JPEG by legacy storage; "
                "these JPEG assets will be processed as the original sources."
            )
        )
        if dry_run:
            self.stdout.write(self.style.NOTICE("DRY RUN MODE: No files or records will be created or modified.\n"))

        start_time = time.perf_counter()
        total_processed = 0
        total_variants = 0
        total_errors = 0

        # 1. Product Images
        if model_choice in ['all', 'products']:
            self.stdout.write(self.style.HTTP_INFO("\n--- Processing Product Images ---"))
            qs = ProductImage.objects.all().order_by('product__name', 'display_order')
            for p_img in qs:
                if not p_img.image:
                    continue
                has_variants = p_img.variants.exists()
                if has_variants and not force:
                    self.stdout.write(f"  [SKIP] ProductImage {p_img.id} ({p_img.product.name}) already has variants.")
                    continue

                if dry_run:
                    self.stdout.write(f"  [DRY-RUN] Would process ProductImage {p_img.id} ({p_img.image.name})")
                    total_processed += 1
                    continue

                try:
                    self.stdout.write(f"  Processing ProductImage {p_img.id} ({p_img.image.name})...", ending="")
                    ImagePipelineService.process_and_save_variants(
                        instance=p_img,
                        image_field_name='image',
                        folder_prefix='products',
                    )
                    v_count = p_img.variants.count()
                    total_variants += v_count
                    total_processed += 1
                    self.stdout.write(self.style.SUCCESS(f" OK ({v_count} variants)"))
                except Exception as e:
                    total_errors += 1
                    self.stdout.write(self.style.ERROR(f" ERROR: {e}"))

        # 2. Categories
        if model_choice in ['all', 'categories']:
            self.stdout.write(self.style.HTTP_INFO("\n--- Processing Categories ---"))
            qs = Category.objects.all().order_by('name')
            for cat in qs:
                if not cat.image:
                    continue
                has_variants = cat.variants.exists()
                if has_variants and not force:
                    self.stdout.write(f"  [SKIP] Category {cat.name} already has variants.")
                    continue

                if dry_run:
                    self.stdout.write(f"  [DRY-RUN] Would process Category {cat.name} ({cat.image.name})")
                    total_processed += 1
                    continue

                try:
                    self.stdout.write(f"  Processing Category {cat.name} ({cat.image.name})...", ending="")
                    ImagePipelineService.process_and_save_variants(
                        instance=cat,
                        image_field_name='image',
                        folder_prefix='categories',
                    )
                    v_count = cat.variants.count()
                    total_variants += v_count
                    total_processed += 1
                    self.stdout.write(self.style.SUCCESS(f" OK ({v_count} variants)"))
                except Exception as e:
                    total_errors += 1
                    self.stdout.write(self.style.ERROR(f" ERROR: {e}"))

        # 3. Hero Sliders
        if model_choice in ['all', 'heroes']:
            self.stdout.write(self.style.HTTP_INFO("\n--- Processing Hero Sliders ---"))
            qs = HeroSlider.objects.all().order_by('display_order')
            for hero in qs:
                # Desktop image
                if hero.image:
                    has_desktop = hero.variants.filter(variant_type='desktop').exists()
                    if has_desktop and not force:
                        self.stdout.write(f"  [SKIP] HeroSlider {hero.id} (Desktop) already has variants.")
                    elif dry_run:
                        self.stdout.write(f"  [DRY-RUN] Would process HeroSlider {hero.id} (Desktop: {hero.image.name})")
                        total_processed += 1
                    else:
                        try:
                            self.stdout.write(f"  Processing HeroSlider {hero.id} (Desktop: {hero.image.name})...", ending="")
                            ImagePipelineService.process_and_save_variants(
                                instance=hero,
                                image_field_name='image',
                                folder_prefix='hero_sliders',
                                variant_type='desktop',
                            )
                            v_count = hero.variants.filter(variant_type='desktop').count()
                            total_variants += v_count
                            total_processed += 1
                            self.stdout.write(self.style.SUCCESS(f" OK ({v_count} variants)"))
                        except Exception as e:
                            total_errors += 1
                            self.stdout.write(self.style.ERROR(f" ERROR: {e}"))

                # Mobile image
                if hero.mobile_image:
                    has_mobile = hero.variants.filter(variant_type='mobile').exists()
                    if has_mobile and not force:
                        self.stdout.write(f"  [SKIP] HeroSlider {hero.id} (Mobile) already has variants.")
                    elif dry_run:
                        self.stdout.write(f"  [DRY-RUN] Would process HeroSlider {hero.id} (Mobile: {hero.mobile_image.name})")
                        total_processed += 1
                    else:
                        try:
                            self.stdout.write(f"  Processing HeroSlider {hero.id} (Mobile: {hero.mobile_image.name})...", ending="")
                            ImagePipelineService.process_and_save_variants(
                                instance=hero,
                                image_field_name='mobile_image',
                                folder_prefix='hero_sliders/mobile',
                                variant_type='mobile',
                            )
                            v_count = hero.variants.filter(variant_type='mobile').count()
                            total_variants += v_count
                            total_processed += 1
                            self.stdout.write(self.style.SUCCESS(f" OK ({v_count} variants)"))
                        except Exception as e:
                            total_errors += 1
                            self.stdout.write(self.style.ERROR(f" ERROR: {e}"))

        duration = time.perf_counter() - start_time
        self.stdout.write(self.style.MIGRATE_HEADING("\n=== BACKFILL SUMMARY ==="))
        self.stdout.write(f"Total images processed: {total_processed}")
        self.stdout.write(f"Total variants generated: {total_variants}")
        self.stdout.write(f"Total errors: {total_errors}")
        self.stdout.write(f"Completed in: {duration:.2f}s\n")
