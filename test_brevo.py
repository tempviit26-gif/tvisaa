import os
import django
import traceback

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
django.setup()

from django.core.mail import EmailMultiAlternatives
from django.conf import settings

print(f"Anymail config: {settings.ANYMAIL}")
print(f"Email Backend: {settings.EMAIL_BACKEND}")
print(f"Default From: {settings.DEFAULT_FROM_EMAIL}")

print("Sending test email via Brevo...")
try:
    msg = EmailMultiAlternatives(
        "Brevo Test Email",
        "This is a test from the Django backend via Brevo.",
        settings.DEFAULT_FROM_EMAIL,
        ["wickedop919@gmail.com"]
    )
    msg.send(fail_silently=False)
    print("[SUCCESS] Success! Email sent.")
except Exception as e:
    print(f"[ERROR] Error occurred: {type(e).__name__} - {str(e)}")
    traceback.print_exc()
