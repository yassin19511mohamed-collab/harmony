"""Report generation.

Only permitted material reaches the provider: joint-session answers, shared
onboarding topics/notes, approved agreements and approved shared memories.
Private onboarding notes are never passed in, so they cannot leak into a report.
"""

from __future__ import annotations

from sqlalchemy.orm import Session as DbSession

from ..ai import ReportContext, SpeakerContext, get_ai_provider
from ..models import Agreement, Profile, Question, Report, Session, utcnow
from ..topics import topic_label
from .privacy import shared_answers, shared_topic_keys, visible_memories
from .sessions import log_event

INDICATORS = ("improving", "unchanged", "needs_attention")

REQUIRED_LIST_KEYS = (
    "positive_aspects",
    "shared_concerns",
    "possible_misunderstandings",
    "areas_to_improve",
    "practical_suggestions",
    "agreements_next_steps",
    "suggested_activities",
    "uncertainty_notes",
)


def _answers(db: DbSession, session: Session, profile_id: int) -> list[tuple[str, str]]:
    questions = (
        db.query(Question)
        .filter(
            Question.session_id == session.id,
            Question.profile_id == profile_id,
            Question.status == "answered",
        )
        .order_by(Question.order_index)
        .all()
    )
    return [(q.text, q.answer_text) for q in questions]


def _speaker(db: DbSession, profile: Profile) -> SpeakerContext:
    shared = shared_answers(db, profile)
    return SpeakerContext(
        profile_id=profile.id,
        name=profile.display_name,
        language=profile.language,
        own_topics=[answer.topic_key for answer in shared],
        shared_notes=[answer.note for answer in shared if answer.note],
    )


def _previous_indicator(db: DbSession, session: Session) -> str | None:
    previous = (
        db.query(Report)
        .filter(Report.room_id == session.room_id, Report.session_id != session.id)
        .order_by(Report.id.desc())
        .first()
    )
    if not previous:
        return None
    return (previous.payload or {}).get("progress", {}).get("indicator")


def build_report_context(db: DbSession, session: Session) -> ReportContext:
    first = db.get(Profile, session.first_speaker_id) if session.first_speaker_id else None
    second = db.get(Profile, session.second_speaker_id) if session.second_speaker_id else None
    speakers: list[SpeakerContext] = []
    for profile in (first, second):
        if profile is None:
            continue
        context = _speaker(db, profile)
        context.answers = _answers(db, session, profile.id)
        speakers.append(context)

    shared_topics: list[str] = []
    if first and second:
        shared_topics = shared_topic_keys(db, first, second)

    agreements = [
        agreement.text
        for agreement in db.query(Agreement)
        .filter(Agreement.room_id == session.room_id, Agreement.status == "active")
        .order_by(Agreement.id.desc())
        .limit(10)
        .all()
    ]

    memories: list[str] = []
    if first:
        memories = [
            memory.content
            for memory in visible_memories(db, first, room_id=session.room_id)
            if memory.scope == "shared"
        ][:10]

    language = "en"
    if first and second and first.language == second.language:
        language = first.language

    couple = session.room.couple
    return ReportContext(
        couple_name=couple.name,
        room_title=session.room.title,
        language=language,
        speakers=speakers,
        shared_topics=shared_topics,
        agreements=agreements,
        room_memories=memories,
        previous_progress=_previous_indicator(db, session),
        ended_early=session.ended_early,
    )


def _normalize(payload: dict, ctx: ReportContext) -> dict:
    normalized = dict(payload or {})
    normalized.setdefault(
        "session_overview",
        {
            "couple": ctx.couple_name,
            "room": ctx.room_title,
            "speakers": [speaker.name for speaker in ctx.speakers],
            "answers_recorded": sum(len(speaker.answers) for speaker in ctx.speakers),
            "shared_topics": [topic_label(topic) for topic in ctx.shared_topics],
        },
    )
    for key in REQUIRED_LIST_KEYS:
        value = normalized.get(key)
        normalized[key] = value if isinstance(value, list) else []
    perspectives = normalized.get("perspectives")
    if not isinstance(perspectives, list):
        perspectives = [
            {"name": speaker.name, "summary": "", "highlights": []} for speaker in ctx.speakers
        ]
    normalized["perspectives"] = perspectives
    progress = normalized.get("progress")
    if not isinstance(progress, dict) or progress.get("indicator") not in INDICATORS:
        progress = {"indicator": "unchanged", "summary": ""}
    normalized["progress"] = progress
    disclosures = normalized.get("disclosures")
    if not isinstance(disclosures, dict):
        disclosures = {}
    disclosures.setdefault("facts", [])
    disclosures.setdefault("interpretations", [])
    normalized["disclosures"] = disclosures
    normalized.setdefault("quotes", [])
    normalized.setdefault("suggested_memories", [])
    if not normalized["uncertainty_notes"]:
        normalized["uncertainty_notes"] = [
            "This report is based only on what was said in this session and what both partners agreed to share."
        ]
    return normalized


def generate_report(db: DbSession, session: Session) -> Report:
    ctx = build_report_context(db, session)
    payload = _normalize(get_ai_provider().build_report(ctx), ctx)
    if not session.transcript_consent:
        _drop_verbatim(payload)

    provider = str(payload.pop("provider", get_ai_provider().name))

    report = Report(
        session_id=session.id,
        room_id=session.room_id,
        couple_id=session.couple_id,
        payload=payload,
        generated_by=provider,
    )
    db.add(report)
    session.status = "completed"
    session.stage = "report"
    session.completed_at = utcnow()
    log_event(db, session, "report_generated", provider=provider)
    db.flush()
    return report


def _drop_verbatim(payload: dict) -> None:
    """Without consent from both partners, the report keeps no exact wording."""
    payload["disclosures"]["facts"] = []
    payload["quotes"] = []
    for perspective in payload["perspectives"]:
        perspective["highlights"] = []
    payload["uncertainty_notes"].append(
        "Exact quotes were left out because both partners did not agree to keep them."
    )
