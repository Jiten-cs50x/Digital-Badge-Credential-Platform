from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenBlacklistView,
)

from .views import (
    AssignUserRoleView,\n    CurrentUserView,\n    RoleChangeAuditListView,\n    RoleManagementUserListView,
    ResendVerificationEmailView,
    StudentRegistrationView,
    VerifyEmailView,
)


urlpatterns = [
    path("register/", StudentRegistrationView.as_view(), name="student_register"),
    path("verify-email/", VerifyEmailView.as_view(), name="verify_email"),
    path(
        "resend-verification/",
        ResendVerificationEmailView.as_view(),
        name="resend_verification",
    ),
    path("login/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("logout/", TokenBlacklistView.as_view(), name="token_blacklist"),
    path("me/", CurrentUserView.as_view(), name="current_user"),\n    path("users/", RoleManagementUserListView.as_view(), name="role_management_users"),\n    path("users/<int:user_id>/role/", AssignUserRoleView.as_view(), name="assign_user_role"),\n    path("role-changes/", RoleChangeAuditListView.as_view(), name="role_change_audit"),
]
