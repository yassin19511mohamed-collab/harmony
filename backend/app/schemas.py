"""Pydantic request models and explicit serializers.

Serializers are intentionally explicit: every field that leaves the API is
listed by hand, which makes accidental private-field exposure visible in code
review.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StrictBool, field_validator

from .languages import DEFAULT_LANGUAGE, LANGUAGE_CODES

SUPPORTED_LANGUAGES = LANGUAGE_CODES


def _known_language(value: str) -> str:
    if value not in LANGUAGE_CODES:
        raise ValueError("Unsupported language")
    return value


Language = Annotated[str, AfterValidator(_known_language)]


class BootstrapRequest(BaseModel):
    couple_name: str = Field(min_length=1, max_length=120)
    partner_a_name: str = Field(min_length=1, max_length=80)
    partner_b_name: str = Field(min_length=1, max_length=80)
    partner_a_language: Language = DEFAULT_LANGUAGE
    partner_b_language: Language = DEFAULT_LANGUAGE


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    language: Language | None = None
    pin: str | None = Field(default=None, min_length=4, max_length=32)
    clear_pin: bool = False


class UnlockRequest(BaseModel):
    pin: str = ""


class PinSetupRequest(BaseModel):
    """First PIN for a profile that has none (audit finding H-1)."""

    pin: str = Field(min_length=4, max_length=32)


class TokenResponse(BaseModel):
    token: str
    # Private access needs a PIN. A profile without one only receives the
    # ordinary token and is told why (audit finding H-1).
    private_token: str | None = None
    pin_required: bool = False
    profile: dict


EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s.]+(\.[^@\s.]+)+$")
MIN_PASSWORD_LENGTH = 10


def normalize_email(value: str) -> str:
    """Lower-case and trim an address, and reject anything that is not one.

    Deliberately a shape check, not RFC 5322 theatre: the address is not
    verified until a mailer exists, and over-strict rules reject real people.
    """
    email = value.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.match(email):
        raise ValueError("Enter a valid email address")
    return email


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)
    language: Language = DEFAULT_LANGUAGE
    # Only used when this is the first profile of a new couple.
    couple_name: str | None = Field(default=None, min_length=1, max_length=120)
    invite_token: str | None = Field(default=None, min_length=8, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        try:
            return normalize_email(value)
        except ValueError:
            # Do not tell an attacker that the address is malformed before the
            # password is even checked; the login will simply fail.
            return value.strip().lower()


class AccountUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    language: Language | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)


class PasswordConfirm(BaseModel):
    """Re-authentication for destructive actions."""

    password: str = Field(max_length=128)


class RoomCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    icon: str = Field(default="chat", max_length=32)


class RoomUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    icon: str | None = Field(default=None, max_length=32)
    archived: bool | None = None


class OnboardingAnswerIn(BaseModel):
    topic_key: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=4000)
    share_with_partner: bool = False

    @field_validator("topic_key")
    @classmethod
    def _known_topic(cls, value: str) -> str:
        from .topics import TOPIC_INDEX

        if value not in TOPIC_INDEX:
            raise ValueError(f"Unknown topic: {value}")
        return value


class OnboardingIn(BaseModel):
    answers: list[OnboardingAnswerIn] = Field(default_factory=list)
    not_sure: bool = False
    completed: bool = True


class SafetyCheckIn(BaseModel):
    answers: dict[str, bool] = Field(default_factory=dict)
    session_id: int | None = None


class SessionCreate(BaseModel):
    room_id: int
    transcript_consent: bool = False


class ConsentIn(BaseModel):
    # StrictBool on purpose: a loose ``bool`` turns the string "false" into
    # a truthy value, which would record consent the partner never gave.
    transcript_consent: StrictBool


class AnswerIn(BaseModel):
    question_id: int
    answer_text: str = Field(min_length=1, max_length=8000)


class ComprehensionIn(BaseModel):
    question_id: int
    understood: str = Field(min_length=1, max_length=4000)


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    room_id: int | None = None
    scope: Literal["private", "shared"] = "private"


class MemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=4000)
    archived: bool | None = None


class AgreementCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class AgreementUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    status: Literal["active", "done"] | None = None


# --------------------------------------------------------------------------- #
# Serializers
# --------------------------------------------------------------------------- #
def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def profile_out(profile) -> dict:
    return {
        "id": profile.id,
        "couple_id": profile.couple_id,
        "display_name": profile.display_name,
        "language": profile.language,
        "avatar_color": profile.avatar_color,
        "pin_enabled": profile.pin_enabled,
        "last_active_at": iso(profile.last_active_at),
    }


def room_out(room) -> dict:
    return {
        "id": room.id,
        "couple_id": room.couple_id,
        "title": room.title,
        "description": room.description,
        "icon": room.icon,
        "archived": room.archived,
        "created_at": iso(room.created_at),
        "updated_at": iso(room.updated_at),
    }


def question_out(question, *, reveal_answer: bool) -> dict:
    payload = {
        "id": question.id,
        "session_id": question.session_id,
        "profile_id": question.profile_id,
        "order_index": question.order_index,
        "kind": question.kind,
        "text": question.text,
        "status": question.status,
    }
    if reveal_answer:
        payload["answer_text"] = question.answer_text
        payload["answered_at"] = iso(question.answered_at)
    return payload


def session_out(session, *, questions: list | None = None, reveal_answers_for: int | None = None):
    payload = {
        "id": session.id,
        "couple_id": session.couple_id,
        "room_id": session.room_id,
        "status": session.status,
        "stage": session.stage,
        "first_speaker_id": session.first_speaker_id,
        "second_speaker_id": session.second_speaker_id,
        "transcript_consent": session.transcript_consent,
        "ended_early": session.ended_early,
        "started_at": iso(session.created_at),
        "completed_at": iso(session.completed_at),
    }
    if questions is not None:
        payload["questions"] = [
            question_out(q, reveal_answer=q.profile_id == reveal_answers_for) for q in questions
        ]
    return payload


def report_out(report, payload: dict | None = None) -> dict:
    """Serialise a report. ``payload`` lets the caller pass a consent-checked body."""
    body = dict(report.payload or {}) if payload is None else dict(payload)
    return {
        "id": report.id,
        "session_id": report.session_id,
        "room_id": report.room_id,
        "generated_by": report.generated_by,
        "created_at": iso(report.created_at),
        **body,
    }


def memory_out(memory, viewer_id: int) -> dict:
    approvals = memory.approvals or []
    return {
        "id": memory.id,
        "room_id": memory.room_id,
        "scope": memory.scope,
        "status": memory.status,
        "source": memory.source,
        "content": memory.content,
        "archived": memory.archived,
        "created_at": iso(memory.created_at),
        "updated_at": iso(memory.updated_at),
        "is_mine": memory.owner_profile_id == viewer_id,
        "approvals": approvals,
        # Viewer-relative: this is the memory the viewer still has to decide on.
        "awaiting_my_approval": memory.scope == "shared" and viewer_id not in approvals,
    }


def agreement_out(agreement) -> dict:
    return {
        "id": agreement.id,
        "room_id": agreement.room_id,
        "text": agreement.text,
        "status": agreement.status,
        "created_at": iso(agreement.created_at),
    }
