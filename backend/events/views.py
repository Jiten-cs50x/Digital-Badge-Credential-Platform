from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from registrations.models import Registration, TeamMembership
from payments.services import create_individual_payment_obligation
from notifications.messages import queue_registration_status
from registrations.serializers import (
    AdminWaitlistCreateSerializer,
    RegistrationCreateSerializer,
    RegistrationSerializer,
)

from .models import Event
from .permissions import IsPlatformAdminOrReadOnly
from .serializers import EventSerializer


class EventViewSet(viewsets.ModelViewSet):
    serializer_class = EventSerializer
    permission_classes = [IsPlatformAdminOrReadOnly]
    lookup_field = "slug"
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        queryset = Event.objects.select_related("created_by")
        user = self.request.user

        if not (
            user.is_authenticated
            and user.is_active
            and user.role in ["SUPER_ADMIN", "ADMIN"]
        ):
            queryset = queryset.filter(status=Event.Status.PUBLISHED)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Event.Status.values:
                raise ValidationError({"status": "Invalid event status."})
            queryset = queryset.filter(status=status_filter)

        starts_after = self.request.query_params.get("starts_after")
        starts_before = self.request.query_params.get("starts_before")
        for parameter, value, lookup in (
            ("starts_after", starts_after, "starts_at__gte"),
            ("starts_before", starts_before, "starts_at__lte"),
        ):
            if value:
                parsed = parse_datetime(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid ISO 8601 date-time."})
                queryset = queryset.filter(**{lookup: parsed})

        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search) | Q(venue__icontains=search)
            )

        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticated],
        url_path="register",
    )
    def register(self, request, slug=None):
        """Register the logged-in student, without automatic waitlisting."""
        if request.user.role != "STUDENT":
            return Response(
                {"detail": "Only students can register for events."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = RegistrationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = self.get_object()

        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=event.pk)
            now = timezone.now()

            if event.status != Event.Status.PUBLISHED:
                return Response(
                    {"detail": "This event is not open for registration."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if now < event.registration_opens_at:
                return Response(
                    {"detail": "Registration has not opened yet."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if now > event.registration_closes_at:
                return Response(
                    {"detail": "Registration has closed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if Registration.objects.filter(event=event, student=request.user).exists():
                return Response(
                    {"detail": "You have already registered for this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if TeamMembership.objects.filter(
                team__event=event,
                student=request.user,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response(
                    {"detail": "You already belong to or have an invitation for a team in this event."},
                    status=status.HTTP_409_CONFLICT,
                )

            confirmed_count = Registration.objects.filter(
                event=event,
                status=Registration.Status.APPROVED,
            ).count()

            if event.capacity is not None and confirmed_count >= event.capacity:
                return Response(
                    {
                        "detail": (
                            "This event has reached its capacity. "
                            "Please contact an administrator about waitlisting."
                        )
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            try:
                registration = Registration.objects.create(
                    event=event,
                    student=request.user,
                    status=Registration.Status.PENDING,
                    answers=serializer.validated_data["answers"],
                )
                create_individual_payment_obligation(registration, actor=request.user)
                queue_registration_status(registration)
            except IntegrityError:
                return Response(
                    {"detail": "You have already registered for this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        return Response(
            RegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticated],
        url_path="waitlist",
    )
    def waitlist(self, request, slug=None):
        """Allow administrators to add a student to an event's waitlist."""
        if request.user.role not in ["SUPER_ADMIN", "ADMIN"]:
            return Response(
                {"detail": "Only administrators can manage the waitlist."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = AdminWaitlistCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = self.get_object()

        with transaction.atomic():
            Event.objects.select_for_update().get(pk=event.pk)
            student = serializer.validated_data["student"]
            if Registration.objects.filter(event=event, student=student).exists():
                return Response(
                    {"detail": "This student already has a registration for this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if TeamMembership.objects.filter(
                team__event=event,
                student=student,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response(
                    {"detail": "This student already belongs to or has an invitation for a team in this event."},
                    status=status.HTTP_409_CONFLICT,
                )

            registration = Registration.objects.create(
                event=event,
                student=student,
                status=Registration.Status.WAITLISTED,
                answers=serializer.validated_data["answers"],
                reviewed_by=request.user,
                reviewed_at=timezone.now(),
                review_notes=serializer.validated_data.get("review_notes", ""),
            )

        queue_registration_status(registration)
        return Response(
            RegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED,
        )
