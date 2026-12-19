
import pytest
from django.core.exceptions import ValidationError
from datetime import timedelta


@pytest.mark.django_db
def test_event_clean_accepts_valid_dates(event):
    # The existing event fixture has valid dates.
    event.full_clean()


@pytest.mark.django_db
def test_event_end_must_be_after_start(event):
    event.ends_at = event.starts_at

    with pytest.raises(ValidationError) as exc:
        event.full_clean()

    assert "ends_at" in exc.value.message_dict
    assert exc.value.message_dict["ends_at"] == [
        "Event end must be after its start."
    ]


@pytest.mark.django_db
def test_registration_closing_must_be_after_opening(event):
    event.registration_closes_at = event.registration_opens_at

    with pytest.raises(ValidationError) as exc:
        event.full_clean()

    assert "registration_closes_at" in exc.value.message_dict
    assert exc.value.message_dict["registration_closes_at"] == [
        "Registration closing must be after opening."
    ]


@pytest.mark.django_db
def test_registration_must_close_before_event_starts(event):
    event.registration_closes_at = (
        event.starts_at + timedelta(seconds=1)
    )

    with pytest.raises(ValidationError) as exc:
        event.full_clean()

    assert "registration_closes_at" in exc.value.message_dict
    assert exc.value.message_dict["registration_closes_at"] == [
        "Registration must close before the event starts."
    ]


@pytest.mark.django_db
def test_event_string_representation(event):
    assert str(event) == event.title
