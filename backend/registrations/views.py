from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from events.models import Event
from .models import Attendance, Registration
from .serializers import (
    AttendanceWriteSerializer,
    RegistrationAdmitSerializer,
    RegistrationReviewSerializer,
    RegistrationSerializer,
)


class RegistrationViewSet(viewsets.ReadOnlyModelViewSet):
    """View registrations and manage review, attendance, and cancellation."""

    serializer_class = RegistrationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def is_admin(self):
        return self.request.user.role in ["SUPER_ADMIN", "ADMIN"]

    def get_queryset(self):
        queryset = Registration.objects.select_related(
            "event", "student", "reviewed_by", "attendance", "attendance__marked_by"
        )
        if not self.is_admin():
            queryset = queryset.filter(student=self.request.user)

        status_filter = self.request.query_params.get("status")
        if status_filter in Registration.Status.values:
            queryset = queryset.filter(status=status_filter)

        return queryset

    @action(detail=False, methods=["get"])
    def me(self, request):
        registrations = self.get_queryset().filter(student=request.user)
        return Response(self.get_serializer(registrations, many=True).data)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        """Approve or reject a pending registration; approvals consume capacity."""
        if not self.is_admin():
            return Response(
                {"detail": "Only administrators can review registrations."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = RegistrationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        initial = get_object_or_404(Registration, pk=pk)

        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(
                Registration.objects.select_for_update(), pk=pk
            )
            if registration.status != Registration.Status.PENDING:
                return Response(
                    {"detail": "Only pending registrations can be reviewed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            new_status = serializer.validated_data["status"]
            if new_status == Registration.Status.APPROVED:
                confirmed_count = Registration.objects.filter(
                    event=event,
                    status=Registration.Status.APPROVED,
                ).count()
                if event.capacity is not None and confirmed_count >= event.capacity:
                    return Response(
                        {
                            "detail": (
                                "Cannot approve this registration: event capacity "
                                "has already been reached."
                            )
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

            registration.status = new_status
            registration.review_notes = serializer.validated_data.get("review_notes", "")
            registration.reviewed_by = request.user
            registration.reviewed_at = timezone.now()
            registration.save(
                update_fields=["status", "review_notes", "reviewed_by", "reviewed_at"]
            )

        registration = self.get_queryset().get(pk=registration.pk)
        return Response(RegistrationSerializer(registration).data)

    @action(detail=True, methods=["post"])
    def admit(self, request, pk=None):
        """Admit a waitlisted student directly as confirmed, subject to capacity."""
        if not self.is_admin():
            return Response(
                {"detail": "Only administrators can admit waitlisted students."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = RegistrationAdmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        initial = get_object_or_404(Registration, pk=pk)

        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(
                Registration.objects.select_for_update(), pk=pk
            )
            if registration.status != Registration.Status.WAITLISTED:
                return Response(
                    {"detail": "Only waitlisted registrations can be admitted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            confirmed_count = Registration.objects.filter(
                event=event,
                status=Registration.Status.APPROVED,
            ).count()
            if event.capacity is not None and confirmed_count >= event.capacity:
                return Response(
                    {"detail": "Cannot admit this student: event capacity has been reached."},
                    status=status.HTTP_409_CONFLICT,
                )

            registration.status = Registration.Status.APPROVED
            registration.reviewed_by = request.user
            registration.reviewed_at = timezone.now()
            registration.review_notes = serializer.validated_data["review_notes"]
            registration.save(
                update_fields=["status", "reviewed_by", "reviewed_at", "review_notes"]
            )

        registration = self.get_queryset().get(pk=registration.pk)
        return Response(RegistrationSerializer(registration).data)

    @action(detail=True, methods=["post"])
    def attendance(self, request, pk=None):
        if not self.is_admin():
            return Response(
                {"detail": "Only administrators can mark attendance."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = AttendanceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        registration = self.get_object()
        if registration.status != Registration.Status.APPROVED:
            return Response(
                {"detail": "Attendance can only be marked for approved registrations."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attendance, created = Attendance.objects.update_or_create(
            registration=registration,
            defaults={
                "status": serializer.validated_data["status"],
                "notes": serializer.validated_data.get("notes", ""),
                "marked_by": request.user,
            },
        )
        registration = self.get_queryset().get(pk=registration.pk)
        return Response(
            RegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Allow a student to cancel their own registration; never auto-promote."""
        if self.is_admin():
            return Response(
                {"detail": "Administrators cannot cancel registrations through this endpoint."},
                status=status.HTTP_403_FORBIDDEN,
            )

        initial = self.get_object()
        with transaction.atomic():
            Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(
                Registration.objects.select_for_update(),
                pk=initial.pk,
                student=request.user,
            )
            if registration.status not in [
                Registration.Status.PENDING,
                Registration.Status.APPROVED,
                Registration.Status.WAITLISTED,
            ]:
                return Response(
                    {"detail": "This registration cannot be cancelled."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            registration.status = Registration.Status.CANCELLED
            registration.save(update_fields=["status"])

        registration = self.get_queryset().get(pk=registration.pk)
        return Response(RegistrationSerializer(registration).data)
