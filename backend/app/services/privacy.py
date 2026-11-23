"""Privacy rules, expressed once and reused everywhere.

These helpers are the single source of truth for what may cross from one
partner to the other. Routers and the AI layer must go through them.

Two different questions are answered here, and mixing them up is how private
data leaks:

``visible_memories`` - *what may this viewer see in their own interface?* It
is viewer-relative on purpose: an author may see their own memory while it is
still waiting for the partner's approval.

``approved_shared_memories`` - *what may joint AI output be built from?* It
is viewer-independent and strict: both partners must have approved the
memory. Anything joint (reports, question generation) must use this one.
"""

from __future__ import annotations

from sqlalchemy.orm import Session as DbSession

from ..models import Memory, OnboardingAnswer, Profile


def own_answers(db: DbSession, profile: Profile) -> list[OnboardingAnswer]:
    return (
        db.query(OnboardingAnswer)
        .filter(OnboardingAnswer.profile_id == profile.id)
        .order_by(OnboardingAnswer.id)
        .all()
    )


def shared_answers(db: DbSession, owner: Profile) -> list[OnboardingAnswer]:
    """Answers the owner explicitly agreed to share."""
    return (
        db.query(OnboardingAnswer)
        .filter(
            OnboardingAnswer.profile_id == owner.id,
            OnboardingAnswer.share_with_partner.is_(True),
        )
        .order_by(OnboardingAnswer.id)
        .all()
    )


def shared_topic_keys(db: DbSession, profile: Profile, partner: Profile) -> list[str]:
    """Topics both partners selected *and* agreed to share.

    Requiring both flags avoids leaking a private selection: "you both picked
    this" is itself a disclosure.
    """
    mine = {answer.topic_key for answer in shared_answers(db, profile)}
    theirs = {answer.topic_key for answer in shared_answers(db, partner)}
    return sorted(mine & theirs)


def partner_shared_topics(db: DbSession, partner: Profile) -> list[str]:
    return sorted({answer.topic_key for answer in shared_answers(db, partner)})


def couple_profile_ids(db: DbSession, couple_id: int) -> set[int]:
    rows = db.query(Profile.id).filter(Profile.couple_id == couple_id)
    return {profile_id for (profile_id,) in rows}


def visible_memories(
    db: DbSession,
    viewer: Profile,
    *,
    room_id: int | None = None,
    include_archived: bool = False,
    include_private: bool = True,
    include_pending_offers: bool = False,
) -> list[Memory]:
    """Private memories belong to their author; shared ones need both approvals.

    ``include_private=False`` is used by endpoints that also serve ordinary
    (non-unlocked) requests, so those callers only ever see shared memories.

    ``include_pending_offers`` adds shared memories the *other* partner wrote
    and the viewer has not approved yet. That is an offer the viewer is being
    asked to decide on, so it belongs on their memory screen; without it the
    decision could never be reached. It stays off elsewhere: summary surfaces
    and every joint output only ever carry memories that are already shared
    (``approved_shared_memories``).

    This is a *viewer* view: the author always sees their own shared memory,
    including while it waits for approval. Never feed the result into joint AI
    output; use ``approved_shared_memories`` for that.
    """
    query = db.query(Memory).filter(Memory.couple_id == viewer.couple_id)
    if room_id is not None:
        query = query.filter(Memory.room_id == room_id)
    if not include_archived:
        query = query.filter(Memory.archived.is_(False))

    required = couple_profile_ids(db, viewer.couple_id)
    visible: list[Memory] = []
    for memory in query.order_by(Memory.created_at.desc()).all():
        if memory.scope == "private":
            if include_private and memory.owner_profile_id == viewer.id:
                visible.append(memory)
            continue
        if memory.owner_profile_id == viewer.id:
            visible.append(memory)
            continue
        approvals = set(memory.approvals or [])
        if viewer.id in approvals and required.issubset(approvals):
            visible.append(memory)
            continue
        if include_pending_offers and memory.owner_profile_id in required:
            visible.append(memory)
    return visible


def approved_shared_memories(
    db: DbSession,
    couple_id: int,
    *,
    room_id: int | None = None,
    limit: int | None = None,
) -> list[Memory]:
    """Shared memories that *both* partners approved.

    This is the only memory source joint AI output may read.
    ``status`` is a cached derivation of the approvals, so both are checked:
    a stale ``saved`` flag on a memory whose approval list is incomplete is
    still excluded.
    """
    required = couple_profile_ids(db, couple_id)
    if not required:
        return []

    query = db.query(Memory).filter(
        Memory.couple_id == couple_id,
        Memory.scope == "shared",
        Memory.status == "saved",
        Memory.archived.is_(False),
    )
    if room_id is not None:
        query = query.filter(Memory.room_id == room_id)

    approved = [
        memory
        for memory in query.order_by(Memory.created_at.desc(), Memory.id.desc()).all()
        if required.issubset(set(memory.approvals or []))
    ]
    return approved[:limit] if limit is not None else approved


def can_view_memory(db: DbSession, viewer: Profile, memory: Memory) -> bool:
    return any(memory.id == candidate.id for candidate in visible_memories(
        db, viewer, room_id=memory.room_id, include_archived=True
    ))
