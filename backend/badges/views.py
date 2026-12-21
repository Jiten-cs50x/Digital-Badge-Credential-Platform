from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.urls import reverse
from django.http import HttpResponse
from rest_framework import generics, permissions, status, serializers
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import (
    extend_schema,
    OpenApiResponse,
    OpenApiTypes,
    OpenApiParameter,
    inline_serializer,
)

from events.models import Event
from registrations.models import Attendance, Registration, Team, TeamMembership

from .models import (
    BadgeAward, BadgeTemplate, CertificateTemplate, Credential, EventBadge,
    Organisation, OrganisationCertificateTemplate, OrganisationRoleCredential,
)
from .permissions import IsPlatformAdmin
from .serializers import (
    BadgeAwardSerializer,
    BadgeTemplateSerializer,
    CertificateTemplateSerializer,
    EventBadgeSerializer,
    ManualBadgeAwardCreateSerializer,
    ManualCredentialIssueSerializer,
    BadgeAwardReviewSerializer,
    BulkBadgeAwardReviewSerializer,
    BulkCredentialIssueSerializer,
    TeamCredentialIssueSerializer,
    CredentialSerializer,
    CredentialRevocationSerializer,
    CredentialReplacementSerializer,
    PublicCredentialVerificationSerializer,
    OrganisationSerializer,
    OrganisationCertificateTemplateSerializer,
    OrganisationRoleCredentialIssueSerializer,
    OrganisationRoleCredentialSerializer,
    PublicOrganisationRoleCredentialSerializer,
)
from .services import issue_credential, render_certificate_pdf, render_credential_certificate_pdf, render_organisation_role_credential_pdf
from notifications.messages import queue_credential_revoked


class BadgeTemplateListCreateView(generics.ListCreateAPIView):
    serializer_class = BadgeTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_queryset(self):
        queryset = BadgeTemplate.objects.select_related("created_by")
        active = self.request.query_params.get("active")
        if active == "true":
            queryset = queryset.filter(is_active=True)
        elif active == "false":
            queryset = queryset.filter(is_active=False)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class BadgeTemplateDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = BadgeTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    queryset = BadgeTemplate.objects.select_related("created_by")
    http_method_names = ["get", "patch", "head", "options"]


