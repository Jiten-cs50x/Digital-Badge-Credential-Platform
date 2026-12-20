import pytest
from django.urls import reverse
from rest_framework import status

from accounts.models import User, UserRoleChange

pytestmark = pytest.mark.django_db


def test_admin_can_promote_student_to_admin_and_change_is_audited(api_client, admin, student):
    api_client.force_authenticate(admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": student.pk}),
        {"role": User.Role.ADMIN},
        format="json",
    )

    assert response.status_code == status.HTTP_200_OK
    student.refresh_from_db()
    assert student.role == User.Role.ADMIN
    audit = UserRoleChange.objects.get(target=student)
    assert audit.actor == admin
    assert audit.previous_role == User.Role.STUDENT
    assert audit.new_role == User.Role.ADMIN


def test_admin_can_appoint_accounts_user(api_client, admin, student):
    api_client.force_authenticate(admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": student.pk}),
        {"role": User.Role.ACCOUNTS},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    student.refresh_from_db()
    assert student.role == User.Role.ACCOUNTS


def test_admin_cannot_demote_or_change_existing_admin(api_client, admin, make_user):
    other_admin = make_user("other-admin@example.com", role=User.Role.ADMIN)
    api_client.force_authenticate(admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": other_admin.pk}),
        {"role": User.Role.STUDENT},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_admin_cannot_assign_super_admin_role(api_client, admin, student):
    api_client.force_authenticate(admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": student.pk}),
        {"role": User.Role.SUPER_ADMIN},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_student_cannot_manage_roles(api_client, student, another_student):
    api_client.force_authenticate(student)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": another_student.pk}),
        {"role": User.Role.ADMIN},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_user_cannot_change_own_role(api_client, admin):
    api_client.force_authenticate(admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": admin.pk}),
        {"role": User.Role.ACCOUNTS},
        format="json",
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_super_admin_can_demote_admin(api_client, super_admin, admin):
    api_client.force_authenticate(super_admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": admin.pk}),
        {"role": User.Role.STUDENT},
        format="json",
    )
    assert response.status_code == status.HTTP_200_OK
    admin.refresh_from_db()
    assert admin.role == User.Role.STUDENT


def test_last_active_super_admin_cannot_be_demoted(api_client, super_admin):
    api_client.force_authenticate(super_admin)
    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": super_admin.pk}),
        {"role": User.Role.STUDENT},
        format="json",
    )
    # Self-role changes are rejected before the last-super-admin safeguard.
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_admin_can_search_users_and_view_role_change_audit(api_client, admin, student):
    UserRoleChange.objects.create(
        actor=admin,
        target=student,
        previous_role=User.Role.STUDENT,
        new_role=User.Role.ACCOUNTS,
    )
    api_client.force_authenticate(admin)

    users = api_client.get(reverse("role_management_users"), {"search": "student@"})
    assert users.status_code == status.HTTP_200_OK
    assert users.data["count"] == 1

    audits = api_client.get(reverse("role_change_audit"))
    assert audits.status_code == status.HTTP_200_OK
    assert audits.data["count"] == 1


def test_accounts_role_cannot_manage_platform_roles(api_client, make_user, student):
    accounts_user = make_user("accounts@example.com", role=User.Role.ACCOUNTS)
    api_client.force_authenticate(accounts_user)
    response = api_client.get(reverse("role_management_users"))
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_admin_cannot_promote_unverified_student(api_client, admin, make_user):
    pending = make_user("pending-role@example.com")
    pending.is_email_verified = False
    pending.save(update_fields=["is_email_verified"])
    api_client.force_authenticate(admin)

    response = api_client.post(
        reverse("assign_user_role", kwargs={"user_id": pending.pk}),
        {"role": User.Role.ADMIN},
        format="json",
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    pending.refresh_from_db()
    assert pending.role == User.Role.STUDENT
    assert not UserRoleChange.objects.filter(target=pending).exists()
