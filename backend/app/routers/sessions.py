"""The four-stage session flow."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_couple, get_current_profile, get_partner
from ..models import Couple, Profile, Question, Report, Room, SafetyCheck, Session
from ..schemas import (
    AnswerIn,
    ComprehensionIn,
    ConsentIn,
    SafetyCheckIn,
    SessionCreate,
    session_out,
)
from ..services import safety as safety_service
from ..services import sessions as session_service
from ..services.reports import generate_report, report_view, scrub_session_reports

router = APIRouter(prefix="/sessions", tags=["sessions"])

STAGE_ORDER = ["understanding", "partner_a", "partner_b", "analysis", "report"]


def _get_session(session_id: int, couple: Couple, db: DbSession) -> Session:
    session = db.get(Session, session_id)
    if session is None or session.couple_id != couple.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    return session


def _require_speaker(session: Session, profile: Profile) -> None:
    if profile.id not in {session.first_speaker_id, session.second_speaker_id}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not part of this session")


def _active_speaker_id(session: Session) -> int | None:
    if session.stage == "partner_a":
        return session.first_speaker_id
    if session.stage == "partner_b":
        return session.second_speaker_id
    return None


def _own_safety(db: DbSession, session: Session, profile: Profile) -> SafetyCheck | None:
    return session_service.latest_safety(db, session, profile.id)


def _state(db: DbSession, session: Session, profile: Profile) -> dict:
    active_id = _active_speaker_id(session)
    is_my_turn = active_id == profile.id and session.status == "active"
    questions = (
        session_service.all_questions(db, session, profile.id) if is_my_turn else []
    )
    pending = [q for q in questions if q.status == "pending"]
    report = session.report
    own_check = _own_safety(db, session, profile)
    partner_id = (
        session.second_speaker_id
        if profile.id == session.first_speaker_id
        else session.first_speaker_id
    )
    partner_check = (
        session_service.latest_safety(db, session, partner_id) if partner_id else None
    )
    blocked = bool(own_check and own_check.risk_level == "high")
    own_assessment = safety_service.assess(own_check.answers) if blocked else None
    last_answered = (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.status == "answered")
        .order_by(Question.id.desc())
        .first()
    )
    return {
        "session": session_out(
            session, questions=questions, reveal_answers_for=profile.id if is_my_turn else None
        ),
        "active_speaker_id": active_id,
        "is_my_turn": is_my_turn,
        "pending_count": len(pending),
        "stage_complete": session.status == "active" and active_id is not None and not pending,
        "last_answered_question_id": last_answered.id if last_answered else None,
        "safety": {
            "my_check_done": own_check is not None,
            "my_risk_level": own_check.risk_level if own_check else None,
            "partner_check_done": partner_check is not None,
            "blocked": blocked,
            "guidance": own_assessment["guidance"] if own_assessment else [],
            "resources": own_assessment["resources"] if own_assessment else [],
        },
        "consent": {
            "mine": session.transcript_consent_a
            if profile.id == session.first_speaker_id
            else session.transcript_consent_b,
            "partner": session.transcript_consent_b
            if profile.id == session.first_speaker_id
            else session.transcript_consent_a,
            "both": session.transcript_consent,
        },
        "report": report_view(db, report) if report else None,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_session(
    payload: SessionCreate,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    room = db.get(Room, payload.room_id)
    if room is None or room.couple_id != couple.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
    partner = get_partner(profile, db)

    session = Session(
        couple_id=couple.id,
        room_id=room.id,
        status="active",
        stage="understanding",
        first_speaker_id=profile.id,
        second_speaker_id=partner.id,
        transcript_consent=False,
    )
    db.add(session)
    db.flush()
    session_service.log_event(db, session, "session_created", profile_id=profile.id)
    db.commit()
    db.refresh(session)
    return _state(db, session, profile)


@router.get("/{session_id}")
def get_session(
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    return _state(db, session, profile)


@router.post("/{session_id}/consent")
def set_consent(
    session_id: int,
    payload: ConsentIn,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    consent = payload.transcript_consent
    if profile.id == session.first_speaker_id:
        session.transcript_consent_a = consent
    else:
        session.transcript_consent_b = consent
    session.transcript_consent = session.transcript_consent_a and session.transcript_consent_b
    if not session.transcript_consent:
        # Withdrawal must not leave verbatim text on disk (audit finding H4).
        scrub_session_reports(db, session)
    session_service.log_event(
        db, session, "consent_updated", profile_id=profile.id, consent=consent
    )
    db.commit()
    return {"transcript_consent": session.transcript_consent}


@router.post("/{session_id}/safety")
def session_safety(
    session_id: int,
    payload: SafetyCheckIn,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    result = safety_service.assess(payload.answers)
    db.add(
        SafetyCheck(
            couple_id=couple.id,
            profile_id=profile.id,
            session_id=session.id,
            answers=payload.answers,
            risk_level=result["risk_level"],
        )
    )
    session_service.log_event(
        db, session, "safety_check", profile_id=profile.id, risk_level=result["risk_level"]
    )
    db.commit()
    return result


@router.post("/{session_id}/start")
def start_session(
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    if session.status != "active" or session.stage != "understanding":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has already started")

    own = _own_safety(db, session, profile)
    if own and own.risk_level == "high":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={
                "message": "A joint session is not appropriate right now. Your answers stay private.",
                "risk_level": "high",
                "resources": safety_service.RESOURCES,
            },
        )

    ok, reason = session_service.both_safety_ok(db, session)
    if not ok:
        raise HTTPException(status.HTTP_409_CONFLICT, reason)

    session.stage = "partner_a"
    first = db.get(Profile, session.first_speaker_id)
    second = db.get(Profile, session.second_speaker_id)
    session_service.generate_questions_for(db, session, first, second)
    session_service.log_event(db, session, "stage_started", profile_id=first.id, stage="partner_a")
    db.commit()
    db.refresh(session)
    return _state(db, session, profile)


@router.post("/{session_id}/answers")
def answer_question(
    session_id: int,
    payload: AnswerIn,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    if session.status != "active" or _active_speaker_id(session) != profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "It is not your turn to speak")

    question = db.get(Question, payload.question_id)
    if question is None or question.session_id != session.id or question.profile_id != profile.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if question.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, "This question was already handled")

    session_service.record_answer(db, session, question, payload.answer_text.strip())
    db.commit()
    db.refresh(session)
    return _state(db, session, profile)


@router.post("/{session_id}/questions/{question_id}/skip")
def skip_question(
    session_id: int,
    question_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    if session.status != "active" or _active_speaker_id(session) != profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "It is not your turn to speak")

    question = db.get(Question, question_id)
    if question is None or question.session_id != session.id or question.profile_id != profile.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if question.status == "answered":
        raise HTTPException(status.HTTP_409_CONFLICT, "This question was already answered")

    question.status = "skipped"
    session_service.log_event(
        db, session, "question_skipped", profile_id=profile.id, question_id=question.id
    )
    db.commit()
    db.refresh(session)
    return _state(db, session, profile)


@router.post("/{session_id}/comprehension")
def comprehension_check(
    session_id: int,
    payload: ComprehensionIn,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    """Optional listener check: 'here is what I understood'."""
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    question = db.get(Question, payload.question_id)
    if question is None or question.session_id != session.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if question.profile_id == profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is your own answer")
    if question.status != "answered":
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing to reflect on yet")

    session_service.log_event(
        db,
        session,
        "comprehension_check",
        profile_id=profile.id,
        question_id=question.id,
        understood=payload.understood.strip(),
    )
    db.commit()
    return {"saved": True}


@router.post("/{session_id}/advance")
def advance(
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    if session.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is not active")

    if session.stage in {"partner_a", "partner_b"}:
        active_id = _active_speaker_id(session)
        if session_service.pending_questions(db, session, active_id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "There are still questions to answer or skip before moving on",
            )

    if session.stage == "partner_a":
        ok, reason = session_service.both_safety_ok(db, session)
        if not ok:
            raise HTTPException(status.HTTP_409_CONFLICT, reason)
        session.stage = "partner_b"
        first = db.get(Profile, session.first_speaker_id)
        second = db.get(Profile, session.second_speaker_id)
        session_service.generate_questions_for(db, session, second, first)
        session_service.log_event(
            db, session, "stage_started", profile_id=second.id, stage="partner_b"
        )
    elif session.stage == "partner_b":
        session.stage = "analysis"
        session_service.log_event(db, session, "stage_started", profile_id=profile.id, stage="analysis")
    elif session.stage == "analysis":
        report = generate_report(db, session)
        db.commit()
        db.refresh(session)
        return {**_state(db, session, profile), "report": report_view(db, report)}
    else:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is nothing to advance")

    db.commit()
    db.refresh(session)
    return _state(db, session, profile)


@router.post("/{session_id}/end-early")
def end_early(
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    if session.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is not active")

    session.ended_early = True
    session_service.log_event(db, session, "ended_early", profile_id=profile.id)
    answered = (
        db.query(Question)
        .filter(Question.session_id == session.id, Question.status == "answered")
        .count()
    )
    if answered:
        report = generate_report(db, session)
        db.commit()
        db.refresh(session)
        return {"ended": True, "report": report_view(db, report)}

    session.status = "cancelled"
    db.commit()
    return {"ended": True, "report": None}


@router.get("/{session_id}/report")
def get_report(
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    session = _get_session(session_id, couple, db)
    _require_speaker(session, profile)
    report = session.report or (
        db.query(Report).filter(Report.session_id == session.id).order_by(Report.id.desc()).first()
    )
    if report is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No report for this session yet")
    return {"report": report_view(db, report)}
