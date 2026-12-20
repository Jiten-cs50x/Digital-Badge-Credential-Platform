from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import User, UserRoleChange
from .serializers import (
    RoleAssignmentSerializer,
    RoleChangeAuditSerializer,
    StudentRegistrationSerializer,
    UserSerializer,
)
from .verification import load_verification_token, send_verification_email
from .permissions import IsPlatformAdmin


class CurrentUserView(RetrieveAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class StudentRegistrationView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=StudentRegistrationSerializer,
        responses={
            201: inline_serializer(
                name="StudentRegistrationResponse",
                fields={
                    "detail": serializers.CharField(),
                    "email": serializers.EmailField(),
                },
            ),
            400: OpenApiResponse(description="Invalid registration details."),
        },
    )
    def post(self, request):
        serializer = StudentRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        send_verification_email(user)
        return Response(
            {
                "detail": (
                    "Your student account has been created. "
                    "Check your email for the verification link before logging in."
                ),
                "email": user.email,
            },
            status=status.HTTP_201_CREATED,
        )


class VerifyEmailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=inline_serializer(
            name="EmailVerificationRequest",
            fields={"token": serializers.CharField()},
        ),
        responses={
            200: inline_serializer(
                name="EmailVerificationResponse",
                fields={"detail": serializers.CharField()},
            ),
            400: OpenApiResponse(description="Invalid or expired verification token."),
        },
    )
    def post(self, request):
        token = request.data.get("token")
        if not isinstance(token, str) or not token:
            return Response(
                {"detail": "A valid verification token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payload = load_verification_token(token)
            user_id = payload.get("user_id")
        except (signing.BadSignature, AttributeError):
            return Response(
                {"detail": "This verification link is invalid or has expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = get_object_or_404(User, pk=user_id, role=User.Role.STUDENT)
        if user.is_email_verified:
            return Response({"detail": "This email address is already verified."})
        if not user.is_active:
            return Response(
                {"detail": "This account is inactive. Contact an administrator."},
                status=status.HTTP_403_FORBIDDEN,
            )

        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])
        return Response({"detail": "Email verified successfully. You can now log in."})


class ResendVerificationEmailView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=inline_serializer(
            name="ResendVerificationRequest",
            fields={"email": serializers.EmailField()},
        ),
        responses={
            200: inline_serializer(
                name="ResendVerificationResponse",
                fields={"detail": serializers.CharField()},
            ),
        },
    )
    def post(self, request):
        email = request.data.get("email")
        if isinstance(email, str) and email.strip():
            user = User.objects.filter(
                email__iexact=email.strip(),
                role=User.Role.STUDENT,
                is_active=True,
                is_email_verified=False,
            ).first()
            if user:
                send_verification_email(user)

        return Response(
            {
                "detail": (
                    "If an unverified student account exists, "
                    "a verification email has been sent."
                )
            }
        )



class RoleManagementUserListView(ListAPIView):
    """Search existing accounts for an administrator to manage."""

    permission_classes = [IsPlatformAdmin]
    serializer_class = UserSerializer

    def get_queryset(self):
        queryset = User.objects.all().order_by("email")
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                email__icontains=search
            ) | queryset.filter(first_name__icontains=search) | queryset.filter(
                last_name__icontains=search
            )
        return queryset


