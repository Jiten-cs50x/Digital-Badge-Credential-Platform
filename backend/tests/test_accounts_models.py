
import pytest

from django.contrib.auth import get_user_model

User = get_user_model()


@pytest.mark.django_db
def test_create_user_normalizes_email_and_hashes_password():
    user = User.objects.create_user(
        email="Student@EXAMPLE.COM",
        password="test-password-123",
    )

    assert user.email == "Student@example.com"
    assert user.check_password("test-password-123")
    assert user.role == User.Role.STUDENT
    assert user.username is None


@pytest.mark.django_db
def test_create_user_without_email_raises_error():
    with pytest.raises(ValueError, match="An email address is required."):
        User.objects.create_user(email="", password="test-password")


@pytest.mark.django_db
def test_create_superuser_sets_default_permissions():
    user = User.objects.create_superuser(
        email="superadmin@example.com",
        password="test-password-123",
    )

    assert user.is_staff is True
    assert user.is_superuser is True
    assert user.is_active is True
    assert user.role == User.Role.SUPER_ADMIN
    assert user.check_password("test-password-123")


def test_create_superuser_rejects_is_staff_false():
    with pytest.raises(ValueError, match="Superuser must have is_staff=True."):
        User.objects.create_superuser(
            email="admin@example.com",
            password="test-password",
            is_staff=False,
        )


def test_create_superuser_rejects_is_superuser_false():
    with pytest.raises(ValueError, match="Superuser must have is_superuser=True."):
        User.objects.create_superuser(
            email="admin@example.com",
            password="test-password",
            is_superuser=False,
        )


@pytest.mark.django_db
def test_user_string_representation(student):
    assert str(student) == f"{student.email} ({student.role})"
