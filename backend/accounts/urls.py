from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenBlacklistView,
)

from .views import (
    AssignUserRoleView,
    CurrentUserView,
    GoogleOAuthLoginView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    RoleChangeAuditListView,
    RoleManagementUserListView,
    ResendVerificationEmailView,
    StudentRegistrationView,
    VerifyEmailView,
)


urlpatterns = [
    path("register/", StudentRegistrationView.as_view(), name="student_register"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password_reset_request"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("verify-email/", VerifyEmailView.as_view(), name="verify_email"),
    path(
        "resend-verification/",
        ResendVerificationEmailView.as_view(),
        name="resend_verification",
    ),
    path("login/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("google/", GoogleOAuthLoginView.as_view(), name="google_oauth_login"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("logout/", TokenBlacklistView.as_view(), name="token_blacklist"),
    path("me/", CurrentUserView.as_view(), name="current_user"),
    path("users/", RoleManagementUserListView.as_view(), name="role_management_users"),
    path("users/<int:user_id>/role/", AssignUserRoleView.as_view(), name="assign_user_role"),
    path("role-changes/", RoleChangeAuditListView.as_view(), name="role_change_audit"),
]
