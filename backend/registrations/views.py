from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from uuid import UUID
from rest_framework import status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.models import User
from events.models import Event
from payments.models import EventPaymentConfig, Payment
from notifications.services import enqueue_email
from notifications.messages import (
    queue_registration_status,
    queue_team_invitation,
    queue_team_status,
)
from payments.services import (
    create_individual_payment_obligation,
    create_team_payment_obligation,
    reconcile_team_payment_obligation,
    transfer_individual_payment_obligation,
)
from .models import (
    Attendance,
    ParticipantSubstitution,
    Registration,
    Team,
    TeamMembership,
    TeamMembershipSubstitution,
    TeamMembershipAddition,
)
from .serializers import (
    AttendanceWriteSerializer,
    ParticipantSubstitutionCreateSerializer,
    RegistrationAdmitSerializer,
    RegistrationReviewSerializer,
    RegistrationSerializer,
    TeamCreateSerializer,
    TeamInviteSerializer,
    TeamMemberChangeSerializer,
    TeamMemberSubstitutionSerializer,
    TeamMembershipSerializer,
    TeamReviewSerializer,
    TeamSerializer,
)


def is_platform_admin(user):
    return (
        user.is_authenticated
        and user.is_active
        and user.role in [User.Role.SUPER_ADMIN, User.Role.ADMIN]
    )


def event_registration_is_open(event, now=None):
    now = now or timezone.now()
    return (
        event.status == Event.Status.PUBLISHED
        and event.registration_opens_at <= now <= event.registration_closes_at
    )


def verified_payment_exists_for_registration(registration):
    """Accept verified individual payment or the verified payment for an approved team."""
    payment = Payment.objects.filter(registration=registration).first()
    if payment:
        return payment.status == Payment.Status.VERIFIED

    team_membership = TeamMembership.objects.filter(
        team__event_id=registration.event_id,
        team__status=Team.Status.APPROVED,
        student_id=registration.student_id,
        status=TeamMembership.Status.ACCEPTED,
    ).first()
    if team_membership:
        team_payment = Payment.objects.filter(team=team_membership.team).first()
        if team_payment:
            return team_payment.status == Payment.Status.VERIFIED

    return not EventPaymentConfig.objects.filter(
        event_id=registration.event_id, is_paid=True
    ).exists()


def verified_payment_exists_for_team(team):
    """Free events need no payment; existing team obligations require verification."""
    payment = Payment.objects.filter(team=team).first()
    if payment:
        return payment.status == Payment.Status.VERIFIED
    return not EventPaymentConfig.objects.filter(
        event_id=team.event_id, is_paid=True
    ).exists()


class RegistrationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Registration.objects.none()
    """View registrations and manage review, attendance, substitution, and cancellation."""

    serializer_class = RegistrationSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def is_admin(self):
        return is_platform_admin(self.request.user)

    def get_queryset(self):
        queryset = Registration.objects.select_related(
            "event", "student", "reviewed_by", "attendance", "attendance__marked_by"
        )
        if not self.is_admin():
            queryset = queryset.filter(student=self.request.user)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Registration.Status.values:
                raise ValidationError({"status": "Invalid registration status."})
            queryset = queryset.filter(status=status_filter)

        event_filter = self.request.query_params.get("event")
        if event_filter:
            event_lookup = {"event__slug": event_filter}
            try:
                event_lookup = {"event_id": UUID(event_filter)}
            except (ValueError, TypeError, AttributeError):
                pass
            queryset = queryset.filter(**event_lookup)

        submitted_after = self.request.query_params.get("submitted_after")
        submitted_before = self.request.query_params.get("submitted_before")
        for parameter, value, lookup in (
            ("submitted_after", submitted_after, "submitted_at__gte"),
            ("submitted_before", submitted_before, "submitted_at__lte"),
        ):
            if value:
                parsed = parse_datetime(value)
                if parsed is None:
                    raise ValidationError({parameter: "Use a valid ISO 8601 date-time."})
                queryset = queryset.filter(**{lookup: parsed})

        return queryset

    @action(detail=False, methods=["get"])
    def me(self, request):
        registrations = self.get_queryset().filter(student=request.user)
        page = self.paginate_queryset(registrations)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)
        return Response(self.get_serializer(registrations, many=True).data)

    @action(detail=True, methods=["post"])
    def substitute(self, request, pk=None):
        if not self.is_admin():
            return Response({"detail": "Only administrators can substitute participants."}, status=403)
        serializer = ParticipantSubstitutionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        replacement_student = serializer.validated_data["student_id"]
        reason = serializer.validated_data["reason"]
        initial = get_object_or_404(Registration, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            original = get_object_or_404(
                Registration.objects.select_for_update().select_related("student"),
                pk=pk, event=event,
            )
            if original.status not in [
                Registration.Status.PENDING, Registration.Status.APPROVED,
                Registration.Status.WAITLISTED,
            ]:
                return Response({"detail": "Only pending, approved, or waitlisted registrations can be replaced."}, status=400)
            if original.student_id == replacement_student.pk:
                return Response({"detail": "A participant cannot replace themselves."}, status=400)
            existing_payment = Payment.objects.filter(registration=original).first()
            if existing_payment and existing_payment.status in [
                Payment.Status.REFUND_PENDING, Payment.Status.REFUNDED
            ]:
                return Response({
                    "detail": "A registration with a pending or completed refund cannot be substituted automatically."
                }, status=409)
            if Registration.objects.filter(event=event, student=replacement_student).exists():
                return Response({"detail": "The substitute already has a registration for this event."}, status=409)
            if TeamMembership.objects.filter(
                team__event=event, student=replacement_student,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response({"detail": "The substitute already belongs to a team for this event."}, status=409)
            try:
                with transaction.atomic():
                    replacement = Registration.objects.create(
                        event=event, student=replacement_student, answers=original.answers,
                        status=original.status, reviewed_by=original.reviewed_by,
                        reviewed_at=original.reviewed_at,
                        review_notes=f"Substituted for {original.student.email}. Reason: {reason}",
                    )
            except IntegrityError:
                return Response({"detail": "The substitute already has a registration for this event."}, status=409)
            transfer_individual_payment_obligation(
                original, replacement, actor=request.user, reason=reason
            )
            replacement_payment = Payment.objects.filter(registration=replacement).first()
            if (
                not replacement_payment
                and EventPaymentConfig.objects.filter(event=event, is_paid=True).exists()
            ):
                replacement_payment = create_individual_payment_obligation(
                    replacement, actor=request.user
                )
            if (
                original.status == Registration.Status.APPROVED
                and replacement_payment
                and replacement_payment.status != Payment.Status.VERIFIED
            ):
                replacement.status = Registration.Status.PENDING
                replacement.reviewed_by = None
                replacement.reviewed_at = None
                replacement.review_notes = (
                    f"Substituted for {original.student.email}; awaiting payment verification. "
                    f"Reason: {reason}"
                )
                replacement.save(update_fields=[
                    "status", "reviewed_by", "reviewed_at", "review_notes"
                ])
            original.status = Registration.Status.REPLACED
            original.review_notes = f"{original.review_notes}\nReplaced by an administrator: {reason}".strip()
            original.save(update_fields=["status", "review_notes"])
            substitution = ParticipantSubstitution.objects.create(
                event=event, original_registration=original,
                replacement_registration=replacement, changed_by=request.user, reason=reason,
            )
        queue_registration_status(original)
        queue_registration_status(replacement)
        return Response({
            "id": str(substitution.pk), "event": str(event.pk), "reason": substitution.reason,
            "changed_by": request.user.email, "created_at": substitution.created_at,
            "original_registration": RegistrationSerializer(original).data,
            "replacement_registration": RegistrationSerializer(replacement).data,
        }, status=201)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        if not self.is_admin():
            return Response({"detail": "Only administrators can review registrations."}, status=403)
        serializer = RegistrationReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        initial = get_object_or_404(Registration, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(Registration.objects.select_for_update(), pk=pk)
            if registration.status != Registration.Status.PENDING:
                return Response({"detail": "Only pending registrations can be reviewed."}, status=400)
            new_status = serializer.validated_data["status"]
            if new_status == Registration.Status.APPROVED:
                if not verified_payment_exists_for_registration(registration):
                    return Response({
                        "detail": "Payment must be verified by Accounts before this registration can be approved."
                    }, status=409)
                count = Registration.objects.filter(event=event, status=Registration.Status.APPROVED).count()
                if event.capacity is not None and count >= event.capacity:
                    return Response({"detail": "Cannot approve this registration: event capacity has already been reached."}, status=409)
            registration.status = new_status
            registration.review_notes = serializer.validated_data.get("review_notes", "")
            registration.reviewed_by = request.user
            registration.reviewed_at = timezone.now()
            registration.save(update_fields=["status", "review_notes", "reviewed_by", "reviewed_at"])
        registration = self.get_queryset().get(pk=registration.pk)
        queue_registration_status(registration)
        return Response(RegistrationSerializer(registration).data)

    @action(detail=True, methods=["post"])
    def admit(self, request, pk=None):
        if not self.is_admin():
            return Response({"detail": "Only administrators can admit waitlisted students."}, status=403)
        serializer = RegistrationAdmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        initial = get_object_or_404(Registration, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(Registration.objects.select_for_update(), pk=pk)
            if registration.status != Registration.Status.WAITLISTED:
                return Response({"detail": "Only waitlisted registrations can be admitted."}, status=400)
            if EventPaymentConfig.objects.filter(event=event, is_paid=True).exists():
                create_individual_payment_obligation(registration, actor=request.user)
            if not verified_payment_exists_for_registration(registration):
                return Response({
                    "detail": "A payment obligation has been created or is awaiting verification. Accounts must verify payment before this registration can be admitted."
                }, status=409)
            count = Registration.objects.filter(event=event, status=Registration.Status.APPROVED).count()
            if event.capacity is not None and count >= event.capacity:
                return Response({"detail": "Cannot admit this student: event capacity has been reached."}, status=409)
            registration.status = Registration.Status.APPROVED
            registration.reviewed_by = request.user
            registration.reviewed_at = timezone.now()
            registration.review_notes = serializer.validated_data["review_notes"]
            registration.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes"])
        registration = self.get_queryset().get(pk=registration.pk)
        queue_registration_status(registration)
        return Response(RegistrationSerializer(registration).data)

    @action(detail=True, methods=["post"])
    def attendance(self, request, pk=None):
        if not self.is_admin():
            return Response({"detail": "Only administrators can mark attendance."}, status=403)
        serializer = AttendanceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        registration = self.get_object()
        if registration.status != Registration.Status.APPROVED:
            return Response({"detail": "Attendance can only be marked for approved registrations."}, status=400)
        attendance, created = Attendance.objects.update_or_create(
            registration=registration,
            defaults={
                "status": serializer.validated_data["status"],
                "notes": serializer.validated_data.get("notes", ""),
                "marked_by": request.user,
            },
        )
        registration = self.get_queryset().get(pk=registration.pk)
        return Response(RegistrationSerializer(registration).data, status=201 if created else 200)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        if self.is_admin():
            return Response({"detail": "Administrators cannot cancel registrations through this endpoint."}, status=403)
        initial = self.get_object()
        with transaction.atomic():
            Event.objects.select_for_update().get(pk=initial.event_id)
            registration = get_object_or_404(
                Registration.objects.select_for_update(), pk=initial.pk, student=request.user,
            )
            if registration.status not in [
                Registration.Status.PENDING, Registration.Status.APPROVED,
                Registration.Status.WAITLISTED,
            ]:
                return Response({"detail": "This registration cannot be cancelled."}, status=400)
            registration.status = Registration.Status.CANCELLED
            registration.save(update_fields=["status"])
        registration = self.get_queryset().get(pk=registration.pk)
        queue_registration_status(registration)
        return Response(RegistrationSerializer(registration).data)


class TeamViewSet(viewsets.ModelViewSet):
    """Student team creation, invitations and admin team approval."""

    queryset = Team.objects.none()

    serializer_class = TeamSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = Team.objects.select_related("event", "leader", "reviewed_by").prefetch_related(
            "memberships", "memberships__student"
        )
        if not is_platform_admin(self.request.user):
            queryset = queryset.filter(
                memberships__student=self.request.user,
                memberships__status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).distinct()

        status_filter = self.request.query_params.get("status")
        if status_filter:
            if status_filter not in Team.Status.values:
                raise ValidationError({"status": "Invalid team status."})
            queryset = queryset.filter(status=status_filter)

        event_filter = self.request.query_params.get("event")
        if event_filter:
            event_lookup = {"event__slug": event_filter}
            try:
                event_lookup = {"event_id": UUID(event_filter)}
            except (ValueError, TypeError, AttributeError):
                pass
            queryset = queryset.filter(**event_lookup)

        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(name__icontains=search)

        return queryset

    def create(self, request, *args, **kwargs):
        if request.user.role != User.Role.STUDENT:
            return Response({"detail": "Only students can create teams."}, status=403)
        serializer = TeamCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        requested_event = serializer.validated_data["event"]
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=requested_event.pk)
            if not event.team_registration_enabled:
                return Response({"detail": "Team registration is not enabled for this event."}, status=400)
            if not event_registration_is_open(event):
                return Response({"detail": "Team registration is not currently open."}, status=400)
            if Registration.objects.filter(event=event, student=request.user).exists():
                return Response({"detail": "You already have an individual registration for this event."}, status=409)
            if TeamMembership.objects.filter(
                team__event=event, student=request.user,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response({"detail": "You already belong to a team for this event."}, status=409)
            team = Team.objects.create(event=event, name=serializer.validated_data["name"], leader=request.user)
            TeamMembership.objects.create(
                team=team, student=request.user, role=TeamMembership.Role.LEADER,
                status=TeamMembership.Status.ACCEPTED, invited_by=request.user,
                responded_at=timezone.now(),
            )
        return Response(TeamSerializer(team).data, status=201)

    @action(detail=True, methods=["post"])
    def invite(self, request, pk=None):
        if request.user.role != User.Role.STUDENT:
            return Response({"detail": "Only students can invite team members."}, status=403)
        serializer = TeamInviteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitee = serializer.validated_data["email"]
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk, leader=request.user)
            if team.status != Team.Status.DRAFT:
                return Response({"detail": "Members can only be invited while the team is a draft."}, status=400)
            if not event.team_registration_enabled or not event_registration_is_open(event):
                return Response({"detail": "Team registration is not currently open."}, status=400)
            if invitee.pk == request.user.pk:
                return Response({"detail": "The team leader is already a member."}, status=400)
            if Registration.objects.filter(event=event, student=invitee).exists():
                return Response({"detail": "This student already has an individual registration for the event."}, status=409)
            if TeamMembership.objects.filter(
                team__event=event, student=invitee,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response({"detail": "This student already belongs to or has an invitation for a team in this event."}, status=409)
            reserved = team.memberships.filter(
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED]
            ).count()
            if reserved >= event.max_team_size:
                return Response({"detail": "The team has reached its maximum size, including pending invitations."}, status=409)
            try:
                membership = TeamMembership.objects.create(
                    team=team, student=invitee, role=TeamMembership.Role.MEMBER,
                    status=TeamMembership.Status.INVITED, invited_by=request.user,
                )
            except IntegrityError:
                return Response({"detail": "This student has already been invited."}, status=409)
        queue_team_invitation(membership)
        return Response(TeamMembershipSerializer(membership).data, status=201)


    @action(detail=True, methods=["post"])
    def substitute_member(self, request, pk=None):
        """Replace an accepted team member without consuming another team/event slot."""
        if not is_platform_admin(request.user):
            return Response({"detail": "Only administrators can substitute team members."}, status=403)
        serializer = TeamMemberSubstitutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        replacement_student = serializer.validated_data["student_id"]
        reason = serializer.validated_data["reason"]
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk)
            if team.status not in [Team.Status.PENDING, Team.Status.APPROVED]:
                return Response({"detail": "Only pending or approved teams can have members substituted."}, status=400)
            original = get_object_or_404(
                TeamMembership.objects.select_for_update().select_related("student"),
                pk=serializer.validated_data["original_membership_id"],
                team=team, status=TeamMembership.Status.ACCEPTED,
            )
            if original.student_id == replacement_student.pk:
                return Response({"detail": "A member cannot replace themselves."}, status=400)
            if TeamMembership.objects.filter(
                team__event=event, student=replacement_student,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists() or Registration.objects.filter(event=event, student=replacement_student).exists():
                return Response({"detail": "The substitute already has an active team membership or registration for this event."}, status=409)
            replacement = TeamMembership.objects.create(
                team=team, student=replacement_student, role=TeamMembership.Role.MEMBER,
                status=TeamMembership.Status.ACCEPTED, invited_by=request.user,
                responded_at=timezone.now(),
            )
            original.status = TeamMembership.Status.REPLACED
            original.save(update_fields=["status", "updated_at"])
            audit = TeamMembershipSubstitution.objects.create(
                event=event, team=team, original_membership=original,
                replacement_membership=replacement, changed_by=request.user, reason=reason,
            )
            reconcile_team_payment_obligation(
                team, actor=request.user, reason=f"Team member substituted: {reason}"
            )
            if team.status == Team.Status.APPROVED:
                original_registration = get_object_or_404(
                    Registration.objects.select_for_update(), event=event, student=original.student,
                    status=Registration.Status.APPROVED,
                )
                payment_verified = verified_payment_exists_for_team(team)
                replacement_registration = Registration.objects.create(
                    event=event,
                    student=replacement_student,
                    status=(
                        Registration.Status.APPROVED
                        if payment_verified else Registration.Status.PENDING
                    ),
                    reviewed_by=request.user if payment_verified else None,
                    reviewed_at=timezone.now() if payment_verified else None,
                    review_notes=(
                        f"Team substitution for {original.student.email}. Reason: {reason}"
                        if payment_verified
                        else f"Team substitution for {original.student.email}; awaiting payment verification. Reason: {reason}"
                    ),
                )
                original_registration.status = Registration.Status.REPLACED
                original_registration.review_notes = (
                    f"{original_registration.review_notes}\nTeam member replaced: {reason}"
                ).strip()
                original_registration.save(update_fields=["status", "review_notes"])
        return Response({
            "id": str(audit.pk), "team": str(team.pk), "reason": reason,
            "changed_by": request.user.email, "created_at": audit.created_at,
            "original_membership": TeamMembershipSerializer(original).data,
            "replacement_membership": TeamMembershipSerializer(replacement).data,
        }, status=201)

    @action(detail=True, methods=["post"])
    def add_member(self, request, pk=None):
        """Add an extra accepted participant, consuming a new team/event slot."""
        if not is_platform_admin(request.user):
            return Response({"detail": "Only administrators can add team members."}, status=403)
        serializer = TeamMemberChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student = serializer.validated_data["student_id"]
        reason = serializer.validated_data["reason"]
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk)
            if team.status not in [Team.Status.DRAFT, Team.Status.PENDING, Team.Status.APPROVED]:
                return Response({"detail": "Members cannot be added to a rejected team."}, status=400)
            if not event.team_registration_enabled:
                return Response({"detail": "Team registration is disabled for this event."}, status=400)
            occupied = team.memberships.filter(
                status__in=[TeamMembership.Status.ACCEPTED, TeamMembership.Status.INVITED]
            ).count()
            if occupied >= event.max_team_size:
                return Response({"detail": "Adding this member would exceed the maximum team size."}, status=409)
            if Registration.objects.filter(event=event, student=student).exists() or TeamMembership.objects.filter(
                team__event=event, student=student,
                status__in=[TeamMembership.Status.INVITED, TeamMembership.Status.ACCEPTED],
            ).exists():
                return Response({"detail": "This student already has a registration or team membership for this event."}, status=409)
            if team.status == Team.Status.APPROVED:
                confirmed = Registration.objects.filter(
                    event=event, status=Registration.Status.APPROVED
                ).count()
                if event.capacity is not None and confirmed >= event.capacity:
                    return Response({"detail": "Adding this member would exceed event capacity."}, status=409)
            membership = TeamMembership.objects.create(
                team=team, student=student, role=TeamMembership.Role.MEMBER,
                status=TeamMembership.Status.ACCEPTED, invited_by=request.user,
                responded_at=timezone.now(),
            )
            TeamMembershipAddition.objects.create(
                event=event, team=team, membership=membership,
                added_by=request.user, reason=reason,
            )
            reconcile_team_payment_obligation(
                team, actor=request.user, reason=f"Team member added: {reason}"
            )
            if team.status == Team.Status.APPROVED:
                payment_verified = verified_payment_exists_for_team(team)
                Registration.objects.create(
                    event=event,
                    student=student,
                    status=(
                        Registration.Status.APPROVED
                        if payment_verified else Registration.Status.PENDING
                    ),
                    reviewed_by=request.user if payment_verified else None,
                    reviewed_at=timezone.now() if payment_verified else None,
                    review_notes=(
                        f"Admin-added to team {team.name}. Reason: {reason}"
                        if payment_verified
                        else f"Added to approved team {team.name}; awaiting payment verification. Reason: {reason}"
                    ),
                )
        return Response(TeamMembershipSerializer(membership).data, status=201)

    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        decision = request.data.get("decision")
        if decision not in ["ACCEPT", "DECLINE"]:
            return Response({"decision": "Use ACCEPT or DECLINE."}, status=400)
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk)
            membership = get_object_or_404(
                TeamMembership.objects.select_for_update(),
                team=team, student=request.user, status=TeamMembership.Status.INVITED,
            )
            if team.status != Team.Status.DRAFT:
                return Response({"detail": "This team is no longer accepting invitation responses."}, status=400)
            if decision == "ACCEPT":
                if Registration.objects.filter(event=event, student=request.user).exists():
                    return Response({"detail": "You already have an individual registration for this event."}, status=409)
                if TeamMembership.objects.filter(
                    team__event=event, student=request.user,
                    status=TeamMembership.Status.ACCEPTED,
                ).exclude(pk=membership.pk).exists():
                    return Response({"detail": "You already belong to another team in this event."}, status=409)
                membership.status = TeamMembership.Status.ACCEPTED
            else:
                membership.status = TeamMembership.Status.DECLINED
            membership.responded_at = timezone.now()
            membership.save(update_fields=["status", "responded_at", "updated_at"])
            enqueue_email(
                team.leader.email,
                f"Team invitation {decision.lower()}: {team.name}",
                f"{membership.student.get_full_name() or membership.student.email} {decision.lower()}ed the invitation to {team.name}.",
                dedupe_key=f"team-invitation-response:{membership.pk}:{decision}",
            )
        return Response(TeamMembershipSerializer(membership).data)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk, leader=request.user)
            if team.status != Team.Status.DRAFT:
                return Response({"detail": "Only draft teams can be submitted."}, status=400)
            if not event.team_registration_enabled:
                return Response({"detail": "Team registration is not enabled for this event."}, status=400)
            if not event_registration_is_open(event):
                return Response({"detail": "Team registration is closed."}, status=400)
            accepted = team.memberships.filter(status=TeamMembership.Status.ACCEPTED).count()
            if accepted < event.min_team_size:
                return Response({"detail": f"At least {event.min_team_size} accepted members are required."}, status=400)
            if accepted > event.max_team_size:
                return Response({"detail": "Team exceeds the configured maximum size."}, status=400)
            team.status = Team.Status.PENDING
            team.submitted_at = timezone.now()
            team.save(update_fields=["status", "submitted_at", "updated_at"])
            create_team_payment_obligation(team, actor=request.user)
        return Response(TeamSerializer(team).data)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        if not is_platform_admin(request.user):
            return Response({"detail": "Only administrators can review teams."}, status=403)
        serializer = TeamReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        initial = get_object_or_404(Team, pk=pk)
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=initial.event_id)
            team = get_object_or_404(Team.objects.select_for_update(), pk=pk)
            if team.status != Team.Status.PENDING:
                return Response({"detail": "Only pending teams can be reviewed."}, status=400)
            new_status = serializer.validated_data["status"]
            accepted_members = list(
                team.memberships.select_for_update().filter(status=TeamMembership.Status.ACCEPTED)
                .select_related("student")
            )
            if new_status == Team.Status.APPROVED:
                if not verified_payment_exists_for_team(team):
                    return Response({
                        "detail": "Team payment must be verified by Accounts before the team can be approved."
                    }, status=409)
                if not event.team_registration_enabled:
                    return Response({"detail": "Team registration is disabled for this event."}, status=400)
                if len(accepted_members) < event.min_team_size or len(accepted_members) > event.max_team_size:
                    return Response({"detail": "Team membership no longer satisfies the configured size limits."}, status=409)
                student_ids = [m.student_id for m in accepted_members]
                if len(student_ids) != len(set(student_ids)):
                    return Response({"detail": "Team contains duplicate members."}, status=409)
                conflict = Registration.objects.filter(event=event, student_id__in=student_ids).exists()
                other_team = TeamMembership.objects.filter(
                    team__event=event, student_id__in=student_ids,
                    status=TeamMembership.Status.ACCEPTED,
                ).exclude(team=team).exists()
                if conflict or other_team:
                    return Response({"detail": "A team member already has an individual registration or belongs to another team."}, status=409)
                confirmed_count = Registration.objects.filter(
                    event=event, status=Registration.Status.APPROVED
                ).count()
                if event.capacity is not None and confirmed_count + len(accepted_members) > event.capacity:
                    return Response({"detail": "Approving this team would exceed event capacity."}, status=409)
                Registration.objects.bulk_create([
                    Registration(
                        event=event, student=membership.student,
                        status=Registration.Status.APPROVED,
                        reviewed_by=request.user, reviewed_at=timezone.now(),
                        review_notes=f"Approved as a member of team: {team.name}",
                    )
                    for membership in accepted_members
                ])
                team.memberships.filter(status=TeamMembership.Status.INVITED).update(
                    status=TeamMembership.Status.DECLINED, responded_at=timezone.now()
                )
            if new_status == Team.Status.REJECTED:
                team.memberships.filter(status=TeamMembership.Status.INVITED).update(
                    status=TeamMembership.Status.DECLINED, responded_at=timezone.now()
                )
            team.status = new_status
            team.reviewed_by = request.user
            team.reviewed_at = timezone.now()
            team.review_notes = serializer.validated_data.get("review_notes", "")
            team.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes", "updated_at"])
        team = Team.objects.select_related("event").get(pk=team.pk)
        queue_team_status(team)
        return Response(TeamSerializer(team).data)
