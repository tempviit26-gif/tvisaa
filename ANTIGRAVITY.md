# Antigravity Agent Guidelines

## Tech Stack & Architecture
- **Framework**: Django 5.0.x with Django REST Framework (DRF)
- **Language & Runtime**: Python 3.12
- **Database**: PostgreSQL (NeonDB / RDS / Supabase) via `dj-database-url` and `psycopg2-binary` (SQLite fallback for quick local testing)
- **Authentication**: JWT authentication via `djangorestframework-simplejwt` with custom `LenientJWTAuthentication`
- **File / Media Storage**: AWS S3 via `django-storages` and `boto3` (with CloudFront CDN support and WebP/JPEG conversion)
- **Email Service**: Resend API via `django-anymail` / direct Resend SDK
- **Messaging**: Twilio WhatsApp API
- **Payments**: Razorpay API & Webhook verification
- **Admin Interface**: Django Admin customized with `django-jazzmin`
- **Deployment**: Docker, Gunicorn, Railway / PaaS

---

## Agent Execution Rules

1. **Check Existing Structures First**:
   - ALWAYS inspect existing apps (`apps/users`, `apps/products`, `apps/cart`, `apps/wishlist`, `apps/orders`, `apps/notifications`), serializers, models, and utility modules before writing new code.
   - Do NOT duplicate business logic, serializers, or utility functions.

2. **Modular & Clean Architecture**:
   - Follow Django best practices: models in `models.py`, business logic in services/models, serializers in `serializers.py`, views in `views.py`, URLs in `urls.py`.
   - Prefer small, single-responsibility functions and classes over giant monolithic views or serializers.
   - Keep serializers strictly validated and keep views lean.

3. **Self-Correction & Terminal Failure Diagnostics**:
   - If a terminal command (`python manage.py ...`, test runner, migration) fails during auto-execution:
     - Stop immediately.
     - Read the traceback and terminal output thoroughly.
     - Inspect the database schema and model definitions before guessing.
     - Self-correct with minimal surgical changes rather than rewriting entire files.

4. **Database & Migrations Hygiene**:
   - Always verify model changes against migrations (`python manage.py makemigrations`).
   - Never edit existing applied migration files manually unless intentionally resolving conflicting migration states.
   - Use UUID primary keys consistently across core models.

5. **API & Security Best Practices**:
   - Respect rate limits and throttling configured in DRF (`REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']`).
   - Never expose raw database errors or stack traces to clients.
   - Validate guest and authenticated user operations (e.g. `x-guest-id` header handling in cart).
   - Ensure permissions (`IsAuthenticated`, `IsAuthenticatedOrReadOnly`, custom permission classes) are explicitly declared on all views.

---

## Error Handling & Logging

- **Database & Third-Party Service Calls**:
   - Wrap external network calls (Razorpay, Twilio, Resend, S3) in robust `try...except` blocks with appropriate logging.
   - Provide consistent, clean JSON error responses in DRF views:
     ```json
     {
       "error": "Descriptive message",
       "code": "ERROR_CODE"
     }
     ```
- **Logging**:
   - Use Python's standard `logging.getLogger(__name__)` instead of `print()` statements.
   - Log warnings and errors with relevant contextual data (order ID, user ID, webhook event).
