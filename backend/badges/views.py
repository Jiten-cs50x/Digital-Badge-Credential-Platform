from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions
from rest_framework.exceptions import ValidationError

from events.models import Event

from .models import BadgeTemplate, EventBadge
from .permissions import IsPlatformAdmin
from .serializers import BadgeTemplateSerializer, EventBadgeSerializer


class BadgeTemplateListCreateView(generics.ListCreateAPIView):
    serializer_class = BadgeTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_queryset(self):
        queryset = BadgeTemplate.objects.select_related("created_by")
        active = self.request.query_params.get("active")
        if active == "true":
            queryset = queryset.filter(is_active=True)
        elif active == "false":
            queryset = queryset.filter(is_active=False)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class BadgeTemplateDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = BadgeTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    queryset = BadgeTemplate.objects.select_related("created_by")
    http_method_names = ["get", "patch", "head", "options"]


class EventBadgeListCreateView(generics.ListCreateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_event(self):
        if not hasattr(self, "_event"):
            self._event = get_object_or_404(Event, slug=self.kwargs["event_slug"])
        return self._event

    def get_queryset(self):
        return (
            EventBadge.objects.filter(event=self.get_event())
            .select_related("event", "badge_template")
        )

    def perform_create(self, serializer):
        template = serializer.validated_data["badge_template"]
        if not template.is_active:
            raise ValidationError({
                "badge_template": "An inactive badge template cannot be assigned."
            })

        try:
            with transaction.atomic():
                serializer.save(event=self.get_event())
        except IntegrityError:
            # The serializer check gives a friendly error for normal duplicate
            # requests. This handles a concurrent request winning the race.
            if EventBadge.objects.filter(
                event=self.get_event(),
                badge_template=template,
            ).exists():
                raise ValidationError({
                    "badge_template": (
                        "This badge template is already assigned to this event."
                    )
                })
            raise


class EventBadgeDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return EventBadge.objects.filter(
            event__slug=self.kwargs["event_slug"]
        ).select_related("event", "badge_template")
