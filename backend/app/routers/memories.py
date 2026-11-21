"""Memories: private notes, shared-memory approvals and AI suggestions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_profile, require_private_access
from ..models import Memory, Profile, Report, Room
from ..schemas import MemoryCreate, MemoryUpdate, memory_out
from ..services.privacy import visible_memories

router = APIRouter(prefix="/memories", tags=["memories"])


def _couple_profile_ids(db: DbSession, couple_id: int) -> set[int]:
    return {profile_id for (profile_id,) in db.query(Profile.id).filter(Profile.couple_id == couple_id)}


def _get_owned(memory_id: int, profile: Profile, db: DbSession) -> Memory:
    memory = db.get(Memory, memory_id)
    if memory is None or memory.couple_id != profile.couple_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found")
    if memory.owner_profile_id != profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the author can change this memory")
    return memory


@router.get("")
def list_memories(
    room_id: int | None = None,
    scope: str | None = None,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    memories = visible_memories(db, profile, room_id=room_id)
    if scope in {"private", "shared"}:
        memories = [memory for memory in memories if memory.scope == scope]
    return {"memories": [memory_out(memory, profile.id) for memory in memories]}


@router.get("/suggestions")
def memory_suggestions(
    room_id: int | None = None,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    query = db.query(Report).filter(Report.couple_id == profile.couple_id)
    if room_id is not None:
        query = query.filter(Report.room_id == room_id)
    report = query.order_by(Report.id.desc()).first()
    if report is None:
        return {"suggestions": []}

    existing = {memory.content.strip().lower() for memory in visible_memories(db, profile, include_archived=True)}
    suggestions = []
    for item in (report.payload or {}).get("suggested_memories", []):
        content = str(item.get("content", "")).strip()
        if content and content.lower() not in existing:
            suggestions.append(
                {
                    "content": content,
                    "scope": "shared",
                    "reason": item.get("reason", "Suggested by Harmony after your session"),
                    "room_id": report.room_id,
                    "report_id": report.id,
                }
            )
    return {"suggestions": suggestions}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: MemoryCreate,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    if payload.room_id is not None:
        room = db.get(Room, payload.room_id)
        if room is None or room.couple_id != profile.couple_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")

    shared = payload.scope == "shared"
    memory = Memory(
        couple_id=profile.couple_id,
        room_id=payload.room_id,
        owner_profile_id=profile.id,
        scope=payload.scope,
        status="suggested" if shared else "saved",
        source="user",
        content=payload.content.strip(),
        approvals=[profile.id] if shared else [],
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return {"memory": memory_out(memory, profile.id)}


@router.post("/{memory_id}/approve")
def approve_memory(
    memory_id: int,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    memory = db.get(Memory, memory_id)
    if memory is None or memory.couple_id != profile.couple_id or memory.scope != "shared":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shared memory not found")

    approvals = set(memory.approvals or [])
    approvals.add(profile.id)
    memory.approvals = sorted(approvals)
    required = _couple_profile_ids(db, profile.couple_id)
    if required.issubset(approvals):
        memory.status = "saved"
    db.commit()
    db.refresh(memory)
    return {"memory": memory_out(memory, profile.id), "fully_approved": memory.status == "saved"}


@router.patch("/{memory_id}")
def update_memory(
    memory_id: int,
    payload: MemoryUpdate,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    memory = _get_owned(memory_id, profile, db)
    if payload.content is not None:
        memory.content = payload.content.strip()
    if payload.archived is not None:
        memory.archived = payload.archived
    db.commit()
    db.refresh(memory)
    return {"memory": memory_out(memory, profile.id)}


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: int,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    memory = _get_owned(memory_id, profile, db)
    db.delete(memory)
    db.commit()
