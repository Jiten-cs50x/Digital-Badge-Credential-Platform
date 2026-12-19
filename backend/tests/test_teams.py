from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User
from events.models import Event
from registrations.models import Registration, Team, TeamMembership


class TeamRegistrationApiTests(APITestCase):
    def setUp(self):
        now = timezone.now()
        self.admin = User.objects.create_user(
            email="team-admin@example.com", password="testpass123", role=User.Role.ADMIN
        )
        self.leader = User.objects.create_user(
            email="leader@example.com", password="testpass123", role=User.Role.STUDENT
        )
        self.member = User.objects.create_user(
            email="member@example.com", password="testpass123", role=User.Role.STUDENT
        )
        self.third = User.objects.create_user(
            email="third@example.com", password="testpass123", role=User.Role.STUDENT
        )
        self.event = Event.objects.create(
            title="Team Hackathon",
            description="Team API tests",
            venue="Campus",
            starts_at=now + timedelta(days=5),
            ends_at=now + timedelta(days=5, hours=4),
            registration_opens_at=now - timedelta(days=1),
            registration_closes_at=now + timedelta(days=3),
            capacity=10,
            team_registration_enabled=True,
            min_team_size=2,
            max_team_size=3,
            status=Event.Status.PUBLISHED,
            created_by=self.admin,
        )

    def create_team(self):
        self.client.force_authenticate(self.leader)
        response = self.client.post(
            reverse("team-list"),
            {"event": str(self.event.pk), "name": "Debuggers"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return Team.objects.get(pk=response.data["id"])

    def invite(self, team, user):
        return self.client.post(
            reverse("team-invite", kwargs={"pk": team.pk}),
            {"email": user.email},
            format="json",
        )

    def test_student_can_create_team_and_becomes_accepted_leader(self):
        team = self.create_team()
        membership = TeamMembership.objects.get(team=team, student=self.leader)
        self.assertEqual(membership.role, TeamMembership.Role.LEADER)
        self.assertEqual(membership.status, TeamMembership.Status.ACCEPTED)

    def test_team_creation_rejected_when_event_disables_teams(self):
        self.event.team_registration_enabled = False
        self.event.save(update_fields=["team_registration_enabled"])
        self.client.force_authenticate(self.leader)
        response = self.client.post(
            reverse("team-list"),
            {"event": str(self.event.pk), "name": "No Teams"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_leader_can_invite_existing_student_by_email_and_member_can_accept(self):
        team = self.create_team()
        response = self.invite(team, self.member)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.client.force_authenticate(self.member)
        response = self.client.post(
            reverse("team-respond", kwargs={"pk": team.pk}),
            {"decision": "ACCEPT"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], TeamMembership.Status.ACCEPTED)

    def test_invitation_can_be_declined(self):
        team = self.create_team()
        self.invite(team, self.member)
        self.client.force_authenticate(self.member)
        response = self.client.post(
            reverse("team-respond", kwargs={"pk": team.pk}),
            {"decision": "DECLINE"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], TeamMembership.Status.DECLINED)

    def test_team_cannot_exceed_maximum_including_pending_invitations(self):
        team = self.create_team()
        self.assertEqual(self.invite(team, self.member).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.invite(team, self.third).status_code, status.HTTP_201_CREATED)
        extra = User.objects.create_user(
            email="extra@example.com", password="testpass123", role=User.Role.STUDENT
        )
        response = self.invite(team, extra)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_student_cannot_join_team_if_individually_registered(self):
        Registration.objects.create(
            event=self.event, student=self.member, status=Registration.Status.PENDING
        )
        team = self.create_team()
        response = self.invite(team, self.member)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)

    def test_team_submission_requires_minimum_accepted_members(self):
        team = self.create_team()
        self.client.force_authenticate(self.leader)
        response = self.client.post(reverse("team-submit", kwargs={"pk": team.pk}), {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Team.objects.get(pk=team.pk).status, Team.Status.DRAFT)

    def test_admin_approval_creates_individual_approved_registrations(self):
        team = self.create_team()
        self.invite(team, self.member)
        self.client.force_authenticate(self.member)
        accepted = self.client.post(
            reverse("team-respond", kwargs={"pk": team.pk}),
            {"decision": "ACCEPT"},
            format="json",
        )
        self.assertEqual(accepted.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(self.leader)
        submitted = self.client.post(
            reverse("team-submit", kwargs={"pk": team.pk}), {}, format="json"
        )
        self.assertEqual(submitted.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(self.admin)
        reviewed = self.client.post(
            reverse("team-review", kwargs={"pk": team.pk}),
            {"status": Team.Status.APPROVED, "review_notes": "Approved."},
            format="json",
        )
        self.assertEqual(reviewed.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Registration.objects.filter(
                event=self.event, status=Registration.Status.APPROVED
            ).count(),
            2,
        )
        self.assertEqual(Team.objects.get(pk=team.pk).status, Team.Status.APPROVED)

    def test_team_approval_cannot_exceed_event_capacity(self):
        self.event.capacity = 1
        self.event.save(update_fields=["capacity"])
        team = self.create_team()
        self.invite(team, self.member)
        self.client.force_authenticate(self.member)
        self.client.post(
            reverse("team-respond", kwargs={"pk": team.pk}),
            {"decision": "ACCEPT"},
            format="json",
        )
        self.client.force_authenticate(self.leader)
        self.client.post(reverse("team-submit", kwargs={"pk": team.pk}), {}, format="json")
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse("team-review", kwargs={"pk": team.pk}),
            {"status": Team.Status.APPROVED},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertFalse(
            Registration.objects.filter(event=self.event, status=Registration.Status.APPROVED).exists()
        )

    def test_non_admin_cannot_approve_team(self):
        team = self.create_team()
        self.client.force_authenticate(self.leader)
        response = self.client.post(
            reverse("team-review", kwargs={"pk": team.pk}),
            {"status": Team.Status.APPROVED},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
