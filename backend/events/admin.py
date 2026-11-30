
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
        "created_by",
    )

    list_filter = (
        "status",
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
