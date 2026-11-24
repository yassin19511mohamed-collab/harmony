"""Rooms: independent conversation spaces with isolated history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_couple, get_current_profile, has_private_access
from ..models import Agreement, Couple, Profile, Report, Room, Session
from ..schemas import (
    AgreementCreate,
    AgreementUpdate,
    RoomCreate,
    RoomUpdate,
    agreement_out,
    memory_out,
    room_out,
)
from ..services.privacy import visible_memories
from ..services.reports import progress_view, report_view
from ..services.sessions import review_payload

router = APIRouter(prefix="/rooms", tags=["rooms"])


def get_room(room_id: int, couple: Couple, db: DbSession) -> Room:
    room = db.get(Room, room_id)
    if room is None or room.couple_id != couple.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
    return room


@router.get("")
def list_rooms(
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    rooms = (
        db.query(Room)
        .filter(Room.couple_id == couple.id, Room.archived.is_(False))
        .order_by(Room.id)
        .all()
    )
    payload = []
    for room in rooms:
        session_count = db.query(Session).filter(Session.room_id == room.id).count()
        last_session = (
            db.query(Session)
            .filter(Session.room_id == room.id)
            .order_by(Session.id.desc())
            .first()
        )
        last_report = (
            db.query(Report).filter(Report.room_id == room.id).order_by(Report.id.desc()).first()
        )
        payload.append(
            {
                **room_out(room),
                "session_count": session_count,
                "last_session_at": last_session.created_at.isoformat() if last_session else None,
                "last_report_at": last_report.created_at.isoformat() if last_report else None,
                "progress_indicator": (last_report.payload or {}).get("progress", {}).get("indicator")
                if last_report
                else None,
            }
        )
    return {"rooms": payload}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_room(
    payload: RoomCreate,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    room = Room(
        couple_id=couple.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        icon=payload.icon,
    )
    db.add(room)
    db.commit()
    db.refresh(room)
    return {"room": room_out(room)}


@router.get("/{room_id}")
def room_detail(
    room_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    room = get_room(room_id, couple, db)
    sessions = (
        db.query(Session)
        .filter(Session.room_id == room.id)
        .order_by(Session.id.desc())
        .limit(20)
        .all()
    )
    reports = (
        db.query(Report)
        .filter(Report.room_id == room.id)
        .order_by(Report.id.desc())
        .limit(10)
        .all()
    )
    agreements = (
        db.query(Agreement)
        .filter(Agreement.room_id == room.id)
        .order_by(Agreement.id.desc())
        .all()
    )
    memories = visible_memories(
        db, profile, room_id=room.id, include_private=has_private_access(profile)
    )
    progress = [
        {
            "session_id": report.session_id,
            "created_at": report.created_at.isoformat(),
            **progress_view(db, report),
        }
        for report in reports
    ]
    return {
        "room": room_out(room),
        "sessions": [
            {
                "id": session.id,
                "status": session.status,
                "stage": session.stage,
                "created_at": session.created_at.isoformat(),
                "completed_at": session.completed_at.isoformat() if session.completed_at else None,
                "ended_early": session.ended_early,
            }
            for session in sessions
        ],
        "reports": [report_view(db, report) for report in reports],
        "memories": [memory_out(memory, profile.id) for memory in memories],
        "agreements": [agreement_out(agreement) for agreement in agreements],
        "progress": progress,
    }


@router.patch("/{room_id}")
def update_room(
    room_id: int,
    payload: RoomUpdate,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    room = get_room(room_id, couple, db)
    for field in ("title", "description", "icon", "archived"):
        value = getattr(payload, field)
        if value is not None:
            setattr(room, field, value)
    db.commit()
    db.refresh(room)
    return {"room": room_out(room)}


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_room(
    room_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    room = get_room(room_id, couple, db)
    db.delete(room)
    db.commit()


@router.get("/{room_id}/sessions/{session_id}/review")
def session_review(
    room_id: int,
    session_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    """Read-only review of a finished session, scoped to its room."""
    room = get_room(room_id, couple, db)
    session = db.get(Session, session_id)
    if session is None or session.room_id != room.id or session.couple_id != couple.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Session not found")
    if profile.id not in {session.first_speaker_id, session.second_speaker_id}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not part of this session")
    if session.status == "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This session is still in progress")
    return review_payload(db, session, profile)


@router.get("/{room_id}/agreements")
def list_agreements(
    room_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    get_room(room_id, couple, db)
    agreements = (
        db.query(Agreement)
        .filter(Agreement.room_id == room_id)
        .order_by(Agreement.id.desc())
        .all()
    )
    return {"agreements": [agreement_out(item) for item in agreements]}


@router.post("/{room_id}/agreements", status_code=status.HTTP_201_CREATED)
def create_agreement(
    room_id: int,
    payload: AgreementCreate,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    get_room(room_id, couple, db)
    agreement = Agreement(
        room_id=room_id, couple_id=couple.id, text=payload.text.strip(), status="active"
    )
    db.add(agreement)
    db.commit()
    db.refresh(agreement)
    return {"agreement": agreement_out(agreement)}


@router.patch("/{room_id}/agreements/{agreement_id}")
def update_agreement(
    room_id: int,
    agreement_id: int,
    payload: AgreementUpdate,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    get_room(room_id, couple, db)
    agreement = db.get(Agreement, agreement_id)
    if agreement is None or agreement.room_id != room_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agreement not found")
    if payload.text is not None:
        agreement.text = payload.text.strip()
    if payload.status is not None:
        agreement.status = payload.status
    db.commit()
    db.refresh(agreement)
    return {"agreement": agreement_out(agreement)}


@router.delete("/{room_id}/agreements/{agreement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agreement(
    room_id: int,
    agreement_id: int,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    get_room(room_id, couple, db)
    agreement = db.get(Agreement, agreement_id)
    if agreement is None or agreement.room_id != room_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agreement not found")
    db.delete(agreement)
    db.commit()
