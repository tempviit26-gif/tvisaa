"""
Google OAuth test suite — apps/tests/test_google_auth.py
=========================================================
Tests Google ID token verification, user creation, existing user handling
(active/verified, pending unverified OTP cleanup, inactive/disabled rejection),
unusable passwords, guest cart & wishlist merging, and GoogleLoginRateThrottle.
"""
from unittest.mock import patch, MagicMock
from decimal import Decimal

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.users.models import User, EmailVerificationOTP
from apps.cart.models import Cart, CartItem
from apps.wishlist.models import Wishlist
from .helpers import make_verified_user, make_unverified_user, make_category, make_product, make_variant


NO_THROTTLE = override_settings(
    REST_FRAMEWORK={
        **__import__('config.settings.base', fromlist=['REST_FRAMEWORK']).REST_FRAMEWORK,
        'DEFAULT_THROTTLE_CLASSES': [],
        'DEFAULT_THROTTLE_RATES': {},
    },
    GOOGLE_CLIENT_ID='test-google-client-id.apps.googleusercontent.com',
)


@NO_THROTTLE
class GoogleAuthTests(APITestCase):
    """POST /api/auth/google/"""
    URL = '/api/auth/google/'

    def _mock_id_info(self, email='googleuser@example.com', name='Google User', email_verified=True, iss='accounts.google.com'):
        return {
            'iss': iss,
            'aud': 'test-google-client-id.apps.googleusercontent.com',
            'sub': '1234567890',
            'email': email,
            'email_verified': email_verified,
            'name': name,
        }

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_new_user_success(self, mock_verify):
        """Valid Google token creates an active, email-verified user with unusable password and returns tokens."""
        mock_verify.return_value = self._mock_id_info(email='newgoogle@example.com', name='New User')

        response = self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['success'])
        self.assertIn('tokens', response.data['data'])
        self.assertIn('access', response.data['data']['tokens'])
        self.assertIn('refresh', response.data['data']['tokens'])

        user = User.objects.get(email='newgoogle@example.com')
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        self.assertEqual(user.name, 'New User')
        self.assertFalse(user.has_usable_password())

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_existing_verified_user_success(self, mock_verify):
        """Existing active and verified user can log in with Google."""
        user = make_verified_user(email='existing@example.com', name='Existing User')
        user.set_password('SomePass123!')
        user.save()
        mock_verify.return_value = self._mock_id_info(email='existing@example.com')

        response = self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['data']['user']['email'], 'existing@example.com')

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_existing_unverified_user_converts_and_clears_otps(self, mock_verify):
        """
        An unverified pre-registered user signing in with Google has email verified,
        activated, unusable password set, and any pending OTP records deleted.
        """
        user = make_unverified_user(email='pending@example.com', password='InitialPassword123!')
        otp_record = EmailVerificationOTP.generate_for_user(user)
        self.assertTrue(EmailVerificationOTP.objects.filter(user=user).exists())

        mock_verify.return_value = self._mock_id_info(email='pending@example.com')

        response = self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(EmailVerificationOTP.objects.filter(user=user).exists())

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_disabled_account_returns_403(self, mock_verify):
        """A verified account with is_active=False returns 403 Forbidden."""
        user = make_verified_user(email='banned@example.com')
        user.is_active = False
        user.save()

        mock_verify.return_value = self._mock_id_info(email='banned@example.com')

        response = self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(response.data['success'])
        self.assertIn('Account is disabled', response.data['error'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_unverified_email_claim_rejected(self, mock_verify):
        """Google accounts without email_verified=True are rejected with 400."""
        mock_verify.return_value = self._mock_id_info(email='unverified_claim@example.com', email_verified=False)

        response = self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['success'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_invalid_issuer_rejected(self, mock_verify):
        """Tokens from untrusted issuers are rejected."""
        mock_verify.return_value = self._mock_id_info(email='rogue@example.com', iss='evil.com')

        response = self.client.post(self.URL, {'id_token': 'rogue-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['success'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_invalid_token_library_error_handled(self, mock_verify):
        """ValueError raised by google-auth is caught and returns 400."""
        mock_verify.side_effect = ValueError('Token expired')

        response = self.client.post(self.URL, {'id_token': 'expired-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['success'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_wrong_audience_rejected(self, mock_verify):
        """Token with wrong audience raises ValueError and returns 400."""
        mock_verify.side_effect = ValueError('Token used with wrong audience')

        response = self.client.post(self.URL, {'id_token': 'wrong-aud-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['success'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_verify_oauth2_token_clock_skew_configured(self, mock_verify):
        """verify_oauth2_token is invoked with clock_skew_in_seconds=10."""
        mock_verify.return_value = self._mock_id_info(email='skew@example.com')

        response = self.client.post(self.URL, {'id_token': 'skew-token'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        mock_verify.assert_called_once()
        _, kwargs = mock_verify.call_args
        self.assertEqual(kwargs.get('clock_skew_in_seconds'), 10)

    def test_missing_id_token_rejected(self):
        """Missing id_token in body fails validation."""
        response = self.client.post(self.URL, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_merges_guest_cart_and_wishlist(self, mock_verify):
        """X-Guest-ID header merges guest cart items and wishlist to the user."""
        mock_verify.return_value = self._mock_id_info(email='cartuser@example.com')
        guest_id = 'guest-uuid-1234'

        category = make_category(name='Earrings', slug='earrings')
        product = make_product(category, name='Diamond Studs')
        variant = make_variant(product, price=Decimal('4999.00'), stock=10)

        # Create guest cart and item
        guest_cart = Cart.objects.create(guest_id=guest_id)
        CartItem.objects.create(cart=guest_cart, variant=variant, quantity=2)

        # Create guest wishlist item
        Wishlist.objects.create(guest_id=guest_id, product=product)

        response = self.client.post(
            self.URL,
            {'id_token': 'valid-fake-token'},
            format='json',
            HTTP_X_GUEST_ID=guest_id,
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user = User.objects.get(email='cartuser@example.com')

        # Check cart merged to user
        user_cart = Cart.objects.get(user=user)
        self.assertEqual(user_cart.items.count(), 1)
        self.assertEqual(user_cart.items.first().quantity, 2)
        self.assertFalse(Cart.objects.filter(guest_id=guest_id).exists())

        # Check wishlist merged
        self.assertTrue(Wishlist.objects.filter(user=user, product=product).exists())
        self.assertFalse(Wishlist.objects.filter(guest_id=guest_id).exists())

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_unusable_password_user_fails_normal_login_cleanly(self, mock_verify):
        """A user registered via Google cannot authenticate via POST /api/auth/login/ without error 500."""
        mock_verify.return_value = self._mock_id_info(email='onlygoogle@example.com')
        self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        login_res = self.client.post('/api/auth/login/', {
            'email': 'onlygoogle@example.com',
            'password': 'SomeRandomPassword!',
        }, format='json')

        self.assertEqual(login_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(login_res.data['success'])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_unusable_password_user_otp_endpoints_safe(self, mock_verify):
        """OTP verify and resend endpoints return clean 200/4xx responses for a Google-created user."""
        mock_verify.return_value = self._mock_id_info(email='googleotp@example.com')
        self.client.post(self.URL, {'id_token': 'valid-fake-token'}, format='json')

        # Verify OTP returns clean 'already verified' response
        verify_res = self.client.post('/api/auth/verify-otp/', {
            'email': 'googleotp@example.com',
            'otp': '123456',
        }, format='json')
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_res.data['message'], 'Email is already verified')

        # Resend OTP also returns clean 'already verified' response
        resend_res = self.client.post('/api/auth/resend-otp/', {
            'email': 'googleotp@example.com',
        }, format='json')
        self.assertEqual(resend_res.status_code, status.HTTP_200_OK)
        self.assertEqual(resend_res.data['message'], 'Email is already verified')

    def test_merge_guest_endpoint(self):
        """POST /api/auth/merge-guest/ validates UUID, merges guest data, and is idempotent."""
        import uuid
        user = make_verified_user(email='merger@example.com')
        from rest_framework_simplejwt.tokens import RefreshToken
        token = str(RefreshToken.for_user(user).access_token)
        guest_id = str(uuid.uuid4())

        category = make_category(name='Bracelets', slug='bracelets')
        product = make_product(category, name='Gold Bangle')
        variant = make_variant(product, price=Decimal('8999.00'), stock=5)

        guest_cart = Cart.objects.create(guest_id=guest_id)
        CartItem.objects.create(cart=guest_cart, variant=variant, quantity=1)
        Wishlist.objects.create(guest_id=guest_id, product=product)

        # 1. Invalid UUID returns 400
        bad_res = self.client.post(
            '/api/auth/merge-guest/',
            {'guest_id': 'invalid-not-a-uuid'},
            format='json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Authenticated call with valid UUID
        res = self.client.post(
            '/api/auth/merge-guest/',
            {'guest_id': guest_id},
            format='json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data['success'])

        user_cart = Cart.objects.get(user=user)
        self.assertEqual(user_cart.items.count(), 1)
        self.assertTrue(Wishlist.objects.filter(user=user, product=product).exists())

        # 3. Idempotent: repeated call does not duplicate items or error
        res_repeat = self.client.post(
            '/api/auth/merge-guest/',
            {'guest_id': guest_id},
            format='json',
            HTTP_AUTHORIZATION=f'Bearer {token}',
        )
        self.assertEqual(res_repeat.status_code, status.HTTP_200_OK)
        user_cart.refresh_from_db()
        self.assertEqual(user_cart.items.count(), 1)
        self.assertEqual(Wishlist.objects.filter(user=user, product=product).count(), 1)


class GoogleAuthThrottleTests(APITestCase):
    """Verify GoogleLoginRateThrottle scope."""
    URL = '/api/auth/google/'

    @override_settings(
        CACHES={
            'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            }
        },
        REST_FRAMEWORK={
            **__import__('config.settings.base', fromlist=['REST_FRAMEWORK']).REST_FRAMEWORK,
            'DEFAULT_THROTTLE_RATES': {
                'google_login': '2/minute',
            },
        },
        GOOGLE_CLIENT_ID='test-client-id',
    )
    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_google_login_throttle_enforced(self, mock_verify):
        """Throttle triggers after rate is exceeded."""
        mock_verify.return_value = {
            'iss': 'accounts.google.com',
            'aud': 'test-client-id',
            'sub': '123',
            'email': 'throttled@example.com',
            'email_verified': True,
            'name': 'Throttled User',
        }

        # 1st request
        res1 = self.client.post(self.URL, {'id_token': 't1'}, format='json')
        self.assertEqual(res1.status_code, status.HTTP_200_OK)

        # 2nd request
        res2 = self.client.post(self.URL, {'id_token': 't2'}, format='json')
        self.assertEqual(res2.status_code, status.HTTP_200_OK)

        # 3rd request -> throttled
        res3 = self.client.post(self.URL, {'id_token': 't3'}, format='json')
        self.assertEqual(res3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