class EventBadgeListCreateView(generics.ListCreateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_event(self):
        if not hasattr(self, "_event"):
            self._event = get_object_or_404(Event, slug=self.kwargs["event_slug"])
        return self._event

    def get_queryset(self):
        return (
            EventBadge.objects.filter(event=self.get_event())
            .select_related("event", "badge_template")
        )

    def perform_create(self, serializer):
        template = serializer.validated_data["badge_template"]
        if not template.is_active:
            raise ValidationError({
                "badge_template": "An inactive badge template cannot be assigned."
            })

        try:
            with transaction.atomic():
                serializer.save(event=self.get_event())
        except IntegrityError:
            if EventBadge.objects.filter(
                event=self.get_event(),
                badge_template=template,
            ).exists():
                raise ValidationError({
                    "badge_template": (
                        "This badge template is already assigned to this event."
                    )
                })
            raise


class EventBadgeDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return EventBadge.objects.filter(
            event__slug=self.kwargs["event_slug"]
        ).select_related("event", "badge_template")


class BadgeAwardListCreateView(generics.GenericAPIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    serializer_class = BadgeAwardSerializer

    def get_event_badge(self, event_slug, event_badge_id):
        return get_object_or_404(
            EventBadge.objects.select_related("event", "badge_template"),
            event__slug=event_slug,
            pk=event_badge_id,
        )

    @extend_schema(
        parameters=[
            OpenApiParameter("page", OpenApiTypes.INT, OpenApiParameter.QUERY),
            OpenApiParameter("page_size", OpenApiTypes.INT, OpenApiParameter.QUERY),
        ],
        responses=inline_serializer(
            name="BadgeAwardPaginatedResponse",
            fields={
                "count": serializers.IntegerField(),
                "next": serializers.URLField(allow_null=True),
                "previous": serializers.URLField(allow_null=True),
                "results": BadgeAwardSerializer(many=True),
            },
        ),
    )
    def get(self, request, event_slug, event_badge_id):
        event_badge = self.get_event_badge(event_slug, event_badge_id)
        awards = BadgeAward.objects.filter(
            event_badge=event_badge
        ).select_related("student", "event_badge__event", "event_badge__badge_template")

        award_status = request.query_params.get("status")
        if award_status:
            if award_status not in BadgeAward.Status.values:
                raise ValidationError({"status": "Invalid badge award status."})
            awards = awards.filter(status=award_status)

        category = request.query_params.get("category")
        if category:
            if category not in BadgeAward.Category.values:
                raise ValidationError({"category": "Invalid badge award category."})
            awards = awards.filter(category=category)

        student_email = request.query_params.get("student")
        if student_email:
            awards = awards.filter(student__email__icontains=student_email)

        page = self.paginate_queryset(awards)
        serializer = self.get_serializer(page, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(request=ManualBadgeAwardCreateSerializer, responses={201: BadgeAwardSerializer})
    def post(self, request, event_slug, event_badge_id):
        event_badge = self.get_event_badge(event_slug, event_badge_id)
        if not event_badge.is_active:
            raise ValidationError({"detail": "Awards cannot be created for an inactive event badge."})

        serializer = ManualBadgeAwardCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = serializer.validated_data["student"]

        if not Registration.objects.filter(
            event=event_badge.event,
            student=student,
            status=Registration.Status.APPROVED,
        ).exists():
            raise ValidationError({
                "student_id": "The student must have an approved registration for this event."
            })

        try:
            with transaction.atomic():
                award = BadgeAward.objects.create(
                    event_badge=event_badge,
                    student=student,
                    eligibility_reason=serializer.validated_data["eligibility_reason"],
                    category=serializer.validated_data["category"],
                    source=BadgeAward.Source.MANUAL,
                )
        except IntegrityError:
            raise ValidationError({
                "student_id": "This student already has this event badge award."
            })

        award = BadgeAward.objects.select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        ).get(pk=award.pk)
        return Response(
            BadgeAwardSerializer(award).data,
            status=status.HTTP_201_CREATED,
        )


class AttendanceAwardGenerationView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, event_slug, event_badge_id):
        with transaction.atomic():
            event_badge = get_object_or_404(
                EventBadge.objects.select_for_update().select_related(
                    "event", "badge_template"
                ),
                event__slug=event_slug,
                pk=event_badge_id,
            )
            if not event_badge.is_active:
                raise ValidationError({
                    "detail": "Awards cannot be generated for an inactive event badge."
                })

            attendance_status = event_badge.eligibility_rules.get(
                "attendance", Attendance.Status.PRESENT
            )
            if not isinstance(attendance_status, str):
                raise ValidationError({
                    "eligibility_rules": "The attendance criterion must be a status string."
                })
            attendance_status = attendance_status.upper()
            if attendance_status not in Attendance.Status.values:
                raise ValidationError({
                    "eligibility_rules": (
                        "Attendance criterion must be PRESENT, ABSENT, or EXCUSED."
                    )
                })

            eligible_registrations = Registration.objects.filter(
                event=event_badge.event,
                status=Registration.Status.APPROVED,
                attendance__status=attendance_status,
                student__role="STUDENT",
            ).select_related("student")

            created_awards = []
            existing_count = 0
            for registration in eligible_registrations:
                award, created = BadgeAward.objects.get_or_create(
                    event_badge=event_badge,
                    student=registration.student,
                    defaults={
                        "source": BadgeAward.Source.ATTENDANCE,
                        "eligibility_reason": (
                            f"Attendance recorded as {attendance_status}."
                        ),
                    },
                )
                if created:
                    created_awards.append(award)
                else:
                    existing_count += 1

        created_awards = BadgeAward.objects.filter(
            pk__in=[award.pk for award in created_awards]
        ).select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        )
        return Response({
            "created_count": len(created_awards),
            "already_awarded_count": existing_count,
            "awards": BadgeAwardSerializer(created_awards, many=True).data,
        }, status=status.HTTP_200_OK)


class EventBadgeDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = EventBadgeSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return EventBadge.objects.filter(
            event__slug=self.kwargs["event_slug"]
        ).select_related("event", "badge_template")



class BadgeAwardReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=BadgeAwardReviewSerializer, responses=BadgeAwardSerializer)
    def post(self, request, award_id):
        serializer = BadgeAwardReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            award = get_object_or_404(
                BadgeAward.objects.select_for_update(),
                pk=award_id,
            )
            if award.status != BadgeAward.Status.PENDING:
                raise ValidationError({
                    "status": "Only pending awards can be reviewed."
                })

            award.status = serializer.validated_data["status"]
            award.review_notes = serializer.validated_data["review_notes"]
            award.reviewed_by = request.user
            award.reviewed_at = timezone.now()
            award.save(update_fields=[
                "status",
                "review_notes",
                "reviewed_by",
                "reviewed_at",
                "updated_at",
            ])

        award = BadgeAward.objects.select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        ).get(pk=award.pk)
        return Response(BadgeAwardSerializer(award).data)


class BulkBadgeAwardReviewView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=BulkBadgeAwardReviewSerializer, responses=OpenApiResponse(description="Review count and updated badge awards."))
    def post(self, request):
        serializer = BulkBadgeAwardReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        award_ids = data["award_ids"]

        with transaction.atomic():
            awards = list(
                BadgeAward.objects.select_for_update().filter(pk__in=award_ids)
            )
            found_ids = {award.pk for award in awards}
            missing_ids = [str(award_id) for award_id in award_ids if award_id not in found_ids]
            if missing_ids:
                raise ValidationError({
                    "award_ids": "One or more award IDs do not exist."
                })

            non_pending = [
                str(award.pk)
                for award in awards
                if award.status != BadgeAward.Status.PENDING
            ]
            if non_pending:
                raise ValidationError({
                    "award_ids": (
                        "Every award must be pending. Already reviewed awards: "
                        + ", ".join(non_pending)
                    )
                })

            reviewed_at = timezone.now()
            BadgeAward.objects.filter(pk__in=award_ids).update(
                status=data["status"],
                review_notes=data["review_notes"],
                reviewed_by=request.user,
                reviewed_at=reviewed_at,
                updated_at=reviewed_at,
            )

        reviewed_awards = BadgeAward.objects.filter(
            pk__in=award_ids
        ).select_related(
            "student", "event_badge__event", "event_badge__badge_template"
        )
        return Response({
            "reviewed_count": len(award_ids),
            "awards": BadgeAwardSerializer(reviewed_awards, many=True).data,
        })



class CertificateTemplateListCreateView(generics.ListCreateAPIView):
    """Admins upload and manage reusable certificate background designs."""

    serializer_class = CertificateTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        queryset = CertificateTemplate.objects.select_related("created_by")
        active = self.request.query_params.get("active")
        if active == "true":
            queryset = queryset.filter(is_active=True)
        elif active == "false":
            queryset = queryset.filter(is_active=False)
        return queryset

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CertificateTemplateDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = CertificateTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    parser_classes = [MultiPartParser, FormParser]
    queryset = CertificateTemplate.objects.select_related("created_by")
    http_method_names = ["get", "patch", "head", "options"]


