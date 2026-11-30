
from django.contrib import admin

from .models import Registration, Attendance


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):

    list_display = (
        "student",
        "event",
        "status",
        "submitted_at",
        "reviewed_by",
    )

    list_filter = (
        "status",
        "event",
        "submitted_at",
    )

    search_fields = (
        "student__email",
        "event__title",
    )

    readonly_fields = (
        "id",
        "submitted_at",
    )


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):

    list_display = (
        "registration",
        "status",
        "marked_by",
        "marked_at",
    )

    list_filter = (
        "status",
        "marked_at",
    )

    search_fields = (
        "registration__student__email",
        "registration__event__title",
    )

    readonly_fields = (
        "id",
        "marked_at",
    )
