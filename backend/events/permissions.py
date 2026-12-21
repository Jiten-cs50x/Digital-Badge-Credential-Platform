
from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsPlatformAdminOrReadOnly(BasePermission):
    """
    Anyone can read published events.
    Only platform administrators can create or modify events.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True

        return (
            request.user.is_authenticated
            and request.user.is_active
            and request.user.role in ["SUPER_ADMIN", "ADMIN"]
        )