class AssignUserRoleView(APIView):
    permission_classes = [IsPlatformAdmin]

    @extend_schema(
        request=RoleAssignmentSerializer,
        responses={
            200: UserSerializer,
            400: OpenApiResponse(description="Invalid role assignment."),
            403: OpenApiResponse(description="Insufficient role-management permission."),
            404: OpenApiResponse(description="User not found."),
        },
    )
    def post(self, request, user_id):
        serializer = RoleAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_role = serializer.validated_data["role"]

        if request.user.pk == user_id:
            return Response(
                {"detail": "You cannot change your own platform role."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if request.user.role == User.Role.ADMIN:
            if new_role not in (User.Role.ADMIN, User.Role.ACCOUNTS):
                return Response(
                    {"detail": "Admins may appoint Admin or Accounts users only."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        with transaction.atomic():
            target = get_object_or_404(
                User.objects.select_for_update(), pk=user_id
            )
            if request.user.role == User.Role.ADMIN and target.role != User.Role.STUDENT:
                return Response(
                    {"detail": "Admins may only promote existing Student accounts."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if target.role == new_role:
                return Response(
                    {"detail": "The user already has this role."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if new_role in (User.Role.ADMIN, User.Role.ACCOUNTS):
                if not target.is_active or not target.is_email_verified:
                    return Response(
                        {
                            "detail": (
                                "Only active users with verified email addresses "
                                "can receive privileged roles."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            if (
                target.role == User.Role.SUPER_ADMIN
                and new_role != User.Role.SUPER_ADMIN
                and User.objects.filter(
                    role=User.Role.SUPER_ADMIN, is_active=True
                ).count() <= 1
            ):
                return Response(
                    {"detail": "The last active Super Admin cannot be demoted."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            previous_role = target.role
            target.role = new_role
            target.save(update_fields=["role"])
            UserRoleChange.objects.create(
                actor=request.user,
                target=target,
                previous_role=previous_role,
                new_role=new_role,
            )

        return Response(UserSerializer(target).data)


class RoleChangeAuditListView(ListAPIView):
    permission_classes = [IsPlatformAdmin]
    serializer_class = RoleChangeAuditSerializer
    queryset = UserRoleChange.objects.select_related("actor", "target").all()


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=inline_serializer(
            name="PasswordResetRequest",
            fields={"email": serializers.EmailField()},
        ),
        responses={
            200: inline_serializer(
                name="PasswordResetRequestResponse",
                fields={"detail": serializers.CharField()},
            ),
            400: OpenApiResponse(description="Invalid email address."),
        },
    )
    def post(self, request):
        email_serializer = serializers.EmailField()
        email = request.data.get("email")
        try:
            email = email_serializer.run_validation(email)
        except serializers.ValidationError:
            return Response(
                {"email": ["Enter a valid email address."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(
            email__iexact=email.strip(),
            is_active=True,
            is_email_verified=True,
        ).first()
        if user:
            from .password_reset import send_password_reset_email
            send_password_reset_email(user)

        return Response(
            {
                "detail": (
                    "If an active, verified account exists for that email, "
                    "password reset instructions have been sent."
                )
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        request=inline_serializer(
            name="PasswordResetConfirm",
            fields={
                "uid": serializers.CharField(),
                "token": serializers.CharField(),
                "new_password": serializers.CharField(),
            },
        ),
        responses={
            200: inline_serializer(
                name="PasswordResetConfirmResponse",
                fields={"detail": serializers.CharField()},
            ),
            400: OpenApiResponse(description="Invalid, expired, or unusable reset token."),
        },
    )
    def post(self, request):
        uid = request.data.get("uid")
        token = request.data.get("token")
        new_password = request.data.get("new_password")
        if not all(isinstance(value, str) and value for value in (uid, token, new_password)):
            return Response(
                {"detail": "uid, token, and new_password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from django.contrib.auth.password_validation import validate_password
        from django.contrib.auth.tokens import default_token_generator
        from django.core.exceptions import ValidationError as DjangoValidationError
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken,
            OutstandingToken,
        )

        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True, is_email_verified=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            return Response(
                {"detail": "This password reset link is invalid or has expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            return Response(
                {"new_password": list(exc.messages)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=user.pk)
            if not default_token_generator.check_token(user, token):
                return Response(
                    {"detail": "This password reset link is invalid or has expired."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            user.set_password(new_password)
            user.save(update_fields=["password"])

            outstanding_tokens = OutstandingToken.objects.filter(user=user)
            for outstanding in outstanding_tokens:
                BlacklistedToken.objects.get_or_create(token=outstanding)

        return Response(
            {"detail": "Your password has been reset. You can now log in."},
            status=status.HTTP_200_OK,
        )
