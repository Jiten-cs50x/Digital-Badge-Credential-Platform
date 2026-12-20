from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from registrations.models import TeamMembership

from .models import Payment, PaymentAuditLog, PaymentSubmission
from .serializers import MyPaymentSerializer, PaymentSubmissionCreateSerializer
from .services import PaymentSubmissionError, submit_payment_evidence


class MyPaymentsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.role != User.Role.STUDENT:
            raise PermissionDenied("Only students can view student payment obligations.")
        payments = Payment.objects.filter(
            registration__student=request.user
        ) | Payment.objects.filter(team__memberships__student=request.user,
                                   team__memberships__status=TeamMembership.Status.ACCEPTED)
        payments = payments.select_related(
            "registration__event", "team__event"
        ).prefetch_related("submissions").distinct().order_by("-created_at")
        return Response(MyPaymentSerializer(payments, many=True).data)


class PaymentSubmissionCreateView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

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
            raise ValidationError({"detail": "This UTR is already recorded or a submission is already awaiting review."})
        return Response({
            "id": str(submission.pk),
            "payment": str(payment.pk),
            "status": submission.status,
            "submitted_at": submission.submitted_at,
        }, status=status.HTTP_201_CREATED)
