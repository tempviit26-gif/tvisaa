import os
import subprocess
import sys
from pathlib import Path
from django.test import SimpleTestCase


BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


class ProductionSettingsTests(SimpleTestCase):
    """Verify production settings validation, CSRF origins, and storage fallback."""

    def _run_settings_check(self, env_overrides):
        env = os.environ.copy()
        for key in (
            'SECRET_KEY',
            'DATABASE_URL',
            'RDS_DATABASE_URL',
            'ALLOWED_HOSTS',
            'CSRF_TRUSTED_ORIGINS',
            'AWS_STORAGE_BUCKET_NAME',
            'AWS_ACCESS_KEY_ID',
            'AWS_SECRET_ACCESS_KEY',
        ):
            env.pop(key, None)
        env['DJANGO_SETTINGS_MODULE'] = 'config.settings.production'
        env.update(env_overrides)
        return subprocess.run(
            [
                sys.executable,
                '-c',
                (
                    'import django; django.setup(); '
                    'from django.conf import settings; '
                    'print(settings.STORAGES["default"]["BACKEND"]); '
                    'print(settings.STORAGES["staticfiles"]["BACKEND"]); '
                    'print(",".join(settings.CSRF_TRUSTED_ORIGINS))'
                ),
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
        )

    def test_requires_strong_secret_key(self):
        res = self._run_settings_check({
            'SECRET_KEY': 'django-insecure-weak-key',
            'DATABASE_URL': 'postgresql://u:p@localhost:5432/db',
        })
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('ImproperlyConfigured', res.stderr)

    def test_requires_database_url(self):
        res = self._run_settings_check({
            'SECRET_KEY': 'prod-strong-secret-key-at-least-32-chars',
        })
        self.assertNotEqual(res.returncode, 0)
        self.assertIn('ImproperlyConfigured', res.stderr)

    def test_falls_back_to_filesystem_storage_without_s3(self):
        res = self._run_settings_check({
            'SECRET_KEY': 'prod-strong-secret-key-at-least-32-bytes',
            'DATABASE_URL': 'postgresql://u:p@localhost:5432/db',
            'CSRF_TRUSTED_ORIGINS': 'https://api.tvisaa.com, https://tvisaa.com ',
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.strip().splitlines()
        self.assertEqual(lines[0], 'django.core.files.storage.FileSystemStorage')
        self.assertEqual(lines[1], 'whitenoise.storage.CompressedStaticFilesStorage')
        self.assertEqual(lines[2], 'https://api.tvisaa.com,https://tvisaa.com')

    def test_uses_s3_storage_when_bucket_configured(self):
        res = self._run_settings_check({
            'SECRET_KEY': 'prod-strong-secret-key-at-least-32-bytes',
            'DATABASE_URL': 'postgresql://u:p@localhost:5432/db',
            'AWS_STORAGE_BUCKET_NAME': 'my-tvisaa-bucket',
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.strip().splitlines()
        self.assertEqual(lines[0], 'storages.backends.s3.S3Storage')
