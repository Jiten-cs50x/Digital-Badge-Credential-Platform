from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, permissions, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from events.models import Event
from registrations.models import Attendance, Registration

from .models import BadgeAward, BadgeTemplate, EventBadge
from .permissions import IsPlatformAdmin
from .serializers import (
    BadgeAwardSerializer,
    BadgeTemplateSerializer,
    EventBadgeSerializer,
    ManualBadgeAwardCreateSerializer,
)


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


class BadgeAwardListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_event_badge(self, event_slug, event_badge_id):
        return get_object_or_404(
            EventBadge.objects.select_related("event", "badge_template"),
            event__slug=event_slug,
            pk=event_badge_id,
        )

    def get(self, request, event_slug, event_badge_id):
        event_badge = self.get_event_badge(event_slug, event_badge_id)
        awards = BadgeAward.objects.filter(
            event_badge=event_badge
        ).select_related("student", "event_badge__event", "event_badge__badge_template")
        return Response(BadgeAwardSerializer(awards, many=True).data)

    def post(self, request, event_slug, event_badge_id):
        event_badge = self.get_event_badge(event_slug, event_badge_id)
        if not event_badge.is_active:
            raise ValidationError({"detail": "Awards cannot be created for an inactive event badge."})

        serializer = ManualBadgeAwardCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = serializer.validated_data["student"]

        if not Registration.objects.filter(
            event=event_badge.event,
            student=student,
            status=Registration.Status.APPROVED,
        ).exists():
            raise ValidationError({
                "student_id": "The student must have an approved registration for this event."
            })

        try:
            with transaction.atomic():
                award = BadgeAward.objects.create(
                    event_badge=event_badge,
                    student=student,
                    eligibility_reason=serializer.validated_data["eligibility_reason"],
                    source=BadgeAward.Source.MANUAL,
                )
        except IntegrityError:
            raise ValidationError({
                "student_id": "This student already has this event badge award."
            })

        award = BadgeAward.objects.select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        ).get(pk=award.pk)
        return Response(
            BadgeAwardSerializer(award).data,
            status=status.HTTP_201_CREATED,
        )


class AttendanceAwardGenerationView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def post(self, request, event_slug, event_badge_id):
        with transaction.atomic():
            event_badge = get_object_or_404(
                EventBadge.objects.select_for_update().select_related(
                    "event", "badge_template"
                ),
                event__slug=event_slug,
                pk=event_badge_id,
            )
            if not event_badge.is_active:
                raise ValidationError({
                    "detail": "Awards cannot be generated for an inactive event badge."
                })

            attendance_status = event_badge.eligibility_rules.get(
                "attendance", Attendance.Status.PRESENT
            )
            if not isinstance(attendance_status, str):
                raise ValidationError({
                    "eligibility_rules": "The attendance criterion must be a status string."
                })
            attendance_status = attendance_status.upper()
            if attendance_status not in Attendance.Status.values:
                raise ValidationError({
                    "eligibility_rules": (
                        "Attendance criterion must be PRESENT, ABSENT, or EXCUSED."
                    )
                })

            eligible_registrations = Registration.objects.filter(
                event=event_badge.event,
                status=Registration.Status.APPROVED,
                attendance__status=attendance_status,
                student__role="STUDENT",
            ).select_related("student")

            created_awards = []
            existing_count = 0
            for registration in eligible_registrations:
                award, created = BadgeAward.objects.get_or_create(
                    event_badge=event_badge,
                    student=registration.student,
                    defaults={
                        "source": BadgeAward.Source.ATTENDANCE,
                        "eligibility_reason": (
                            f"Attendance recorded as {attendance_status}."
                        ),
                    },
                )
                if created:
                    created_awards.append(award)
                else:
                    existing_count += 1

        created_awards = BadgeAward.objects.filter(
            pk__in=[award.pk for award in created_awards]
        ).select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        )
        return Response({
            "created_count": len(created_awards),
            "already_awarded_count": existing_count,
            "awards": BadgeAwardSerializer(created_awards, many=True).data,
        }, status=status.HTTP_200_OK)


class EventBadgeDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return EventBadge.objects.filter(
            event__slug=self.kwargs["event_slug"]
        ).select_related("event", "badge_template")