class CertificateTemplatePreviewView(APIView):
    """Render a sample PDF so admins can check a template before assigning it."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        template = get_object_or_404(CertificateTemplate, pk=pk)
        sample_values = {
            "student_name": "Sample Student",
            "event_title": "Sample Event",
            "badge_name": "Sample Achievement",
            "issued_at": timezone.localtime().strftime("%d %B %Y"),
            "credential_id": "PREVIEW-CREDENTIAL",
        }
        pdf_content = render_certificate_pdf(
            template,
            sample_values,
            verification_url="PREVIEW ONLY - this QR code is not a real credential",
        )
        response = HttpResponse(pdf_content, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="certificate-preview-{template.pk}.pdf"'
        )
        return response


class MyCertificateDownloadView(APIView):
    """Download a PDF generated from the template assigned to the student's award."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, credential_id):
        credential = get_object_or_404(
            Credential.objects.select_related(
                "badge_award__student",
                "badge_award__event_badge__certificate_template",
            ),
            pk=credential_id,
            badge_award__student=request.user,
        )
        if credential.is_revoked:
            raise ValidationError({"detail": "A revoked credential cannot be downloaded."})
        if credential.badge_award.event_badge.certificate_template is None:
            raise ValidationError({
                "detail": "No certificate template is assigned to this credential."
            })

        verification_url = request.build_absolute_uri(
            reverse(
                "public-credential-verification",
                kwargs={"public_id": credential.public_id},
            )
        )
        pdf_content = render_credential_certificate_pdf(credential, verification_url)
        response = HttpResponse(pdf_content, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="certificate-{credential.public_id}.pdf"'
        )
        return response


class ManualCredentialIssueView(APIView):
    """Issue a credential directly to an eligible student, recording the admin action."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=ManualCredentialIssueSerializer, responses={200: CredentialSerializer, 201: CredentialSerializer})
    def post(self, request, event_slug, event_badge_id):
        serializer = ManualCredentialIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            event_badge = get_object_or_404(
                EventBadge.objects.select_for_update().select_related(
                    "event", "badge_template"
                ),
                event__slug=event_slug,
                pk=event_badge_id,
            )
            if not event_badge.is_active:
                raise ValidationError({"detail": "Credentials cannot be issued for an inactive event badge."})

            student = data["student"]
            if not Registration.objects.filter(
                event=event_badge.event,
                student=student,
                status=Registration.Status.APPROVED,
            ).exists():
                raise ValidationError({
                    "student_id": "The student must have an approved registration for this event."
                })

            award = BadgeAward.objects.select_for_update().filter(
                event_badge=event_badge,
                student=student,
            ).first()
            if award is None:
                award = BadgeAward.objects.create(
                    event_badge=event_badge,
                    student=student,
                    status=BadgeAward.Status.APPROVED,
                    category=data["category"],
                    eligibility_reason=data["reason"],
                    source=BadgeAward.Source.MANUAL,
                    reviewed_by=request.user,
                    reviewed_at=timezone.now(),
                    review_notes="Direct manual credential issuance.",
                )
            elif award.status != BadgeAward.Status.APPROVED:
                raise ValidationError({
                    "award": "An existing pending or rejected award must be resolved before direct issuance."
                })
            elif award.category != data["category"]:
                raise ValidationError({
                    "category": "The existing approved award has a different category. Use the award review workflow."
                })

            existing = Credential.objects.filter(badge_award=award).first()
            if existing is not None:
                return Response(
                    CredentialSerializer(existing).data,
                    status=status.HTTP_200_OK,
                )

            credential = issue_credential(
                award,
                timezone.now(),
                issued_by=request.user,
                issuance_method=Credential.IssuanceMethod.MANUAL,
            )

        return Response(
            CredentialSerializer(credential).data,
            status=status.HTTP_201_CREATED,
        )


class CredentialIssueView(APIView):
    """Admin endpoint that issues a credential for an approved award."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=None, responses={200: CredentialSerializer, 201: CredentialSerializer})
    def post(self, request, award_id):
        with transaction.atomic():
            award = get_object_or_404(
                BadgeAward.objects.select_for_update().select_related(
                    "student", "event_badge__event", "event_badge__badge_template"
                ),
                pk=award_id,
            )

            existing = Credential.objects.filter(badge_award=award).first()
            if existing is not None:
                return Response(
                    CredentialSerializer(existing).data,
                    status=status.HTTP_200_OK,
                )

            if award.status != BadgeAward.Status.APPROVED:
                raise ValidationError({
                    "status": "Only approved badge awards can receive credentials."
                })

            issued_at = timezone.now()
            credential = issue_credential(award, issued_at, issued_by=request.user)

        return Response(
            CredentialSerializer(credential).data,
            status=status.HTTP_201_CREATED,
        )


