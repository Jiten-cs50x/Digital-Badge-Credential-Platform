from django.contrib import admin

from .models import Attendance, ParticipantSubstitution, Registration


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "event",
        "status",
        "submitted_at",
        "reviewed_by",
    )
    list_filter = ("status", "event", "submitted_at")
    search_fields = ("student__email", "event__title")
    readonly_fields = ("id", "submitted_at")


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("registration", "status", "marked_by", "marked_at")
    list_filter = ("status", "marked_at")
    search_fields = ("registration__student__email", "registration__event__title")
    readonly_fields = ("id", "marked_at")


@admin.register(ParticipantSubstitution)
class ParticipantSubstitutionAdmin(admin.ModelAdmin):
    list_display = (
        "event",
        "original_registration",
        "replacement_registration",
        "changed_by",
        "created_at",
    )
    list_filter = ("event", "created_at")
    search_fields = (
        "original_registration__student__email",
        "replacement_registration__student__email",
        "changed_by__email",
        "event__title",
        "reason",
    )
    readonly_fields = (
        "id",
        "event",
        "original_registration",
        "replacement_registration",
        "changed_by",
        "reason",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
