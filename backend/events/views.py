
from rest_framework import viewsets
from rest_framework.permissions import AllowAny

from .models import Event
from .permissions import IsPlatformAdminOrReadOnly
from .serializers import EventSerializer

from django.db import IntegrityError, transaction
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from registrations.models import Registration
from registrations.serializers import (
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
    http_method_names = [
        "get",
        "post",
        "patch",
        "head",
        "options",
    ]

    def get_queryset(self):
        queryset = Event.objects.select_related("created_by")

        user = self.request.user

        if user.is_authenticated and user.role in [
            "SUPER_ADMIN",
            "ADMIN",
        ]:
            return queryset

        return queryset.filter(status=Event.Status.PUBLISHED)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[IsAuthenticated],
        url_path="register",
    )
    def register(self, request, slug=None):
        """Register the logged-in student for this event."""

        # Only students can register.
        if request.user.role != "STUDENT":
            return Response(
                {"detail": "Only students can register for events."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Validate registration answers.
        serializer = RegistrationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Get the published event.
        event = self.get_object()

        with transaction.atomic():

            # Lock the event while checking capacity.
            event = Event.objects.select_for_update().get(pk=event.pk)

            now = timezone.now()

            # Check event status.
            if event.status != Event.Status.PUBLISHED:
                return Response(
                    {"detail": "This event is not open for registration."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Check registration opening time.
            if now < event.registration_opens_at:
                return Response(
                    {"detail": "Registration has not opened yet."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Check registration closing time.
            if now > event.registration_closes_at:
                return Response(
                    {"detail": "Registration has closed."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Prevent duplicate registrations.
            if Registration.objects.filter(
                event=event,
                student=request.user,
            ).exists():
                return Response(
                    {"detail": "You have already registered for this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Count registrations occupying seats.
            occupied_seats = Registration.objects.filter(
                event=event,
                status__in=[
                    Registration.Status.PENDING,
                    Registration.Status.APPROVED,
                ],
            ).count()

            # Decide whether the student gets a seat or is waitlisted.
            if (
                event.capacity is not None
                and occupied_seats >= event.capacity
            ):
                registration_status = Registration.Status.WAITLISTED
            else:
                registration_status = Registration.Status.PENDING

            # Create the registration.
            try:
                registration = Registration.objects.create(
                    event=event,
                    student=request.user,
                    status=registration_status,
                    answers=serializer.validated_data["answers"],
                )
            except IntegrityError:
                return Response(
                    {"detail": "You have already registered for this event."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        return Response(
            RegistrationSerializer(registration).data,
            status=status.HTTP_201_CREATED,
        )

