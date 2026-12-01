
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Attendance, Registration
from .serializers import (
    AttendanceWriteSerializer,
    RegistrationReviewSerializer,
    RegistrationSerializer,
)


class RegistrationViewSet(viewsets.ReadOnlyModelViewSet):
    """
    View registrations and manage review, attendance, and cancellation.
    """

    serializer_class = RegistrationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def is_admin(self):
        return self.request.user.role in ["SUPER_ADMIN", "ADMIN"]

    def get_queryset(self):
        queryset = Registration.objects.select_related(
            "event",
            "student",
            "reviewed_by",
            "attendance",
            "attendance__marked_by",
        )

        if self.is_admin():
            return queryset

        return queryset.filter(student=self.request.user)

    @action(detail=False, methods=["get"])
    def me(self, request):
        """Return registrations belonging to the logged-in user."""

        registrations = self.get_queryset().filter(
            student=request.user
        )

        serializer = self.get_serializer(
            registrations,
            many=True
        )

        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        """Allow administrators to approve or reject a registration."""

        if not self.is_admin():
            return Response(
                {"detail": "Only administrators can review registrations."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = RegistrationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Find the event first so we can lock it before changing
        # registration capacity-related information.
        initial_registration = get_object_or_404(
            Registration,
            pk=pk
        )

        with transaction.atomic():
            from events.models import Event

            Event.objects.select_for_update().get(
                pk=initial_registration.event_id
            )

            registration = get_object_or_404(
                Registration.objects.select_for_update(),
                pk=pk
            )

            if registration.status != Registration.Status.PENDING:
                return Response(
                    {
                        "detail": (
                            "Only pending registrations can be reviewed."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            registration.status = serializer.validated_data["status"]
            registration.review_notes = serializer.validated_data.get(
                "review_notes", ""
            )
            registration.reviewed_by = request.user
            registration.reviewed_at = __import__(
                "django.utils.timezone",
                fromlist=["now"]
            ).now()

            registration.save(
                update_fields=[
                    "status",
                    "review_notes",
                    "reviewed_by",
                    "reviewed_at",
                ]
            )

            if registration.status == Registration.Status.REJECTED:
                self.promote_waitlisted(registration.event)

        registration = self.get_queryset().get(pk=registration.pk)

        return Response(RegistrationSerializer(registration).data)

    @action(detail=True, methods=["post"])
    def attendance(self, request, pk=None):
        """Mark or update attendance for an approved registration."""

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
                {
                    "detail": (
                        "Attendance can only be marked for approved "
                        "registrations."
                    )
                },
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
        """Allow a student to cancel their own registration."""

        if self.is_admin():
            return Response(
                {
                    "detail": (
                        "Administrators cannot cancel registrations "
                        "through this endpoint."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        initial_registration = self.get_object()

        with transaction.atomic():
            from events.models import Event

            Event.objects.select_for_update().get(
                pk=initial_registration.event_id
            )

            registration = get_object_or_404(
                Registration.objects.select_for_update(),
                pk=initial_registration.pk,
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

            freed_seat = registration.status in [
                Registration.Status.PENDING,
                Registration.Status.APPROVED,
            ]

            registration.status = Registration.Status.CANCELLED
            registration.save(update_fields=["status"])

            if freed_seat:
                self.promote_waitlisted(registration.event)

        registration = self.get_queryset().get(pk=registration.pk)

        return Response(RegistrationSerializer(registration).data)

    @staticmethod
    def promote_waitlisted(event):
        """
        Move the oldest waitlisted registration into PENDING
        when a seat becomes available.

        The caller must already hold a lock on the event.
        """

        registration = (
            Registration.objects.select_for_update()
            .filter(
                event=event,
                status=Registration.Status.WAITLISTED,
            )
            .order_by("submitted_at")
            .first()
        )

        if registration:
            registration.status = Registration.Status.PENDING
            registration.save(update_fields=["status"])
