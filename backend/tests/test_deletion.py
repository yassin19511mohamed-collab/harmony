"""Audit finding M-1: deleting a profile must withdraw its words from reports.

Verbatim wording in a joint report requires both partners' consent, so once a
profile is deleted its consent cannot stand. These tests assert that the
consent flags are cleared, the stored payloads are rewritten, and no report,
progress or activity reader can still serve the deleted person's answers.
"""

from __future__ import annotations

import json

from conftest import STARTER_ROOMS

MARK_A = "AYA-ONLY-WORDS-I-feel-invisible-at-home"
MARK_B = "BASSEM-ONLY-WORDS-I-shut-down-and-go-quiet"
PRIVATE_NOTE = "MY-PRIVATE-NOTE-NOBODY-ELSE-SEES"

PIN_A = "8421"
PIN_B = "9315"


def _bootstrap(client):
    response = client.post(
        "/api/bootstrap",
        json={"couple_name": "Aya & Bassem", "partner_a_name": "Aya", "partner_b_name": "Bassem"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    names = {profile["display_name"]: profile["id"] for profile in data["profiles"]}
    headers = {
        name: {"Authorization": f"Bearer {data['tokens'][str(profile_id)]}"}
        for name, profile_id in names.items()
    }
    pins = {"Aya": PIN_A, "Bassem": PIN_B}
    for name, profile_id in names.items():
        created = client.post(
            f"/api/profiles/{profile_id}/pin", headers=headers[name], json={"pin": pins[name]}
        )
        assert created.status_code == 200, created.text
    private = {
        name: {
            "Authorization": "Bearer "
            + client.post(f"/api/profiles/{profile_id}/unlock", json={"pin": pins[name]})
            .json()["private_token"]
        }
        for name, profile_id in names.items()
    }
    room_ids = {}
    for room in STARTER_ROOMS:
        created = client.post("/api/rooms", headers=headers["Aya"], json=room)
        assert created.status_code == 201, created.text
        room_ids[room["title"]] = created.json()["room"]["id"]
    return names, headers, private, room_ids


def _safe(client, headers, session_id):
    answers = {
        "comfortable_speaking": True,
        "fear_of_partner_reaction": False,
        "pressure_to_participate": False,
        "feel_safe": True,
        "harm_or_threats": False,
    }
    response = client.post(
        f"/api/sessions/{session_id}/safety", headers=headers, json={"answers": answers}
    )
    assert response.status_code == 200, response.text


def _drain(client, headers, session_id, answer):
    for _ in range(20):
        state = client.get(f"/api/sessions/{session_id}", headers=headers).json()
        pending = [q for q in state["session"]["questions"] if q["status"] == "pending"]
        if not pending:
            return
        for question in pending:
            posted = client.post(
                f"/api/sessions/{session_id}/answers",
                headers=headers,
                json={"question_id": question["id"], "answer_text": answer},
            )
            assert posted.status_code == 200, posted.text
    raise AssertionError("turn did not finish")


def _consented_session(client, headers, room_id, answers=(MARK_A, MARK_B)):
    created = client.post(
        "/api/sessions",
        headers=headers["Aya"],
        json={"room_id": room_id, "transcript_consent": False},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session"]["id"]
    for name in ("Aya", "Bassem"):
        _safe(client, headers[name], session_id)
        consent = client.post(
            f"/api/sessions/{session_id}/consent",
            headers=headers[name],
            json={"transcript_consent": True},
        )
        assert consent.status_code == 200, consent.text
    started = client.post(f"/api/sessions/{session_id}/start", headers=headers["Aya"])
    assert started.status_code == 200, started.text

    _drain(client, headers["Aya"], session_id, answers[0])
    advanced = client.post(f"/api/sessions/{session_id}/advance", headers=headers["Aya"])
    assert advanced.status_code == 200
    _drain(client, headers["Bassem"], session_id, answers[1])
    advanced = client.post(f"/api/sessions/{session_id}/advance", headers=headers["Bassem"])
    assert advanced.status_code == 200
    final = client.post(f"/api/sessions/{session_id}/advance", headers=headers["Aya"])
    assert final.status_code == 200, final.text
    return session_id, final.json()["report"]["id"]


def _stored_report(session_id):
    from app.db import SessionLocal
    from app.models import Report

    with SessionLocal() as db:
        report = db.query(Report).filter(Report.session_id == session_id).first()
        return json.dumps(report.payload)


def _session_row(session_id):
    from app.db import SessionLocal
    from app.models import Session

    with SessionLocal() as db:
        session = db.get(Session, session_id)
        return (
            session.transcript_consent,
            session.transcript_consent_a,
            session.transcript_consent_b,
        )


def _readers(client, headers, session_id, report_id):
    return [
        ("report detail", f"/api/reports/{report_id}"),
        ("report list", "/api/reports"),
        ("session detail", f"/api/sessions/{session_id}"),
        ("session report", f"/api/sessions/{session_id}/report"),
        ("activity", "/api/activity"),
        ("overview", "/api/overview"),
        ("memories suggestions", "/api/memories/suggestions"),
    ]


def test_deletion_revokes_consent_and_scrubs_the_report(client):
    names, headers, private, rooms = _bootstrap(client)
    session_id, report_id = _consented_session(client, headers, rooms["Communication Issues"])

    # With both consents the words are kept, as the product promises.
    assert MARK_A in _stored_report(session_id)
    assert MARK_B in _stored_report(session_id)
    assert _session_row(session_id) == (True, True, True)

    deleted = client.delete("/api/me", headers=private["Bassem"])
    assert deleted.status_code == 204

    # Consent is withdrawn, both at partner level and in the effective flag.
    assert _session_row(session_id) == (False, True, False)

    # The stored row itself no longer holds either partner's prose.
    stored = _stored_report(session_id)
    assert MARK_A not in stored
    assert MARK_B not in stored

    survivor = headers["Aya"]
    for label, path in _readers(client, survivor, session_id, report_id):
        response = client.get(path, headers=survivor)
        assert response.status_code == 200, f"{label}: {response.status_code}"
        assert MARK_A not in response.text, f"{label} leaked Aya's words"
        assert MARK_B not in response.text, f"{label} leaked the deleted partner's words"

    # The report survives as a structure the survivor can still read.
    detail = client.get(f"/api/reports/{report_id}", headers=survivor).json()["report"]
    assert detail["session_overview"]["room"] == "Communication Issues"
    assert detail["quotes"] == []
    assert detail["progress"]["indicator"] in {"improving", "unchanged", "needs_attention"}


def test_deletion_covers_every_session_and_room(client):
    names, headers, private, rooms = _bootstrap(client)
    pairs = [
        _consented_session(client, headers, rooms["Communication Issues"]),
        _consented_session(client, headers, rooms["Communication Issues"]),
        _consented_session(client, headers, rooms["Future Plans"]),
    ]
    for session_id, _ in pairs:
        assert MARK_A in _stored_report(session_id)
        assert MARK_B in _stored_report(session_id)

    assert client.delete("/api/me", headers=private["Bassem"]).status_code == 204

    for session_id, report_id in pairs:
        assert _session_row(session_id) == (False, True, False)
        stored = _stored_report(session_id)
        assert MARK_A not in stored and MARK_B not in stored
        response = client.get(f"/api/reports/{report_id}", headers=headers["Aya"])
        assert response.status_code == 200
        assert MARK_A not in response.text and MARK_B not in response.text

    listing = client.get("/api/reports", headers=headers["Aya"]).json()["reports"]
    assert len(listing) == len(pairs)
    for report in listing:
        assert MARK_A not in json.dumps(report) and MARK_B not in json.dumps(report)


def test_survivor_keeps_account_rooms_and_private_notes(client):
    names, headers, private, rooms = _bootstrap(client)
    client.put(
        "/api/onboarding",
        headers=private["Aya"],
        json={
            "answers": [
                {"topic_key": "trust_honesty", "note": PRIVATE_NOTE, "share_with_partner": False}
            ],
            "completed": True,
        },
    )
    kept_memory = client.post(
        "/api/memories",
        headers=private["Aya"],
        json={
            "content": "MY-OWN-PRIVATE-MEMORY",
            "scope": "private",
            "room_id": rooms["Trust and Understanding"],
        },
    )
    assert kept_memory.status_code == 201
    session_id, report_id = _consented_session(client, headers, rooms["Communication Issues"])

    assert client.delete("/api/me", headers=private["Bassem"]).status_code == 204

    survivor = headers["Aya"]
    me = client.get("/api/me", headers=survivor).json()["profile"]
    assert me["display_name"] == "Aya"
    assert "MY-OWN-PRIVATE-MEMORY" in client.get("/api/memories", headers=private["Aya"]).text
    # Her private onboarding note is untouched. ``GET /api/onboarding`` itself
    # needs a partner to compare topics with, so with one profile left it
    # reports 409; the stored answer is what must survive.
    assert client.get("/api/onboarding", headers=private["Aya"]).status_code == 409
    from app.db import SessionLocal
    from app.models import OnboardingAnswer

    with SessionLocal() as db:
        notes = [
            answer.note
            for answer in db.query(OnboardingAnswer)
            .filter(OnboardingAnswer.profile_id == names["Aya"])
            .all()
        ]
    assert notes == [PRIVATE_NOTE]

    room_ids = {room["id"] for room in client.get("/api/rooms", headers=survivor).json()["rooms"]}
    assert {rooms["Communication Issues"], rooms["Trust and Understanding"]} <= room_ids
    assert client.get(f"/api/sessions/{session_id}", headers=survivor).status_code == 200

    # The deleted partner's token and private token are gone.
    assert client.get("/api/me", headers=headers["Bassem"]).status_code == 401
    assert client.get("/api/onboarding", headers=private["Bassem"]).status_code == 401

    # A new session cannot pair with a partner who no longer exists.
    alone = client.post(
        "/api/sessions", headers=survivor, json={"room_id": rooms["Communication Issues"]}
    )
    assert alone.status_code == 409


def test_deleting_the_last_profile_removes_the_couple(client):
    names, headers, private, rooms = _bootstrap(client)
    _consented_session(client, headers, rooms["General Relationship"])

    assert client.delete("/api/me", headers=private["Bassem"]).status_code == 204
    assert client.delete("/api/me", headers=private["Aya"]).status_code == 204

    status = client.get("/api/bootstrap/status").json()
    assert status["initialized"] is False
    assert status["profiles"] == []

    # A fresh start is possible again.
    rebootstrap = client.post(
        "/api/bootstrap",
        json={"couple_name": "New", "partner_a_name": "One", "partner_b_name": "Two"},
    )
    assert rebootstrap.status_code == 201
