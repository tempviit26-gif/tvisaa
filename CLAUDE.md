# CLAUDE.md

## Repository Overview
- **Project**: Lumière Jewels Backend (`tvisaa-backend`)
- **Framework**: Django 5.0 with Django REST Framework (DRF)
- **Language**: Python 3.12
- **Database**: PostgreSQL (NeonDB / Supabase / RDS) with SQLite local fallback
- **Authentication**: JWT (`djangorestframework-simplejwt`) with custom lenient token handling

## Common Commands
- Run local development server: `python manage.py runserver`
- Make migrations: `python manage.py makemigrations`
- Apply migrations: `python manage.py migrate`
- Run test suite: `python manage.py test`
- Collect static files: `python manage.py collectstatic --noinput`

## Architecture & Code Conventions
1. **Separation of Concerns**: Keep business logic out of views; place models in `models.py`, serializers in `serializers.py`, views in `views.py`.
2. **Multi-Agent Orchestration**: Follow delegation protocols specified in `AGENTS.md`. Cross-reference architectural decisions with `DESIGN.md`.
3. **Sub-agents**:
   - `code-reviewer` (`.claude/agents/code-reviewer.md`): Code quality, performance, and security checks.
   - `test-writer` (`.claude/agents/test-writer.md`): Automated unit and integration test generation.
4. **Third-Party Services**: Wrap Razorpay, Twilio, Resend, and AWS S3 external calls in robust `try...except` blocks and log with Python's standard `logging` module.
