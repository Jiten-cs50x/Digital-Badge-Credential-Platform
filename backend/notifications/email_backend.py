import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


class ResendEmailBackend(BaseEmailBackend):
    """Send Django email messages through Resend's HTTPS API."""

    api_url = "https://api.resend.com/emails"

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        api_key = os.getenv("RESEND_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("RESEND_API_KEY is not configured.")

        sent = 0
        for message in email_messages:
            payload = {
                "from": message.from_email or settings.DEFAULT_FROM_EMAIL,
                "to": message.to,
                "subject": message.subject,
                "text": message.body,
            }
            if message.cc:
                payload["cc"] = message.cc
            if message.bcc:
                payload["bcc"] = message.bcc
            if message.reply_to:
                payload["reply_to"] = message.reply_to
            alternatives = getattr(message, "alternatives", ())
            if alternatives:
                html_parts = [
                    content for content, mimetype in alternatives
                    if mimetype == "text/html"
                ]
                if html_parts:
                    payload["html"] = html_parts[-1]

            request = Request(
                self.api_url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urlopen(request, timeout=20) as response:
                    status = getattr(response, "status", 200)
                    response.read()
                    if status < 200 or status >= 300:
                        raise RuntimeError(
                            f"Resend API returned unexpected HTTP status {status}."
                        )
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                raise RuntimeError(
                    f"Resend API returned HTTP {exc.code}: {detail}"
                ) from exc
            except URLError as exc:
                raise RuntimeError(f"Resend API connection failed: {exc.reason}") from exc

            sent += 1

        return sent
