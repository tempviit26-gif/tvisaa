"""
Custom throttle classes for the users app.
Each class maps to a named scope in REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'].
"""
from rest_framework.throttling import ScopedRateThrottle


class LoginRateThrottle(ScopedRateThrottle):
    """
    5 login attempts per minute per IP.
    Protects against brute-force credential attacks.
    """
    scope = 'login'


class RegisterRateThrottle(ScopedRateThrottle):
    """
    5 registration attempts per minute per IP.
    Prevents spam account creation and email bombing.
    """
    scope = 'register'


class OTPVerifyRateThrottle(ScopedRateThrottle):
    """
    10 OTP verification attempts per minute per IP.
    Prevents brute-forcing 6-digit OTP codes.
    """
    scope = 'otp_verify'


class OTPResendRateThrottle(ScopedRateThrottle):
    """
    3 OTP resend requests per minute per IP.
    Prevents email/SMS bombing via the resend endpoint.
    """
    scope = 'otp_resend'


class GoogleLoginRateThrottle(ScopedRateThrottle):
    """
    Rate throttle for NextAuth server-to-server Google OAuth token exchange.
    Dedicated 'google_login' scope prevents sharing the 5/min login credential bucket.
    """
    scope = 'google_login'

    def allow_request(self, request, view):
        # Allow checking either class-level scope or view throttle_scope
        self.scope = getattr(view, self.scope_attr, None) or self.scope
        if not self.scope:
            return True

        from rest_framework.settings import api_settings
        # Refresh THROTTLE_RATES from settings dynamically if not found
        rates = getattr(self, 'THROTTLE_RATES', {}) or api_settings.DEFAULT_THROTTLE_RATES
        if self.scope not in rates:
            return True
        self.rate = rates[self.scope]
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super(ScopedRateThrottle, self).allow_request(request, view)

