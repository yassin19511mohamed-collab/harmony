"""Dashboard activity feed and progress overview."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_couple, get_current_profile, has_private_access
from ..models import Agreement, Couple, Memory, Profile, Report, Room, Session
from ..schemas import agreement_out, memory_out, room_out
from ..services.privacy import visible_memories
from ..services.reports import progress_view, report_view

router = APIRouter(tags=["dashboard"])


@router.get("/activity")
def activity(
    limit: int = 12,
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    items: list[dict] = []
    sessions = (
        db.query(Session)
        .filter(Session.couple_id == couple.id)
        .order_by(Session.id.desc())
        .limit(limit)
        .all()
    )
    for session in sessions:
        room = db.get(Room, session.room_id)
        items.append(
            {
                "kind": "session",
                "id": session.id,
                "at": session.created_at.isoformat(),
                "room_id": session.room_id,
                "room_title": room.title if room else "",
                "status": session.status,
                "stage": session.stage,
            }
        )

    reports = (
        db.query(Report)
        .filter(Report.couple_id == couple.id)
        .order_by(Report.id.desc())
        .limit(limit)
        .all()
    )
    for report in reports:
        room = db.get(Room, report.room_id)
        progress = progress_view(db, report)
        items.append(
            {
                "kind": "report",
                "id": report.id,
                "at": report.created_at.isoformat(),
                "room_id": report.room_id,
                "room_title": room.title if room else "",
                "indicator": progress["indicator"],
                "summary": progress["summary"],
            }
        )

    memories = visible_memories(db, profile, include_private=has_private_access(profile))
    for memory in memories[:limit]:
        room = db.get(Room, memory.room_id) if memory.room_id else None
        items.append(
            {
                "kind": "memory",
                "id": memory.id,
                "at": memory.created_at.isoformat(),
                "room_id": memory.room_id,
                "room_title": room.title if room else "",
                "scope": memory.scope,
                "status": memory.status,
                "preview": memory.content[:120],
            }
        )

    agreements = (
        db.query(Agreement)
        .filter(Agreement.couple_id == couple.id, Agreement.status == "active")
        .order_by(Agreement.id.desc())
        .limit(limit)
        .all()
    )
    for agreement in agreements:
        room = db.get(Room, agreement.room_id)
        items.append(
            {
                "kind": "agreement",
                "id": agreement.id,
                "at": agreement.created_at.isoformat(),
                "room_id": agreement.room_id,
                "room_title": room.title if room else "",
                "preview": agreement.text[:120],
            }
        )

    items.sort(key=lambda item: item["at"], reverse=True)
    return {"activity": items[:limit]}


@router.get("/overview")
def overview(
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
    room_cards = []
    for room in rooms:
        last_report = (
            db.query(Report).filter(Report.room_id == room.id).order_by(Report.id.desc()).first()
        )
        session_count = db.query(Session).filter(Session.room_id == room.id).count()
        room_cards.append(
            {
                **room_out(room),
                "session_count": session_count,
                "progress_indicator": progress_view(db, last_report)["indicator"]
                if last_report
                else None,
                "last_report_at": last_report.created_at.isoformat() if last_report else None,
            }
        )

    latest_reports = (
        db.query(Report)
        .filter(Report.couple_id == couple.id)
        .order_by(Report.id.desc())
        .limit(3)
        .all()
    )
    memories = visible_memories(db, profile, include_private=has_private_access(profile))[:5]
    agreements = (
        db.query(Agreement)
        .filter(Agreement.couple_id == couple.id, Agreement.status == "active")
        .order_by(Agreement.id.desc())
        .limit(5)
        .all()
    )
    return {
        "couple": {"id": couple.id, "name": couple.name},
        "profile": {"id": profile.id, "display_name": profile.display_name},
        "rooms": room_cards,
        "recent_reports": [report_view(db, report) for report in latest_reports],
        "memories": [memory_out(memory, profile.id) for memory in memories],
        "agreements": [agreement_out(agreement) for agreement in agreements],
    }
