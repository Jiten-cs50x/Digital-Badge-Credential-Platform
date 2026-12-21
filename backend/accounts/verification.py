from django.conf import settings
from django.core import signing

from notifications.services import enqueue_email


VERIFICATION_SALT = "accounts.email-verification"
VERIFICATION_MAX_AGE = 60 * 60 * 24


def send_verification_email(user):
    token = signing.dumps({"user_id": user.pk}, salt=VERIFICATION_SALT)
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    verification_url = f"{frontend_url}/verify-email?token={token}"

    return enqueue_email(
        recipient=user.email,
        subject="Verify your Digital Credentials account",
        message=(
            f"Hello {user.first_name or 'there'},\n\n"
            "Please verify your email address to activate your student account.\n"
            f"{verification_url}\n\n"
            "This link expires in 24 hours. If you did not create this account, "
            "you can ignore this email."
        ),
        dedupe_key=f"account-verification:{user.pk}:{token}",
    )


def load_verification_token(token):
    return signing.loads(
        token,
        salt=VERIFICATION_SALT,
        max_age=VERIFICATION_MAX_AGE,
    )
