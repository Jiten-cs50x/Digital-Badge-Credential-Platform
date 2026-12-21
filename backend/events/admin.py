from django.contrib import admin

from .models import Event


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "venue",
        "starts_at",
        "ends_at",
        "status",
        "capacity",
        "team_registration_enabled",
        "min_team_size",
        "max_team_size",
        "created_by",
    )

    list_filter = (
        "status",
        "team_registration_enabled",
        "starts_at",
    )

    search_fields = (
        "title",
        "venue",
        "description",
    )

    readonly_fields = (
        "id",
        "slug",
        "created_at",
        "updated_at",
    )

    ordering = ("-starts_at",)
