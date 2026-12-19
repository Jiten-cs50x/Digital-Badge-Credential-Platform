from django.contrib import admin

from .models import (
    Attendance,
    ParticipantSubstitution,
    Registration,
    Team,
    TeamMembership,
    TeamMembershipAddition,
    TeamMembershipSubstitution,
)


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


class TeamMembershipInline(admin.TabularInline):
    model = TeamMembership
    extra = 0
    readonly_fields = (
        "student",
        "role",
        "status",
        "invited_by",
        "responded_at",
        "created_at",
        "updated_at",
    )
    can_delete = False
    max_num = 0


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "event",
        "leader",
        "status",
        "created_at",
        "reviewed_by",
    )
    list_filter = ("status", "event", "created_at")
    search_fields = ("name", "leader__email", "event__title")
    readonly_fields = (
        "id",
        "event",
        "name",
        "leader",
        "status",
        "submitted_at",
        "reviewed_at",
        "reviewed_by",
        "review_notes",
        "created_at",
        "updated_at",
    )
    inlines = [TeamMembershipInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TeamMembership)
class TeamMembershipAdmin(admin.ModelAdmin):
    list_display = ("team", "student", "role", "status", "invited_by", "created_at")
    list_filter = ("role", "status", "team__event")
    search_fields = ("team__name", "student__email", "invited_by__email")
    readonly_fields = (
        "id",
        "team",
        "student",
        "role",
        "status",
        "invited_by",
        "responded_at",
        "created_at",
        "updated_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TeamMembershipSubstitution)
class TeamMembershipSubstitutionAdmin(admin.ModelAdmin):
    list_display = ("team", "original_membership", "replacement_membership", "changed_by", "created_at")
    list_filter = ("event", "created_at")
    search_fields = ("team__name", "changed_by__email", "reason")
    readonly_fields = (
        "id", "event", "team", "original_membership", "replacement_membership",
        "changed_by", "reason", "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TeamMembershipAddition)
class TeamMembershipAdditionAdmin(admin.ModelAdmin):
    list_display = ("team", "membership", "added_by", "created_at")
    list_filter = ("event", "created_at")
    search_fields = ("team__name", "added_by__email", "reason")
    readonly_fields = ("id", "event", "team", "membership", "added_by", "reason", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
