import logging
import secrets

from django.conf import settings
from django.core.management import call_command
from django.http import JsonResponse
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema


logger = logging.getLogger(__name__)


class ProcessOutboundEmailsView(APIView):
    """Token-protected endpoint for an external scheduler to run the email queue."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(exclude=True)
    def post(self, request):
        expected_token = getattr(settings, "OUTBOUND_EMAIL_JOB_TOKEN", "")
        supplied_token = request.headers.get("X-Job-Token", "")
        if not expected_token:
            return Response(
                {"detail": "Email job endpoint is not configured."},
                status=503,
            )
        if not supplied_token or not secrets.compare_digest(
            supplied_token, expected_token
        ):
            return Response({"detail": "Invalid job token."}, status=403)

        try:
            call_command("process_outbound_emails", batch_size=50)
        except Exception:
            # Keep details in server logs, never in the public response.
            logger.exception("Scheduled outbound email processing failed.")
            return Response(
                {"detail": "Email processing failed. Check application logs."},
                status=500,
            )
        return JsonResponse({"status": "processed"})