class BulkCredentialIssueView(APIView):
    """Issue credentials for a batch of approved awards as one atomic operation."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=BulkCredentialIssueSerializer, responses=OpenApiResponse(description="Credential issuance counts and credentials."))
    def post(self, request):
        serializer = BulkCredentialIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        award_ids = serializer.validated_data["award_ids"]

        with transaction.atomic():
            awards = list(
                BadgeAward.objects.select_for_update()
                .filter(pk__in=award_ids)
                .select_related(
                    "student", "event_badge__event", "event_badge__badge_template"
                )
                .order_by("pk")
            )
            found_ids = {award.pk for award in awards}
            if len(found_ids) != len(award_ids):
                raise ValidationError({
                    "award_ids": "One or more award IDs do not exist."
                })

            ineligible = [
                str(award.pk)
                for award in awards
                if award.status != BadgeAward.Status.APPROVED
            ]
            if ineligible:
                raise ValidationError({
                    "award_ids": (
                        "Every award must be approved. Ineligible awards: "
                        + ", ".join(ineligible)
                    )
                })

            existing_credentials = {
                credential.badge_award_id: credential
                for credential in Credential.objects.filter(
                    badge_award_id__in=award_ids
                )
            }
            issued_at = timezone.now()
            created_count = 0
            for award in awards:
                if award.pk not in existing_credentials:
                    credential = issue_credential(
                        award,
                        issued_at,
                        issued_by=request.user,
                    )
                    existing_credentials[award.pk] = credential
                    created_count += 1

        credentials = [
            existing_credentials[award_id]
            for award_id in award_ids
        ]
        return Response({
            "requested_count": len(award_ids),
            "created_count": created_count,
            "already_issued_count": len(award_ids) - created_count,
            "credentials": CredentialSerializer(credentials, many=True).data,
        }, status=status.HTTP_200_OK)


class TeamCredentialIssueView(APIView):
    """Issue one individual credential to every eligible member of an approved team."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=TeamCredentialIssueSerializer, responses=OpenApiResponse(description="Team credential issuance counts and credentials."))
    def post(self, request, event_slug, team_id, event_badge_id):
        serializer = TeamCredentialIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            team = get_object_or_404(
                Team.objects.select_for_update().select_related("event"),
                pk=team_id,
                event__slug=event_slug,
            )
            event_badge = get_object_or_404(
                EventBadge.objects.select_for_update().select_related(
                    "event", "badge_template"
                ),
                pk=event_badge_id,
                event=team.event,
            )
            if team.status != Team.Status.APPROVED:
                raise ValidationError({
                    "team": "Credentials can only be issued to an approved team."
                })
            if not event_badge.is_active:
                raise ValidationError({
                    "event_badge": "Credentials cannot be issued for an inactive event badge."
                })

            memberships = list(
                TeamMembership.objects.select_for_update()
                .filter(team=team, status=TeamMembership.Status.ACCEPTED)
                .select_related("student")
                .order_by("student_id")
            )
            if not memberships:
                raise ValidationError({
                    "team": "The approved team has no accepted members."
                })

            student_ids = [membership.student_id for membership in memberships]
            approved_ids = set(
                Registration.objects.filter(
                    event=team.event,
                    student_id__in=student_ids,
                    status=Registration.Status.APPROVED,
                ).values_list("student_id", flat=True)
            )
            if approved_ids != set(student_ids):
                raise ValidationError({
                    "team": (
                        "Every accepted team member must have an approved event registration "
                        "before credentials can be issued."
                    )
                })

            awards = {
                award.student_id: award
                for award in BadgeAward.objects.select_for_update().filter(
                    event_badge=event_badge,
                    student_id__in=student_ids,
                ).select_related(
                    "student", "event_badge__event", "event_badge__badge_template"
                )
            }
            blocked = [
                str(student_id)
                for student_id, award in awards.items()
                if award.status != BadgeAward.Status.APPROVED
            ]
            if blocked:
                raise ValidationError({
                    "team": (
                        "Existing pending or rejected awards must be resolved before team "
                        "credentials can be issued. Affected student IDs: "
                        + ", ".join(blocked)
                    )
                })

            mismatched = [
                str(student_id)
                for student_id, award in awards.items()
                if award.category != data["category"]
            ]
            if mismatched:
                raise ValidationError({
                    "category": (
                        "An existing approved team-member award has a different category. "
                        "Resolve those awards before issuing this team batch."
                    )
                })

            issued_at = timezone.now()
            created_count = 0
            credentials_by_student = {}
            for membership in memberships:
                award = awards.get(membership.student_id)
                if award is None:
                    award = BadgeAward.objects.create(
                        event_badge=event_badge,
                        student=membership.student,
                        status=BadgeAward.Status.APPROVED,
                        category=data["category"],
                        eligibility_reason=data["reason"],
                        source=BadgeAward.Source.MANUAL,
                        reviewed_by=request.user,
                        reviewed_at=issued_at,
                        review_notes=f"Team credential issuance for {team.name}.",
                    )
                    awards[membership.student_id] = award

                credential = Credential.objects.filter(badge_award=award).first()
                if credential is None:
                    credential = issue_credential(
                        award,
                        issued_at,
                        issued_by=request.user,
                        issuance_method=Credential.IssuanceMethod.MANUAL,
                    )
                    created_count += 1
                credentials_by_student[membership.student_id] = credential

        ordered_credentials = [
            credentials_by_student[student_id] for student_id in student_ids
        ]
        return Response({
            "team_id": str(team.pk),
            "team_name": team.name,
            "recipient_count": len(student_ids),
            "created_count": created_count,
            "already_issued_count": len(student_ids) - created_count,
            "credentials": CredentialSerializer(ordered_credentials, many=True).data,
        }, status=status.HTTP_200_OK)


