"""
Development settings — extends base.py.
"""
from .base import *  # noqa: F401,F403
from dotenv import load_dotenv
import os

load_dotenv()
DEBUG = True

ALLOWED_HOSTS = ['*']

CORS_ALLOW_ALL_ORIGINS = True

# Inherit the Resend Email Backend from base.py
# EMAIL_BACKEND no longer needs an override here

# Disable throttling in development
REST_FRAMEWORK['DEFAULT_THROTTLE_CLASSES'] = []
REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] = {}

# SQLite fallback for quick local dev without PostgreSQL
import dj_database_url  # noqa: E402
from decouple import config  # noqa: E402

DATABASE_URL = config('RDS_DATABASE_URL', default=config('DATABASE_URL', default=''))
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(DATABASE_URL, conn_max_age=600)
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Use FileSystemStorage if AWS S3 is not configured in local development
if not (config('AWS_ACCESS_KEY_ID', default='') and config('AWS_STORAGE_BUCKET_NAME', default='')):
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }

import sys
if 'test' in sys.argv:
    # Disable cache during test runs to prevent cross-test cache leaks (e.g. category views)
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
        }
    }
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
        },
    }
    Q_CLUSTER['sync'] = True
    # Execute revalidation tasks synchronously in tests to eliminate race conditions
    import concurrent.futures
    class _SyncExecutor:
        def __init__(self, *args, **kwargs):
            pass
        def submit(self, fn, *args, **kwargs):
            fn(*args, **kwargs)
            class _Future:
                def result(self):
                    return None
                def done(self):
                    return True
            return _Future()
    concurrent.futures.ThreadPoolExecutor = _SyncExecutor
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        }
    }
