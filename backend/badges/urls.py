from django.urls import path

from .views import (
    AttendanceAwardGenerationView,
    BadgeAwardListCreateView,
    BadgeTemplateDetailView,
    BadgeTemplateListCreateView,
    EventBadgeDetailView,
    EventBadgeListCreateView,
)


urlpatterns = [
    path(
        "badge-templates/",
        BadgeTemplateListCreateView.as_view(),
        name="badge-template-list",
    ),
    path(
        "badge-templates/<uuid:pk>/",
        BadgeTemplateDetailView.as_view(),
        name="badge-template-detail",
    ),
    path(
        "events/<slug:event_slug>/badges/",
        EventBadgeListCreateView.as_view(),
        name="event-badge-list",
    ),
    path(
        "events/<slug:event_slug>/badges/<uuid:pk>/",
        EventBadgeDetailView.as_view(),
        name="event-badge-detail",
    ),
    path(
        "events/<slug:event_slug>/badges/<uuid:event_badge_id>/awards/",
        BadgeAwardListCreateView.as_view(),
        name="event-badge-awards",
    ),
    path(
        "events/<slug:event_slug>/badges/<uuid:event_badge_id>/awards/generate-attendance/",
        AttendanceAwardGenerationView.as_view(),
        name="event-badge-generate-attendance-awards",
    ),
]
