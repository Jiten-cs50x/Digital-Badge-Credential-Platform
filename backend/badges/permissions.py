from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsPlatformAdmin(BasePermission):
    """Only authenticated platform administrators can manage badges."""

    message = "Only platform administrators can manage badges."

    def has_permission(self, request, view):
        return (
            request.user.is_authenticated
            and request.user.is_active
            and request.user.role in ["SUPER_ADMIN", "ADMIN"]
        )
