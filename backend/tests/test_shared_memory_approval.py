"""Audit finding H-2: the partner can find and approve a pending shared memory.

A shared memory used to become visible to the other partner only *after* that
partner had approved it, so the approval action could never be reached. The
memory screen now also shows memories awaiting the viewer's decision. What must
not change: a memory needs both approvals before any joint use.
"""

from __future__ import annotations

from app.db import SessionLocal
from app.models import Memory, Profile, Session
from app.services.privacy import approved_shared_memories
from app.services.reports import build_report_context
from app.services.sessions import build_question_context

OFFER = "Offer: a ten minute check-in after dinner."
AGREED = "Agreed: no phones at dinner."
PRIVATE = "PRIVATE-ONLY-I-need-space-on-Sundays"
ARCHIVED = "Archived offer text."


def _create(client, headers, content, room_id=None, scope="shared"):
    response = client.post(
        "/api/memories",
        headers=headers,
        json={"content": content, "scope": scope, "room_id": room_id},
    )
    assert response.status_code == 201, response.text
    return response.json()["memory"]


def _list(client, headers, **params):
    query = "&".join(f"{key}={value}" for key, value in params.items())
    response = client.get(f"/api/memories?{query}" if query else "/api/memories", headers=headers)
    assert response.status_code == 200, response.text
    return {memory["id"]: memory for memory in response.json()["memories"]}


