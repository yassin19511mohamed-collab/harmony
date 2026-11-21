"""Session mechanics: safety gating, question generation and stage changes."""

from __future__ import annotations

from sqlalchemy.orm import Session as DbSession

from ..ai import QuestionContext, SpeakerContext, get_ai_provider
from ..models import Profile, Question, SafetyCheck, Session, SessionEvent, utcnow
from ..topics import topic_label
from .privacy import (
    approved_shared_memories,
    partner_shared_topics,
    shared_answers,
    shared_topic_keys,
)

MAX_QUESTIONS_PER_SPEAKER = 12
MAX_FOLLOW_UPS = 4
TARGET_MAIN_QUESTIONS = 7


def log_event(db: DbSession, session: Session, kind: str, *, profile_id: int | None = None, **detail):
    db.add(SessionEvent(session_id=session.id, profile_id=profile_id, kind=kind, detail=detail))


def latest_safety(db: DbSession, session: Session, profile_id: int) -> SafetyCheck | None:
    return (
        db.query(SafetyCheck)
        .filter(SafetyCheck.session_id == session.id, SafetyCheck.profile_id == profile_id)
        .order_by(SafetyCheck.id.desc())
        .first()
    )


def both_safety_ok(db: DbSession, session: Session) -> tuple[bool, str]:
    """Return (ok, reason). Never exposes *why* a partner is blocked."""
    if not session.first_speaker_id or not session.second_speaker_id:
        return False, "Session has no assigned speakers"
    for profile_id in (session.first_speaker_id, session.second_speaker_id):
        check = latest_safety(db, session, profile_id)
        if check is None:
            return False, "Both partners need to complete the pre-session check-in"
        if check.risk_level == "high":
            return False, "A joint session is not appropriate right now"
    return True, ""


def _speaker_context(db: DbSession, session: Session, speaker: Profile, listener: Profile) -> SpeakerContext:
    own = shared_answers(db, speaker)
    return SpeakerContext(
        profile_id=speaker.id,
        name=speaker.display_name,
        language=speaker.language,
        own_topics=[answer.topic_key for answer in own],
        shared_notes=[answer.note for answer in own if answer.note],
    )


def _room_memories(db: DbSession, session: Session) -> list[str]:
    """Memories both partners approved: questions are heard by both."""
    return [
        memory.content
        for memory in approved_shared_memories(
            db, session.couple_id, room_id=session.room_id, limit=8
        )
    ]


def _prior_summaries(db: DbSession, session: Session) -> list[str]:
    from ..models import Report
    from .reports import progress_view

    reports = (
        db.query(Report)
        .filter(Report.room_id == session.room_id, Report.session_id != session.id)
        .order_by(Report.id.desc())
        .limit(3)
        .all()
    )
    # Consent-checked: an earlier report must not feed answer-derived prose into
    # a new session's questions when the transcript may no longer be quoted.
    summaries = []
    for report in reports:
        summary = progress_view(db, report)["summary"]
        if summary:
            summaries.append(summary)
    return summaries


def build_question_context(
    db: DbSession, session: Session, speaker: Profile, listener: Profile
) -> QuestionContext:
    questions = (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.profile_id == speaker.id)
        .order_by(Question.order_index)
        .all()
    )
    answered = [(q.text, q.answer_text) for q in questions if q.status == "answered"]
    return QuestionContext(
        room_title=session.room.title,
        speaker=_speaker_context(db, session, speaker, listener),
        listener_name=listener.display_name,
        shared_topics=shared_topic_keys(db, speaker, listener),
        partner_shared_topics=partner_shared_topics(db, listener),
        room_memories=_room_memories(db, session),
        prior_report_summaries=_prior_summaries(db, session),
        already_asked=[q.text for q in questions],
        answers=answered,
        follow_ups_used=sum(1 for q in questions if q.kind == "follow_up"),
        max_questions=TARGET_MAIN_QUESTIONS,
    )


def generate_questions_for(
    db: DbSession, session: Session, speaker: Profile, listener: Profile
) -> list[Question]:
    existing = (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.profile_id == speaker.id)
        .count()
    )
    if existing:
        return []
    ctx = build_question_context(db, session, speaker, listener)
    drafts = get_ai_provider().generate_questions(ctx)
    created: list[Question] = []
    for index, draft in enumerate(drafts[:TARGET_MAIN_QUESTIONS]):
        question = Question(
            session_id=session.id,
            profile_id=speaker.id,
            order_index=index,
            kind="main",
            text=draft["text"],
        )
        db.add(question)
        created.append(question)
    log_event(
        db,
        session,
        "questions_generated",
        profile_id=speaker.id,
        count=len(created),
        provider=get_ai_provider().name,
    )
    db.flush()
    return created


def record_answer(db: DbSession, session: Session, question: Question, answer_text: str) -> None:
    question.answer_text = answer_text
    question.status = "answered"
    question.answered_at = utcnow()
    log_event(db, session, "answer_recorded", profile_id=question.profile_id, question_id=question.id)
    _maybe_add_follow_up(db, session, question, answer_text)


def _maybe_add_follow_up(db: DbSession, session: Session, question: Question, answer_text: str) -> None:
    questions = (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.profile_id == question.profile_id)
        .order_by(Question.order_index)
        .all()
    )
    if len(questions) >= MAX_QUESTIONS_PER_SPEAKER:
        return
    if sum(1 for q in questions if q.kind == "follow_up") >= MAX_FOLLOW_UPS:
        return

    speaker = db.get(Profile, question.profile_id)
    partner_id = (
        session.second_speaker_id
        if question.profile_id == session.first_speaker_id
        else session.first_speaker_id
    )
    listener = db.get(Profile, partner_id) if partner_id else None
    if speaker is None or listener is None:
        return

    ctx = build_question_context(db, session, speaker, listener)
    try:
        follow_up = get_ai_provider().generate_follow_up(ctx, question.text, answer_text)
    except Exception:  # noqa: BLE001 - a follow-up is optional
        follow_up = None
    if not follow_up:
        return
    db.add(
        Question(
            session_id=session.id,
            profile_id=question.profile_id,
            order_index=max(q.order_index for q in questions) + 1,
            kind="follow_up",
            text=follow_up,
        )
    )


def pending_questions(db: DbSession, session: Session, profile_id: int) -> list[Question]:
    return (
        db.query(Question)
        .filter(
            Question.session_id == session.id,
            Question.profile_id == profile_id,
            Question.status == "pending",
        )
        .order_by(Question.order_index)
        .all()
    )


def all_questions(db: DbSession, session: Session, profile_id: int) -> list[Question]:
    return (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.profile_id == profile_id)
        .order_by(Question.order_index)
        .all()
    )


def label_for(topic_key: str) -> str:
    return topic_label(topic_key)
