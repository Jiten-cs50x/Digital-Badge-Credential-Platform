from django.core import signing
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import serializers
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer

from .models import User
from .serializers import StudentRegistrationSerializer, UserSerializer
from .verification import load_verification_token, send_verification_email


class CurrentUserView(RetrieveAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class StudentRegistrationView(APIView):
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
    permission_classes = [AllowAny]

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
    permission_classes = [AllowAny]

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
    permission_classes = [AllowAny]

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