def _approve(client, headers, memory_id):
    response = client.post(f"/api/memories/{memory_id}/approve", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _started_session(client, couple, room_id):
    created = client.post(
        "/api/sessions", headers=couple["headers"]["Aya"], json={"room_id": room_id}
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session"]["id"]
    for name in ("Aya", "Bassem"):
        checked = client.post(
            f"/api/sessions/{session_id}/safety",
            headers=couple["headers"][name],
            json={
                "answers": {
                    "comfortable_speaking": True,
                    "fear_of_partner_reaction": False,
                    "pressure_to_participate": False,
                    "feel_safe": True,
                    "harm_or_threats": False,
                }
            },
        )
        assert checked.status_code == 200, checked.text
    started = client.post(f"/api/sessions/{session_id}/start", headers=couple["headers"]["Aya"])
    assert started.status_code == 200, started.text
    return session_id


def _memory_sources(client, couple, room_id):
    """Memory content a report, a question set and joint approval would use."""
    session_id = _started_session(client, couple, room_id)
    with SessionLocal() as db:
        session = db.get(Session, session_id)
        aya = db.get(Profile, couple["profiles"]["Aya"]["id"])
        bassem = db.get(Profile, couple["profiles"]["Bassem"]["id"])
        # Both contexts carry memory text, not rows.
        report = list(build_report_context(db, session).room_memories)
        questions = list(build_question_context(db, session, aya, bassem).room_memories)
        approved = [memory.content for memory in approved_shared_memories(db, aya.couple_id)]
    return report, questions, approved


def test_partner_can_find_and_approve_a_pending_shared_memory(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    memory = _create(client, aya, OFFER, room_id)

    # The author sees their own offer and can tell it is not shared yet.
    mine = _list(client, aya)[memory["id"]]
    assert mine["content"] == OFFER
    assert mine["is_mine"] is True
    assert mine["awaiting_my_approval"] is False
    assert mine["status"] == "suggested"

    # The partner discovers it, and it says the decision is theirs.
    theirs = _list(client, bassem)[memory["id"]]
    assert theirs["content"] == OFFER
    assert theirs["is_mine"] is False
    assert theirs["awaiting_my_approval"] is True
    assert theirs["status"] == "suggested"

    # The normal action completes the approval.
    approved = _approve(client, bassem, memory["id"])
    assert approved["fully_approved"] is True
    assert approved["memory"]["awaiting_my_approval"] is False
    assert approved["memory"]["status"] == "saved"

    for headers in (aya, bassem):
        seen = _list(client, headers)[memory["id"]]
        assert seen["awaiting_my_approval"] is False
        assert len(seen["approvals"]) == 2


def test_offer_stays_out_of_joint_context_until_the_partner_approves(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["Communication Issues"]["id"]
    agreed = _create(client, aya, AGREED, room_id)
    offered = _create(client, aya, OFFER, room_id)

    report, questions, approved = _memory_sources(client, couple, room_id)
    assert AGREED not in report  # still pending too
    assert OFFER not in report and OFFER not in questions and OFFER not in approved

    _approve(client, bassem, agreed["id"])
    _approve(client, bassem, offered["id"])

    report, questions, approved = _memory_sources(client, couple, room_id)
    assert AGREED in report and AGREED in questions and AGREED in approved
    assert OFFER in report and OFFER in questions and OFFER in approved


def test_partner_sees_the_edit_and_is_asked_again(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    memory = _create(client, aya, AGREED, room_id)
    _approve(client, bassem, memory["id"])
    assert _list(client, bassem)[memory["id"]]["awaiting_my_approval"] is False

    edited = "Agreed: phones away for the first ten minutes."
    response = client.patch(f"/api/memories/{memory['id']}", headers=aya, json={"content": edited})
    assert response.status_code == 200, response.text
    updated = response.json()["memory"]
    assert updated["status"] == "suggested"
    assert updated["approvals"] == [couple["profiles"]["Aya"]["id"]]

    theirs = _list(client, bassem)[memory["id"]]
    assert theirs["content"] == edited
    assert theirs["awaiting_my_approval"] is True

    report, questions, approved = _memory_sources(client, couple, room_id)
    assert edited not in report and edited not in questions and edited not in approved

    _approve(client, bassem, memory["id"])
    report, questions, _ = _memory_sources(client, couple, room_id)
    assert edited in report and edited in questions


def test_private_and_archived_memories_stay_hidden_from_the_partner(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    private = _create(client, aya, PRIVATE, room_id, scope="private")
    archived = _create(client, aya, ARCHIVED, room_id)
    assert client.patch(
        f"/api/memories/{archived['id']}", headers=aya, json={"archived": True}
    ).status_code == 200

    theirs = _list(client, bassem)
    assert private["id"] not in theirs
    assert archived["id"] not in theirs

    body = client.get("/api/memories", headers=bassem).text
    assert PRIVATE not in body
    assert ARCHIVED not in body


def test_pending_offer_stays_out_of_summary_surfaces(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    _create(client, aya, OFFER, room_id)

    for path in (f"/api/rooms/{room_id}", "/api/overview", "/api/activity"):
        response = client.get(path, headers=bassem)
        assert response.status_code == 200, path
        assert OFFER not in response.text, f"pending offer appeared in {path}"


def test_offer_respects_scope_room_and_unlock_filters(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    memory = _create(client, aya, OFFER, room_id)

    assert _list(client, bassem, scope="shared")[memory["id"]]["awaiting_my_approval"] is True
    assert memory["id"] not in _list(client, bassem, scope="private")
    assert memory["id"] in _list(client, bassem, room_id=room_id)
    assert memory["id"] not in _list(
        client, bassem, room_id=couple["rooms"]["Future Plans"]["id"]
    )

    # The list still needs an unlocked profile: a plain token sees nothing.
    locked = client.get("/api/memories", headers=couple["headers"]["Bassem"])
    assert locked.status_code == 403
    assert OFFER not in locked.text


def test_stale_saved_flag_never_promotes_a_half_approved_memory(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["Communication Issues"]["id"]
    memory = _create(client, aya, OFFER, room_id)

    # Only the partner's approval, with a stale "saved" status left behind.
    with SessionLocal() as db:
        stored = db.get(Memory, memory["id"])
        stored.approvals = [couple["profiles"]["Bassem"]["id"]]
        stored.status = "saved"
        db.commit()

    report, questions, approved = _memory_sources(client, couple, room_id)
    assert OFFER not in report and OFFER not in questions and OFFER not in approved
