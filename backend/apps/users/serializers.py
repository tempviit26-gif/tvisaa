import logging
from rest_framework import serializers
from django.contrib.auth import authenticate
from .models import User, Address

logger = logging.getLogger(__name__)


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)
    password_confirm = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ('id', 'name', 'email', 'phone', 'password', 'password_confirm')
        read_only_fields = ('id',)

    def validate(self, attrs):
        if attrs['password'] != attrs.pop('password_confirm'):
            raise serializers.ValidationError({'password_confirm': 'Passwords do not match.'})
        return attrs

    def create(self, validated_data):
        # User is created as inactive until email is verified
        return User.objects.create_user(**validated_data)


class UserLoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField()

    def validate(self, attrs):
        # First check if the user exists and is email verified
        try:
            user_obj = User.objects.get(email=attrs['email'])
        except User.DoesNotExist:
            raise serializers.ValidationError('Invalid email or password.')

        if not user_obj.is_email_verified:
            raise serializers.ValidationError(
                {'email_not_verified': 'Please verify your email address before logging in.'}
            )

        user = authenticate(email=attrs['email'], password=attrs['password'])
        if not user:
            raise serializers.ValidationError('Invalid email or password.')
        if not user.is_active:
            raise serializers.ValidationError('Account is disabled.')
        attrs['user'] = user
        return attrs


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'name', 'email', 'phone', 'role', 'is_email_verified', 'is_staff', 'is_superuser', 'created_at')
        read_only_fields = ('id', 'email', 'role', 'is_email_verified', 'is_staff', 'is_superuser', 'created_at')


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = ('id', 'full_name', 'street', 'city', 'state', 'pincode', 'is_default')
        read_only_fields = ('id',)

    def create(self, validated_data):
        validated_data['user'] = self.context['request'].user
        return super().create(validated_data)


class VerifyOTPSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6, min_length=6)


class ResendOTPSerializer(serializers.Serializer):
    email = serializers.EmailField()


class GoogleLoginSerializer(serializers.Serializer):
    """Validates Google OAuth id_token and extracts verified claims."""
    id_token = serializers.CharField(write_only=True)

    def validate(self, attrs):
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests
        from django.conf import settings

        client_id = getattr(settings, 'GOOGLE_CLIENT_ID', '')
        if not client_id:
            raise serializers.ValidationError({'id_token': 'Google OAuth is not configured on the server.'})

        token_str = attrs.get('id_token')
        try:
            id_info = id_token.verify_oauth2_token(
                token_str,
                google_requests.Request(),
                audience=client_id,
                clock_skew_in_seconds=10,
            )
        except ValueError as e:
            logger.warning("Google ID token verification failed (ValueError): %s", e)
            raise serializers.ValidationError({'id_token': 'Invalid or expired Google ID token.'})
        except Exception as e:
            logger.error("Google ID token verification failed (Exception): %s", e)
            raise serializers.ValidationError({'id_token': 'Failed to verify Google token.'})

        if id_info.get('iss') not in ['accounts.google.com', 'https://accounts.google.com']:
            raise serializers.ValidationError({'id_token': 'Invalid Google token issuer.'})

        if not id_info.get('email_verified'):
            raise serializers.ValidationError({'id_token': 'Google account email is not verified.'})

        email = id_info.get('email', '').strip().lower()
        if not email:
            raise serializers.ValidationError({'id_token': 'Google token does not contain an email address.'})

        name = id_info.get('name', '').strip()
        if not name:
            name = email.split('@')[0]

        attrs['email'] = email
        attrs['name'] = name
        attrs['google_claims'] = id_info
        return attrs

