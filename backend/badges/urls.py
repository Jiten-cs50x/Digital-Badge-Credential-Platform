from django.urls import path

from .views import (
    AttendanceAwardGenerationView,
    BadgeAwardReviewView,
    BulkBadgeAwardReviewView,
    BadgeAwardListCreateView,
    BadgeTemplateDetailView,
    BadgeTemplateListCreateView,
    EventBadgeDetailView,
    EventBadgeListCreateView,
)


urlpatterns = [
    path(
        "badge-awards/<uuid:award_id>/review/",
        BadgeAwardReviewView.as_view(),
        name="badge-award-review",
    ),
    path(
        "badge-awards/bulk-review/",
        BulkBadgeAwardReviewView.as_view(),
        name="badge-award-bulk-review",
    ),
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
