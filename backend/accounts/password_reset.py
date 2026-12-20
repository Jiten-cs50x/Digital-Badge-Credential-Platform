from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def send_password_reset_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    reset_url = f"{frontend_url}/reset-password?uid={uid}&token={token}"

    send_mail(
        subject="Reset your Digital Credentials account password",
        message=(
            f"Hello {user.first_name or 'there'},\n\n"
            "We received a request to reset your account password.\n"
            f"{reset_url}\n\n"
            "This link expires after the configured password-reset timeout. "
            "If you did not request this change, you can ignore this email."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )
