from django.contrib import admin

from .models import OutboundEmail


@admin.register(OutboundEmail)
class OutboundEmailAdmin(admin.ModelAdmin):
    list_display = (
        "id", "recipient", "subject", "status", "attempts",
        "next_attempt_at", "sent_at", "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("recipient", "subject", "dedupe_key")
    readonly_fields = (
        "recipient", "subject", "message", "status", "dedupe_key",
        "attempts", "max_attempts", "next_attempt_at", "last_attempt_at",
        "sent_at", "last_error", "created_at", "updated_at",
    )
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
