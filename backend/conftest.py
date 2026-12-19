from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from events.models import Event
from registrations.models import Registration


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def make_user(db):
    def factory(email, role="STUDENT", password="TestPass123!"):
        return User.objects.create_user(
            email=email,
            password=password,
            role=role,
        )
    return factory


@pytest.fixture
def student(make_user):
    return make_user("student@example.com")


@pytest.fixture
def another_student(make_user):
    return make_user("another@example.com")


@pytest.fixture
def admin(make_user):
    return make_user("admin@example.com", role="ADMIN")


@pytest.fixture
def super_admin(make_user):
    return make_user("superadmin@example.com", role="SUPER_ADMIN")


@pytest.fixture
def event(db, admin):
    now = timezone.now()
    return Event.objects.create(
        title="Automated Test Event",
        description="Event created by pytest.",
        venue="Test Venue",
        starts_at=now + timedelta(days=7),
        ends_at=now + timedelta(days=7, hours=2),
        registration_opens_at=now - timedelta(days=1),
        registration_closes_at=now + timedelta(days=5),
        capacity=2,
        status=Event.Status.PUBLISHED,
        created_by=admin,
    )


@pytest.fixture
def make_registration(db, event):
    def factory(student, status=Registration.Status.PENDING):
        return Registration.objects.create(
            event=event,
            student=student,
            status=status,
            answers={"department": "CSE"},
        )
    return factory


@pytest.fixture
def auth_client(api_client):
    def authenticate(user):
        api_client.force_authenticate(user=user)
        return api_client
    return authenticate
