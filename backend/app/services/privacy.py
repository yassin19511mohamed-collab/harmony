"""Privacy rules, expressed once and reused everywhere.

These helpers are the single source of truth for what may cross from one
partner to the other. Routers and the AI layer must go through them.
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


def visible_memories(
    db: DbSession,
    viewer: Profile,
    *,
    room_id: int | None = None,
    include_archived: bool = False,
    include_private: bool = True,
) -> list[Memory]:
    """Private memories belong to their author; shared ones need both approvals.

    ``include_private=False`` is used by endpoints that also serve ordinary
    (non-unlocked) requests, so those callers only ever see shared memories.
    """
    query = db.query(Memory).filter(Memory.couple_id == viewer.couple_id)
    if room_id is not None:
        query = query.filter(Memory.room_id == room_id)
    if not include_archived:
        query = query.filter(Memory.archived.is_(False))

    visible: list[Memory] = []
    for memory in query.order_by(Memory.created_at.desc()).all():
        if memory.scope == "private":
            if include_private and memory.owner_profile_id == viewer.id:
                visible.append(memory)
            continue
        if memory.owner_profile_id == viewer.id:
            # Authors can always see their own shared memory, including while
            # it is still waiting for the partner's approval.
            visible.append(memory)
            continue
        approvals = memory.approvals or []
        couple_profile_ids = {
            profile_id for (profile_id,) in db.query(Profile.id).filter(
                Profile.couple_id == viewer.couple_id
            )
        }
        if viewer.id in approvals and couple_profile_ids.issubset(set(approvals)):
            visible.append(memory)
    return visible


def can_view_memory(db: DbSession, viewer: Profile, memory: Memory) -> bool:
    return any(memory.id == candidate.id for candidate in visible_memories(
        db, viewer, room_id=memory.room_id, include_archived=True
    ))
