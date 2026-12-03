# Product Requirements Document (PRD)

## Project Overview
- **App Name:** Lumière Jewels Backend (`tvisaa-backend`)
- **Target Audience:** Luxury jewelry shoppers, guest customers, and e-commerce store administrators.
- **Core Concept:** High-performance, secure REST API backend supporting an e-commerce jewelry store with real-time inventory, guest/user carts, order processing, Razorpay payment verification, and multi-channel notifications (Email & WhatsApp).

---

## Architecture & Tech Stack
- **Framework**: Django 5.0 with Django REST Framework (DRF)
- **Database**: PostgreSQL (NeonDB / RDS / Supabase) via `dj-database-url` (SQLite for local unit tests)
- **Authentication**: JWT authentication (`djangorestframework-simplejwt`) with custom lenient token validation for mixed guest/authenticated flows
- **Media & Assets**: AWS S3 with CloudFront CDN integration
- **Payments**: Razorpay SDK with signature verification and webhook listeners
- **Communications**: Twilio WhatsApp API & Resend API for order notifications and transactional alerts
- **Admin**: Django Admin enhanced with Materio Bootstrap 5 Admin Template (v3.0.0) with real-time commerce analytics and responsive dashboard

---

## Core Features (In-Scope)

### 1. Authentication & User Management (`apps.users`)
- Email & password authentication with JWT access and refresh token lifecycle.
- OTP verification and resend flow with throttling for account security.
- User profile and shipping address book management.
- Admin role separation (`is_staff`, `is_superuser`).

### 2. Product Catalog & Taxonomy (`apps.products`)
- Hierarchical category and subcategory browsing.
- Product details with variants (metals, purities, sizes, stone options).
- Media handling: multi-image support with automated format optimization (S3 + CloudFront).
- Product reviews, ratings, and active status filtering.
- Dynamic filtering, search, and pagination via `django-filters`.

### 3. Shopping Cart (`apps.cart`)
- Seamless cart experience for authenticated users and anonymous visitors using `x-guest-id`.
- Cart item addition, quantity updates, removal, and automatic price/subtotal calculation.
- Guest cart merger into authenticated cart upon user login.

### 4. Wishlist (`apps.wishlist`)
- Add/remove products from user wishlists.
- Fast retrieval and item status tracking.

### 5. Order Management & Checkout (`apps.orders`)
- Order creation from cart items with address snapshotting.
- Order status state machine (Pending, Confirmed, Shipped, Delivered, Cancelled).
- Coupon code application and discounts calculation.

### 6. Payment Processing
- Razorpay order initialization and checkout payload generation.
- Cryptographic payment signature verification (`razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`).
- Webhook endpoints for asynchronous payment status confirmation.

### 7. Transactional Notifications (`apps.notifications`)
- Order confirmation, status updates, and OTP delivery via Resend (Email).
- Real-time order dispatch and customer alerts via Twilio (WhatsApp).

---

## Out of Scope (Do NOT Build)
- Direct frontend UI rendering (pure headless API; frontend runs separately in Next.js / React).
- Cryptocurrency or unsupported alternative payment gateways.
- Multi-vendor marketplace capabilities (this is a single-vendor luxury brand store).
- Direct raw payment card handling (PCI-DSS sensitive; strictly delegated to Razorpay).

---

## API Endpoints Overview
- `POST /api/auth/` — Login, registration, OTP verification, and JWT refresh.
- `GET /api/products/` — Product list with search and filter queries.
- `GET /api/categories/`, `GET /api/subcategories/` — Taxonomy routes.
- `GET /api/cart/`, `POST /api/cart/items/` — Cart management (authenticated or via `x-guest-id`).
- `GET /api/wishlist/`, `POST /api/wishlist/items/` — Wishlist operations.
- `POST /api/orders/` — Order creation and checkout.
- `POST /api/orders/verify-payment/` — Razorpay payment verification.
- `GET /health/` — Health check endpoint.