class CredentialReplaceView(APIView):
    """Reissue a credential while retaining the original public verification record."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=CredentialReplacementSerializer, responses=OpenApiResponse(description="Original and replacement credential records."))
    def post(self, request, credential_id):
        serializer = CredentialReplacementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]

        with transaction.atomic():
            original = get_object_or_404(
                Credential.objects.select_for_update().select_related(
                    "badge_award__student",
                    "badge_award__event_badge__event",
                    "badge_award__event_badge__badge_template",
                ),
                pk=credential_id,
            )
            if original.is_revoked:
                return Response(
                    {"detail": "A revoked credential cannot be replaced again."},
                    status=status.HTTP_409_CONFLICT,
                )
            if Credential.objects.filter(replaces=original).exists():
                return Response(
                    {"detail": "This credential already has a replacement."},
                    status=status.HTTP_409_CONFLICT,
                )
            if original.badge_award.status != BadgeAward.Status.APPROVED:
                raise ValidationError({
                    "award": "Only credentials for approved awards can be replaced."
                })

            issued_at = timezone.now()
            original.is_revoked = True
            original.revoked_at = issued_at
            original.revoked_by = request.user
            original.revocation_reason = f"Replaced: {reason}"
            original.save(update_fields=[
                "is_revoked", "revoked_at", "revoked_by", "revocation_reason"
            ])
            original = Credential.objects.select_related(
                "badge_award__student", "badge_award__event_badge__event",
                "badge_award__event_badge__badge_template",
            ).get(pk=original.pk)
            queue_credential_revoked(original)

            replacement = issue_credential(
                original.badge_award,
                issued_at,
                issued_by=request.user,
                issuance_method=Credential.IssuanceMethod.REISSUE,
                replaces=original,
                replacement_reason=reason,
            )

        return Response({
            "original": CredentialSerializer(original).data,
            "replacement": CredentialSerializer(replacement).data,
        }, status=status.HTTP_201_CREATED)


class CredentialRevokeView(APIView):
    """Allow platform administrators to revoke an issued credential."""

    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=CredentialRevocationSerializer, responses=OpenApiResponse(description="Revocation details for the credential."))
    def post(self, request, credential_id):
        serializer = CredentialRevocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            credential = get_object_or_404(
                Credential.objects.select_for_update(),
                pk=credential_id,
            )
            if credential.is_revoked:
                return Response(
                    {"detail": "This credential has already been revoked."},
                    status=status.HTTP_409_CONFLICT,
                )

            credential.is_revoked = True
            credential.revoked_at = timezone.now()
            credential.revoked_by = request.user
            credential.revocation_reason = serializer.validated_data["reason"]
            credential.save(update_fields=[
                "is_revoked",
                "revoked_at",
                "revoked_by",
                "revocation_reason",
            ])
            credential = Credential.objects.select_related(
                "badge_award__student", "badge_award__event_badge__event",
                "badge_award__event_badge__badge_template",
            ).get(pk=credential.pk)
            queue_credential_revoked(credential)

        return Response({
            "id": str(credential.pk),
            "public_id": str(credential.public_id),
            "is_revoked": credential.is_revoked,
            "revoked_at": credential.revoked_at,
            "revoked_by": credential.revoked_by_id,
            "revocation_reason": credential.revocation_reason,
        }, status=status.HTTP_200_OK)


class MyCredentialListView(generics.ListAPIView):
    """A student can view only credentials belonging to their own awards."""

    serializer_class = CredentialSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Credential.objects.filter(
            badge_award__student=self.request.user
        ).select_related("badge_award")


class PublicCredentialVerificationView(generics.RetrieveAPIView):
    """Public lookup by opaque credential identifier; revoked credentials remain visible."""

    throttle_scope = "public_credential_verification"
    serializer_class = PublicCredentialVerificationSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "public_id"
    lookup_url_kwarg = "public_id"

    def get_queryset(self):
        return Credential.objects.select_related(
            "badge_award__student",
            "badge_award__event_badge__event",
            "badge_award__event_badge__badge_template",
        )



class OrganisationListCreateView(generics.ListCreateAPIView):
    serializer_class = OrganisationSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    queryset = Organisation.objects.all()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class OrganisationCertificateTemplateListCreateView(generics.ListCreateAPIView):
    serializer_class = OrganisationCertificateTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    parser_classes = [MultiPartParser, FormParser]

    def get_organisation(self):
        return get_object_or_404(Organisation, slug=self.kwargs["organisation_slug"], is_active=True)

    def get_queryset(self):
        queryset = OrganisationCertificateTemplate.objects.filter(organisation=self.get_organisation()).select_related("organisation", "created_by")
        active = self.request.query_params.get("active")
        if active == "true":
            queryset = queryset.filter(is_active=True)
        elif active == "false":
            queryset = queryset.filter(is_active=False)
        return queryset

    def perform_create(self, serializer):
        serializer.save(organisation=self.get_organisation(), created_by=self.request.user)


class OrganisationCertificateTemplateDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = OrganisationCertificateTemplateSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    parser_classes = [MultiPartParser, FormParser]
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        return OrganisationCertificateTemplate.objects.filter(organisation__slug=self.kwargs["organisation_slug"]).select_related("organisation", "created_by")


class OrganisationDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = OrganisationSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]
    queryset = Organisation.objects.all()
    lookup_field = "slug"
    http_method_names = ["get", "patch", "head", "options"]


class OrganisationRoleCredentialListCreateView(generics.ListCreateAPIView):
    serializer_class = OrganisationRoleCredentialSerializer
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    def get_organisation(self):
        return get_object_or_404(Organisation, slug=self.kwargs["organisation_slug"], is_active=True)

    def get_queryset(self):
        return OrganisationRoleCredential.objects.filter(
            organisation=self.get_organisation()
        ).select_related("organisation", "recipient", "issued_by", "revoked_by", "certificate_template")

    def create(self, request, *args, **kwargs):
        input_serializer = OrganisationRoleCredentialIssueSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data
        organisation = self.get_organisation()
        recipient = data["recipient"]
        certificate_template = data.get("certificate_template")
        if certificate_template and certificate_template.organisation_id != organisation.id:
            raise ValidationError({"certificate_template_id": "The selected template belongs to another organisation."})
        start = data["start_date"]
        end = data.get("end_date")

        def date_label(value, precision):
            if value is None:
                return None
            return value.strftime("%B %Y") if precision == OrganisationRoleCredential.DatePrecision.MONTH else value.isoformat()

        snapshot = {
            "organisation": organisation.name,
            "institution": organisation.institution,
            "recipient": " ".join(part for part in [recipient.first_name, recipient.last_name] if part).strip() or "Credential holder",
            "role_title": data["role_title"],
            "tenure_start": date_label(start, data["start_date_precision"]),
            "tenure_end": date_label(end, data["end_date_precision"]) if end else "Present",
            "certificate_template": certificate_template.name if certificate_template else None,
        }
        credential = OrganisationRoleCredential.objects.create(
            organisation=organisation,
            recipient=recipient,
            certificate_template=certificate_template,
            role_title=data["role_title"],
            start_date=start,
            start_date_precision=data["start_date_precision"],
            end_date=end,
            end_date_precision=data["end_date_precision"],
            issued_by=request.user,
            snapshot=snapshot,
        )
        return Response(self.get_serializer(credential).data, status=status.HTTP_201_CREATED)


class MyOrganisationRoleCredentialCertificateDownloadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    def get(self, request, credential_id):
        credential = get_object_or_404(
            OrganisationRoleCredential.objects.select_related("organisation", "recipient", "certificate_template"),
            pk=credential_id,
            recipient=request.user,
        )
        if credential.is_revoked:
            raise ValidationError({"detail": "A revoked credential cannot be downloaded."})
        if credential.certificate_template is None:
            raise ValidationError({"detail": "No certificate template was selected for this credential."})
        verification_url = request.build_absolute_uri(
            reverse("public-organisation-role-credential-verification", kwargs={"public_id": credential.public_id})
        )
        pdf_content = render_organisation_role_credential_pdf(credential, verification_url)
        response = HttpResponse(pdf_content, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="organisation-credential-{credential.public_id}.pdf"'
        return response


class MyOrganisationRoleCredentialListView(generics.ListAPIView):
    serializer_class = OrganisationRoleCredentialSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return OrganisationRoleCredential.objects.filter(
            recipient=self.request.user
        ).select_related("organisation", "recipient", "issued_by", "revoked_by")


class PublicOrganisationRoleCredentialVerificationView(generics.RetrieveAPIView):
    serializer_class = PublicOrganisationRoleCredentialSerializer
    permission_classes = [permissions.AllowAny]
    throttle_scope = "public_credential_verification"
    lookup_field = "public_id"
    lookup_url_kwarg = "public_id"
    queryset = OrganisationRoleCredential.objects.all()


class OrganisationRoleCredentialRevokeView(APIView):
    permission_classes = [permissions.IsAuthenticated, IsPlatformAdmin]

    @extend_schema(request=CredentialRevocationSerializer, responses=OpenApiResponse(description="Revoked organisational role credential."))
    def post(self, request, credential_id):
        serializer = CredentialRevocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            credential = get_object_or_404(
                OrganisationRoleCredential.objects.select_for_update(),
                pk=credential_id,
            )
            if credential.is_revoked:
                return Response({"detail": "This credential has already been revoked."}, status=status.HTTP_409_CONFLICT)
            credential.is_revoked = True
            credential.revoked_at = timezone.now()
            credential.revoked_by = request.user
            credential.revocation_reason = serializer.validated_data["reason"]
            credential.save(update_fields=["is_revoked", "revoked_at", "revoked_by", "revocation_reason"])
        return Response(self.get_serializer_data(credential), status=status.HTTP_200_OK)

    @staticmethod
    def get_serializer_data(credential):
        return OrganisationRoleCredentialSerializer(credential).data
