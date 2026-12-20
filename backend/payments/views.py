import mimetypes
from pathlib import Path

from django.db import IntegrityError
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiResponse, OpenApiTypes

from accounts.models import User
from registrations.models import TeamMembership

from .models import Payment, PaymentSubmission
from .serializers import (
    AccountsPaymentQueueSerializer,
    MyPaymentSerializer,
    PaymentReviewSerializer,
    PaymentSubmissionCreateSerializer,
)
from .services import (
    PaymentReviewError,
    PaymentSubmissionError,
    review_payment_submission,
    submit_payment_evidence,
)


def require_accounts_user(user):
    if user.role != User.Role.ACCOUNTS:
        raise PermissionDenied("Only Accounts staff can access payment verification.")


class MyPaymentsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MyPaymentSerializer(many=True))
    def get(self, request):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can view student payment obligations.")
        payments = Payment.objects.filter(
            registration__student=request.user
        ) | Payment.objects.filter(
            team__memberships__student=request.user,
            team__memberships__status=TeamMembership.Status.ACCEPTED,
        )
        payments = payments.select_related(
            "registration__event", "team__event"
        ).prefetch_related("submissions").distinct().order_by("-created_at")
        return Response(MyPaymentSerializer(payments, many=True).data)


class PaymentSubmissionCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(request=PaymentSubmissionCreateSerializer, responses={201: OpenApiResponse(description="Payment evidence submission created.")})
    def post(self, request, payment_id):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can submit payment evidence.")
        payment = get_object_or_404(
            Payment.objects.select_related("registration__student", "team__leader"),
            pk=payment_id,
        )
        allowed = (
            payment.registration_id and payment.registration.student_id == request.user.pk
        ) or (
            payment.team_id and payment.team.leader_id == request.user.pk
        )
        if not allowed:
            raise PermissionDenied("You are not allowed to submit evidence for this payment.")
        serializer = PaymentSubmissionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            submission = submit_payment_evidence(
                payment,
                actor=request.user,
                **serializer.validated_data,
            )
        except PaymentSubmissionError as exc:
            raise ValidationError({"detail": str(exc)})
        except IntegrityError:
            raise ValidationError({
                "detail": "This UTR is already recorded or a submission is already awaiting review."
            })
        return Response({
            "id": str(submission.pk),
            "payment": str(payment.pk),
            "status": submission.status,
            "submitted_at": submission.submitted_at,
        }, status=status.HTTP_201_CREATED)


class AccountsPaymentQueueView(APIView):
    """Pending payment submissions visible only to Accounts staff."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AccountsPaymentQueueSerializer(many=True))
    def get(self, request):
        require_accounts_user(request.user)
        submissions = PaymentSubmission.objects.filter(
            status=PaymentSubmission.Status.PENDING
        ).select_related(
            "submitted_by",
            "payment__registration__event",
            "payment__registration__student",
            "payment__team__event",
            "payment__team__leader",
        ).order_by("submitted_at")
        return Response(AccountsPaymentQueueSerializer(submissions, many=True).data)


class PaymentSubmissionReviewView(APIView):
    """Accounts-only endpoint to verify or reject submitted payment evidence."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=PaymentReviewSerializer, responses=OpenApiResponse(description="Reviewed payment submission details."))
    def post(self, request, submission_id):
        require_accounts_user(request.user)
        serializer = PaymentReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = get_object_or_404(PaymentSubmission, pk=submission_id)
        try:
            reviewed = review_payment_submission(
                submission,
                actor=request.user,
                decision=serializer.validated_data["status"],
                review_notes=serializer.validated_data["review_notes"],
            )
        except PaymentReviewError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response({
            "id": str(reviewed.pk),
            "payment": str(reviewed.payment_id),
            "status": reviewed.status,
            "reviewed_by": request.user.email,
            "reviewed_at": reviewed.reviewed_at,
            "review_notes": reviewed.review_notes,
        })


class PaymentReceiptView(APIView):
    """Serve private receipt evidence as an authenticated download for Accounts staff."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    def get(self, request, submission_id):
        require_accounts_user(request.user)
        submission = get_object_or_404(
            PaymentSubmission.objects.select_related("payment"),
            pk=submission_id,
        )
        if not submission.receipt:
            return Response({"detail": "No receipt is attached to this submission."}, status=404)
        try:
            file_handle = submission.receipt.open("rb")
        except (FileNotFoundError, OSError):
            return Response({"detail": "Receipt file is unavailable."}, status=404)

        filename = Path(submission.receipt.name).name
        content_type, _ = mimetypes.guess_type(filename)
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=filename,
            content_type=content_type or "application/octet-stream",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
