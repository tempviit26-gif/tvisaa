# Continue with Google Authentication Implementation Plan

> **Goal:** Add "Continue with Google" OAuth login to Lumière Jewels using NextAuth v4 on the Next.js frontend and token verification via `google-auth` on the Django REST Framework backend with SimpleJWT session parity and guest cart persistence.

**Tech Stack:**
- Backend: Django 5.0, DRF, SimpleJWT, `google-auth`
- Frontend: Next.js 14 (App Router), NextAuth v4 (`GoogleProvider`), Tailwind CSS
- Database: PostgreSQL (NeonDB)

---

## Proposed Architecture

1. **Backend Endpoint (`POST /api/auth/google/`)**:
   - Accepts `{ "id_token": "<google_jwt>" }`.
   - Verifies cryptographically using `google.oauth2.id_token.verify_oauth2_token`.
   - Checks audience matches `GOOGLE_CLIENT_ID`, valid Google issuer, not expired, and `email_verified == True`.
   - User account lifecycle:
     - If new: creates active, verified user with unusable password.
     - If existing & verified & active: logs in.
     - If existing & unverified: activates, verifies, sets password unusable, purges pending OTPs.
     - If existing & inactive (disabled): returns 403 Forbidden.
   - Returns identical payload as `LoginView`: `{ "user": {...}, "tokens": { "access": "...", "refresh": "..." } }`.
   - Merges guest cart & wishlist if `X-Guest-ID` header is present.
   - Throttled via dedicated `GoogleLoginRateThrottle` (scope `google_login`, default 30/min).

2. **Frontend OAuth Bridge (`lib/auth.js` & `lib/api.js`)**:
   - `GoogleProvider` added to NextAuth `authOptions`.
   - In NextAuth `signIn` callback: exchanges `account.id_token` against Django `/api/auth/google/`. Attaches Django JWTs to the user object.
   - In `jwt` and `session` callbacks: seamlessly maps Django access/refresh tokens to session.
   - Guest cart continuity: before calling `signIn('google')`, client stores `guest_id` in a cookie `tvisaa_guest_id`. On return, client syncs and clears it.

---

## File Changes Map

- **Backend:**
  - `requirements.txt`: Add `google-auth>=2.28.0`
  - `config/settings/base.py`: Add `GOOGLE_CLIENT_ID`, `google_login` throttle rate
  - `apps/users/throttles.py`: Add `GoogleLoginRateThrottle`
  - `apps/users/serializers.py`: Add `GoogleLoginSerializer`
  - `apps/users/views.py`: Add `GoogleLoginView` and extract clean `merge_guest_cart_and_wishlist`
  - `apps/users/urls.py`: Add `path('google/', ...)`
  - `apps/tests/test_google_auth.py`: Comprehensive test suite
  - `.env.example`: Add `GOOGLE_CLIENT_ID`
- **Frontend:**
  - `lib/api.js`: Add `authAPI.googleLogin`
  - `lib/auth.js`: Add `GoogleProvider`, `signIn`, and updated `jwt` handlers
  - `app/auth/login/page.js`: Add "Continue with Google" button & loading/error handling
  - `app/auth/register/page.js`: Add "Continue with Google" button
