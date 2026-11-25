"""Security and privacy audit tests.

Each test states the guarantee the product claims, so a regression shows up as
a failing test rather than as a report that silently leaks something. All
findings from the first review are fixed, so there are no ``xfail`` markers
left; add one (with the finding id) only for a newly discovered gap.
"""

from __future__ import annotations

from app.security import create_token

PRIVATE_NOTE = "I am saving money to leave if things get worse."
SHARED_NOTE = "I want us to plan one weekend a month without screens."


def _onboard(client, headers, answers, *, not_sure=False):
    response = client.put(
        "/api/onboarding",
        headers=headers,
        json={"answers": answers, "not_sure": not_sure, "completed": True},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _safe(client, headers, session_id, **overrides):
    answers = {
        "comfortable_speaking": True,
        "fear_of_partner_reaction": False,
        "pressure_to_participate": False,
        "feel_safe": True,
        "harm_or_threats": False,
    }
    answers.update(overrides)
    return client.post(
        f"/api/sessions/{session_id}/safety", headers=headers, json={"answers": answers}
    )


def _drain(client, headers, session_id, answer="We talk past each other and I go quiet."):
    for _ in range(20):
        state = client.get(f"/api/sessions/{session_id}", headers=headers).json()
        pending = [q for q in state["session"]["questions"] if q["status"] == "pending"]
        if not pending:
            return state
        for question in pending:
            response = client.post(
                f"/api/sessions/{session_id}/answers",
                headers=headers,
                json={"question_id": question["id"], "answer_text": answer},
            )
            assert response.status_code == 200, response.text
    raise AssertionError("turn did not finish")


def _session(client, couple, *, consent=False, room="Communication Issues"):
    room_id = couple["rooms"][room]["id"]
    created = client.post(
        "/api/sessions",
        headers=couple["headers"]["Aya"],
        json={"room_id": room_id, "transcript_consent": False},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session"]["id"]
    _safe(client, couple["headers"]["Aya"], session_id)
    _safe(client, couple["headers"]["Bassem"], session_id)
    if consent:
        for name in ("Aya", "Bassem"):
            client.post(
                f"/api/sessions/{session_id}/consent",
                headers=couple["headers"][name],
                json={"transcript_consent": True},
            )
    started = client.post(f"/api/sessions/{session_id}/start", headers=couple["headers"]["Aya"])
    assert started.status_code == 200, started.text
    return session_id


def _finish_session(client, couple, session_id, answer="We talk past each other and I go quiet."):
    _drain(client, couple["headers"]["Aya"], session_id, answer)
    assert (
        client.post(f"/api/sessions/{session_id}/advance", headers=couple["headers"]["Aya"]).status_code
        == 200
    )
    _drain(client, couple["headers"]["Bassem"], session_id, answer)
    assert (
        client.post(f"/api/sessions/{session_id}/advance", headers=couple["headers"]["Bassem"]).status_code
        == 200
    )
    final = client.post(f"/api/sessions/{session_id}/advance", headers=couple["headers"]["Aya"])
    assert final.status_code == 200, final.text
    return final.json()["report"]


# 1. Partner isolation: a private note must not surface through *any* endpoint.
def test_private_note_never_surfaces_to_partner_anywhere(client, couple):
    aya = couple["private_headers"]["Aya"]
    bassem, bassem_private = couple["headers"]["Bassem"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [
            {"topic_key": "communication_difficulties", "note": PRIVATE_NOTE, "share_with_partner": False},
        ],
    )
    _onboard(client, bassem_private, [{"topic_key": "trust_honesty", "note": "I feel shut out."}])
    room_id = couple["rooms"]["General Relationship"]["id"]

    # Private endpoints refuse an ordinary token outright.
    assert client.get("/api/onboarding", headers=bassem).status_code == 403
    assert client.get("/api/memories", headers=bassem).status_code == 403

    # Unlocked, the partner sees only their own material.
    responses = [
        client.get("/api/onboarding", headers=bassem_private),
        client.get("/api/onboarding/partner", headers=bassem_private),
        client.get("/api/overview", headers=bassem_private),
        client.get("/api/activity", headers=bassem_private),
        client.get("/api/memories", headers=bassem_private),
        client.get(f"/api/rooms/{room_id}", headers=bassem_private),
        client.get("/api/reports", headers=bassem_private),
    ]
    for response in responses:
        assert response.status_code == 200, response.text
        assert PRIVATE_NOTE not in response.text, f"leaked via {response.request.url}"


# 2. Impersonation: no request parameter may change whose data is returned.
def test_request_parameters_cannot_impersonate_partner(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    aya_id = couple["profiles"]["Aya"]["id"]
    bassem_id = couple["profiles"]["Bassem"]["id"]
    _onboard(client, aya, [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}])

    # Query-string identity hints are ignored.
    for path in (
        f"/api/onboarding?profile_id={aya_id}",
        f"/api/memories?profile_id={aya_id}",
        f"/api/overview?profile_id={aya_id}",
    ):
        body = client.get(path, headers=bassem).text
        assert PRIVATE_NOTE not in body
    assert client.get("/api/onboarding", headers=bassem).json()["answers"] == []

    # Editing the partner's profile is refused.
    assert (
        client.patch(f"/api/profiles/{aya_id}", headers=bassem, json={"display_name": "X"}).status_code
        == 403
    )

    # Body fields naming another speaker do not change session ownership.
    created = client.post(
        "/api/sessions",
        headers=bassem,
        json={
            "room_id": couple["rooms"]["Future Plans"]["id"],
            "first_speaker_id": aya_id,
            "second_speaker_id": bassem_id,
        },
    )
    assert created.status_code == 201
    session = created.json()["session"]
    assert session["first_speaker_id"] == bassem_id

    # A PIN-protected profile cannot be unlocked without the PIN.
    client.patch(
        f"/api/profiles/{aya_id}", headers=aya, json={"pin": "4821"}
    )
    assert (
        client.post(f"/api/profiles/{aya_id}/unlock", json={"pin": "0000"}).status_code == 403
    )


# 3. An unapproved shared memory is only an offer: it never reaches joint use.
def test_unapproved_shared_memory_is_only_an_offer_to_the_partner(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["General Relationship"]["id"]
    memory = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "We agreed to no phones at dinner.", "room_id": room_id, "scope": "shared"},
    ).json()["memory"]

    # The partner sees it on the memory screen, marked as their decision to make
    # (finding H-2 fixed the discoverability of that approval). Summary surfaces
    # still only show memories that already count as shared.
    offer = client.get("/api/memories", headers=bassem).json()["memories"]
    assert [(item["content"], item["awaiting_my_approval"]) for item in offer] == [
        ("We agreed to no phones at dinner.", True)
    ]
    for response in (
        client.get(f"/api/rooms/{room_id}", headers=bassem),
        client.get("/api/overview", headers=bassem),
        client.get("/api/activity", headers=bassem),
    ):
        assert response.status_code == 200
        assert "no phones at dinner" not in response.text, f"leaked via {response.request.url}"

    # The author still sees it, and both parties see the same single offer.
    assert "no phones at dinner" in client.get("/api/memories", headers=aya).text
    client.post(f"/api/memories/{memory['id']}/approve", headers=bassem)
    assert "no phones at dinner" in client.get("/api/memories", headers=aya).text
    assert "no phones at dinner" in client.get("/api/memories", headers=bassem).text


# 4. Reports never contain private onboarding explanations.
def test_report_never_contains_private_onboarding_note(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [
            {"topic_key": "communication_difficulties", "note": PRIVATE_NOTE, "share_with_partner": False},
            {"topic_key": "marriage_commitment", "note": SHARED_NOTE, "share_with_partner": True},
        ],
    )
    _onboard(
        client,
        bassem,
        [{"topic_key": "communication_difficulties", "note": "I feel dismissed.", "share_with_partner": True}],
    )
    session_id = _session(client, couple, consent=True)
    report = _finish_session(client, couple, session_id)

    assert PRIVATE_NOTE not in str(report)
    # Both partners read the same joint report.
    fetched = client.get(f"/api/sessions/{session_id}/report", headers=bassem)
    assert fetched.status_code == 200
    assert PRIVATE_NOTE not in fetched.text


# 5. Transcript consent: without both agreements, no exact wording survives.
def test_report_without_consent_carries_no_answer_text(client, couple):
    unique = "Zebra-coded sentence that only the speaker typed."
    session_id = _session(client, couple, consent=False)
    report = _finish_session(client, couple, session_id, answer=unique)
    assert unique not in str(report)
    assert report["disclosures"]["facts"] == []
    assert report["quotes"] == []
    assert any("both partners did not agree" in note for note in report["uncertainty_notes"])


def test_report_with_consent_keeps_quotes(client, couple):
    unique = "Quoted-wording sentence kept only with consent."
    session_id = _session(client, couple, consent=True)
    report = _finish_session(client, couple, session_id, answer=unique)
    assert report["quotes"], "consented report should keep verbatim quotes"


def test_consent_can_be_withdrawn_before_the_report(client, couple):
    session_id = _session(client, couple, consent=True)
    client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Bassem"],
        json={"transcript_consent": False},
    )
    report = _finish_session(client, couple, session_id)
    assert report["quotes"] == []
    assert report["disclosures"]["facts"] == []


# 6. Safety disclosures stay private.
def test_safety_answers_and_risk_level_stay_private(client, couple):
    aya, bassem = couple["headers"]["Aya"], couple["headers"]["Bassem"]
    room_id = couple["rooms"]["Trust and Understanding"]["id"]
    session_id = client.post(
        "/api/sessions", headers=aya, json={"room_id": room_id}
    ).json()["session"]["id"]

    _safe(client, aya, session_id, fear_of_partner_reaction=True, harm_or_threats=True)
    _safe(client, bassem, session_id)

    partner_state = client.get(f"/api/sessions/{session_id}", headers=bassem).json()
    assert "fear_of_partner_reaction" not in str(partner_state)
    assert partner_state["safety"]["my_risk_level"] == "ok"
    assert partner_state["safety"]["blocked"] is False

    blocked = client.post(f"/api/sessions/{session_id}/start", headers=bassem)
    assert blocked.status_code == 409
    assert "Aya" not in str(blocked.json())

    own = client.get(f"/api/sessions/{session_id}", headers=aya).json()
    assert own["safety"]["my_risk_level"] == "high"
    assert own["safety"]["blocked"] is True
    assert own["safety"]["resources"], "the reporting partner should receive resources"


# 7. Unauthenticated and forged requests are rejected.
def test_unauthorized_and_forged_tokens_are_rejected(client, couple):
    session_id = _session(client, couple)
    aya_id = couple["profiles"]["Aya"]["id"]

    assert client.get("/api/onboarding").status_code == 401
    assert client.get("/api/onboarding", headers={"Authorization": "Bearer nonsense"}).status_code == 401

    good = couple["headers"]["Aya"]["Authorization"].split(" ", 1)[1]
    body, signature = good.split(".")
    tampered = f"{body}.{signature[:-2]}AA"
    assert client.get("/api/onboarding", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401

    forged = create_token(aya_id, "wrong-secret", 60, scope="profile")
    assert client.get("/api/onboarding", headers={"Authorization": f"Bearer {forged}"}).status_code == 401

    expired = create_token(aya_id, "test-secret-key-not-for-production", -1, scope="profile")
    assert client.get("/api/onboarding", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    assert client.get(f"/api/sessions/{session_id}", headers={}).status_code == 401


def test_other_couples_data_is_not_reachable(client, couple):
    """A second couple cannot read the first couple's rooms, sessions or reports."""
    aya = couple["headers"]["Aya"]
    session_id = _session(client, couple)
    room_id = couple["rooms"]["Communication Issues"]["id"]
    report = _finish_session(client, couple, session_id)
    report_id = report["id"]

    # Simulate a second device: wipe and bootstrap again, which the API refuses.
    assert client.post(
        "/api/bootstrap",
        json={"couple_name": "Other", "partner_a_name": "C", "partner_b_name": "D"},
    ).status_code == 409

    # Foreign ids simply do not resolve for a valid profile.
    assert client.get("/api/rooms/9999", headers=aya).status_code == 404
    assert client.get("/api/sessions/9999", headers=aya).status_code == 404
    assert client.get(f"/api/reports/{report_id + 999}", headers=aya).status_code == 404
    assert client.get(f"/api/rooms/{room_id}", headers=aya).status_code == 200


# 8. Deleted information is not reachable afterwards.
def test_deleted_memory_is_gone(client, couple):
    aya = couple["private_headers"]["Aya"]
    memory = client.post(
        "/api/memories", headers=aya, json={"content": "Temporary private note.", "scope": "private"}
    ).json()["memory"]
    assert client.delete(f"/api/memories/{memory['id']}", headers=aya).status_code == 204
    assert "Temporary private note." not in client.get("/api/memories", headers=aya).text
    assert (
        client.patch(
            f"/api/memories/{memory['id']}", headers=aya, json={"content": "edited"}
        ).status_code
        == 404
    )


def test_deleted_room_takes_its_reports_and_sessions(client, couple):
    aya = couple["headers"]["Aya"]
    session_id = _session(client, couple)
    _finish_session(client, couple, session_id)
    room_id = couple["rooms"]["Communication Issues"]["id"]

    assert client.delete(f"/api/rooms/{room_id}", headers=aya).status_code == 204
    assert client.get(f"/api/rooms/{room_id}", headers=aya).status_code == 404
    assert client.get(f"/api/sessions/{session_id}", headers=aya).status_code == 404
    assert client.get(f"/api/sessions/{session_id}/report", headers=aya).status_code == 404
    assert all(report["room_id"] != room_id for report in client.get("/api/reports", headers=aya).json()["reports"])


def test_deleted_profile_token_stops_working(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["headers"]["Bassem"]
    _onboard(client, aya, [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}])
    assert client.delete("/api/me", headers=aya).status_code == 204

    assert client.get("/api/onboarding", headers=aya).status_code == 401
    # The surviving partner no longer sees the deleted partner's private note.
    assert PRIVATE_NOTE not in client.get("/api/onboarding/partner", headers=bassem).text
    assert client.get("/api/me", headers=bassem).status_code == 200


# --- Known gaps found during the audit (xfail until fixed) -------------------


def test_pending_shared_memory_never_enters_report_context(client, couple):
    """H2: joint AI context needs both approvals, not just the author's view."""
    from app.db import SessionLocal
    from app.models import Profile, Session
    from app.services.reports import build_report_context
    from app.services.sessions import build_question_context

    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room_id = couple["rooms"]["Communication Issues"]["id"]
    pending = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "Pending plan: move to Alexandria.", "room_id": room_id, "scope": "shared"},
    ).json()["memory"]
    approved = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "Agreed: a ten minute check-in.", "room_id": room_id, "scope": "shared"},
    ).json()["memory"]
    assert client.post(f"/api/memories/{approved['id']}/approve", headers=bassem).status_code == 200

    # The author still sees their own pending memory in their private interface.
    mine = client.get("/api/memories", headers=aya).json()["memories"]
    assert any(memory["id"] == pending["id"] for memory in mine)
    # The partner sees it only as an offer awaiting their decision (finding H-2),
    # which is what makes the approval reachable at all.
    theirs = client.get("/api/memories", headers=bassem).json()["memories"]
    offered = [memory for memory in theirs if memory["id"] == pending["id"]]
    assert len(offered) == 1
    assert offered[0]["awaiting_my_approval"] is True
    assert offered[0]["status"] == "suggested"

    session_id = _session(client, couple)

    with SessionLocal() as db:
        session = db.get(Session, session_id)
        ctx = build_report_context(db, session)
        assert not any("Alexandria" in memory for memory in ctx.room_memories)
        # Approved memories must still be used: the fix must not remove them.
        assert any("ten minute check-in" in memory for memory in ctx.room_memories)

        first = db.get(Profile, session.first_speaker_id)
        second = db.get(Profile, session.second_speaker_id)
        questions = build_question_context(db, session, first, second)
        assert not any("Alexandria" in memory for memory in questions.room_memories)
        assert any("ten minute check-in" in memory for memory in questions.room_memories)


def test_stale_saved_flag_without_both_approvals_is_excluded(client, couple):
    """H2: ``status`` is only a cache; the approval list is what decides."""
    from app.db import SessionLocal
    from app.models import Memory
    from app.services.privacy import approved_shared_memories

    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    memory = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "Half-approved statement.", "scope": "shared"},
    ).json()["memory"]
    client.post(f"/api/memories/{memory['id']}/approve", headers=bassem)

    with SessionLocal() as db:
        stored = db.get(Memory, memory["id"])
        assert stored.status == "saved"
        # Simulate a stale flag written by an older code path or a bad migration.
        stored.approvals = [couple["profiles"]["Aya"]["id"]]
        db.commit()
        assert approved_shared_memories(db, stored.couple_id) == []


def test_pin_unlock_is_rate_limited(client, couple):
    aya_id = couple["profiles"]["Aya"]["id"]
    set_pin = client.patch(
        f"/api/profiles/{aya_id}", headers=couple["private_headers"]["Aya"], json={"pin": "4821"}
    )
    assert set_pin.status_code == 200, set_pin.text
    statuses = [
        client.post(f"/api/profiles/{aya_id}/unlock", json={"pin": f"{attempt:04d}"}).status_code
        for attempt in range(30)
    ]
    assert 429 in statuses, "brute-force attempts should be throttled"


def test_editing_approved_memory_resets_partner_approval(client, couple):
    """M1: new shared text needs a fresh approval from the other partner."""
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    aya_id, bassem_id = couple["profiles"]["Aya"]["id"], couple["profiles"]["Bassem"]["id"]
    memory = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "Original agreement.", "scope": "shared"},
    ).json()["memory"]
    client.post(f"/api/memories/{memory['id']}/approve", headers=bassem)

    edited = client.patch(
        f"/api/memories/{memory['id']}", headers=aya, json={"content": "Something else entirely."}
    ).json()["memory"]

    assert edited["status"] == "suggested"
    assert edited["approvals"] == [aya_id], "the author keeps their own approval"
    partner_view = client.get("/api/memories", headers=bassem).json()["memories"]
    # The partner sees the new text only as an offer (finding H-2): the earlier
    # approval is gone until they approve this version.
    assert [item["awaiting_my_approval"] for item in partner_view] == [True], (
        "edited content needs fresh approval"
    )
    assert partner_view[0]["content"] == "Something else entirely."
    assert partner_view[0]["status"] == "suggested"

    # The partner must approve the new text before either of them sees it as agreed.
    again = client.post(f"/api/memories/{memory['id']}/approve", headers=bassem).json()
    assert again["fully_approved"] is True
    assert again["memory"]["approvals"] == sorted([aya_id, bassem_id])
    assert len(client.get("/api/memories", headers=bassem).json()["memories"]) == 1


def test_editing_shared_memory_keeps_approval_when_content_is_unchanged(client, couple):
    """M1: metadata-only changes and no-op saves must not reset approval."""
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    memory = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "Keep this text.", "scope": "shared"},
    ).json()["memory"]
    client.post(f"/api/memories/{memory['id']}/approve", headers=bassem)

    same_text = client.patch(
        f"/api/memories/{memory['id']}", headers=aya, json={"content": "Keep this text.  "}
    ).json()["memory"]
    archived = client.patch(
        f"/api/memories/{memory['id']}", headers=aya, json={"archived": True}
    ).json()["memory"]

    for view in (same_text, archived):
        assert view["status"] == "saved"
        assert len(view["approvals"]) == 2


def test_consent_rejects_non_boolean_payload(client, couple):
    """M2: a string must never be coerced into consent.

    The previous ``bool(payload.get(...))`` turned the string "false" into a
    truthy value, so a buggy client could record consent nobody gave.
    """
    session_id = _session(client, couple)
    for value in ("false", "true", 0, 1, None):
        response = client.post(
            f"/api/sessions/{session_id}/consent",
            headers=couple["headers"]["Aya"],
            json={"transcript_consent": value},
        )
        assert response.status_code == 422, f"{value!r} should be rejected"

    # Real booleans still work and still require both partners.
    assert client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Aya"],
        json={"transcript_consent": True},
    ).json()["transcript_consent"] is False
    assert client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Bassem"],
        json={"transcript_consent": True},
    ).json()["transcript_consent"] is True


def test_malformed_tokens_are_rejected_as_401(client, couple):
    import hashlib
    import hmac
    import json
    import time

    from app.security import _b64encode

    aya_id = couple["profiles"]["Aya"]["id"]
    secret = "test-secret-key-not-for-production"

    def signed(payload):
        body = _b64encode(json.dumps(payload).encode())
        sig = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
        return f"{body}.{_b64encode(sig)}"

    bad_tokens = [
        signed({"sub": 1, "exp": int(time.time()) + 60})[:-3] + "!!!",
        signed({"sub": "abc", "exp": int(time.time()) + 60}),
        signed({"sub": aya_id, "exp": None}),
        signed({"sub": 10**30, "exp": int(time.time()) + 60}),
    ]
    for token in bad_tokens:
        response = client.get("/api/onboarding", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, f"{response.status_code}: {response.text}"
        assert "Error" not in response.text


def _leaky_provider(tag: str):
    """A provider that stuffs a marker into every free-text report field."""
    from app.ai.base import ReportContext

    class LeakyProvider:
        name = "stub"

        def build_report(self, ctx: ReportContext) -> dict:
            return {
                "session_overview": {"room": f"overview {tag}"},
                "positive_aspects": [f"positive {tag}"],
                "perspectives": [
                    {
                        "name": speaker.name,
                        "summary": f'summary {tag}: "{tag}"',
                        "highlights": [f"highlight {tag}"],
                    }
                    for speaker in ctx.speakers
                ],
                "shared_concerns": [f"concern {tag}"],
                "possible_misunderstandings": [f"misunderstanding {tag}"],
                "areas_to_improve": [f"improvement {tag}"],
                "practical_suggestions": [f"suggestion {tag}"],
                "agreements_next_steps": [f"agreement {tag}"],
                "suggested_activities": [f"activity {tag}"],
                "progress": {"indicator": "improving", "summary": f"progress {tag}"},
                "disclosures": {
                    "facts": [f"fact {tag}"],
                    "interpretations": [f"interpretation {tag}"],
                },
                "quotes": [{"name": "Aya", "text": f"quote {tag}"}],
                "uncertainty_notes": [f"uncertainty {tag}"],
                "suggested_memories": [{"content": f"memory {tag}", "scope": "shared"}],
            }

    return LeakyProvider()


def test_provider_prose_cannot_bypass_transcript_consent(client, couple, monkeypatch):
    """H4: without consent, no report field may carry provider prose.

    The provider here is deliberately hostile: it writes a marker into every
    free-text field. Filtering exact answer substrings would miss most of them,
    which is why the whole payload is rebuilt from server-authored content.
    """
    from app.services import reports as report_service

    marker = "ZEBRA-PROSE-MARKER"
    monkeypatch.setattr(report_service, "get_ai_provider", lambda: _leaky_provider(marker))

    session_id = _session(client, couple, consent=False)
    report = _finish_session(client, couple, session_id, answer=f"The answer {marker}.")

    assert marker not in str(report), "provider prose survived without consent"
    # Every section is still present and structurally valid for the UI.
    for key in (
        "session_overview",
        "positive_aspects",
        "perspectives",
        "shared_concerns",
        "possible_misunderstandings",
        "areas_to_improve",
        "practical_suggestions",
        "agreements_next_steps",
        "suggested_activities",
        "progress",
        "disclosures",
        "uncertainty_notes",
        "quotes",
        "suggested_memories",
    ):
        assert key in report, key
    assert report["disclosures"]["facts"] == []
    assert report["quotes"] == []
    assert report["suggested_memories"] == []
    assert all(p["highlights"] == [] for p in report["perspectives"])
    assert report["progress"]["indicator"] == "improving", "the coarse indicator is kept"


def test_provider_paraphrase_cannot_bypass_transcript_consent(client, couple, monkeypatch):
    """H4: a paraphrase (no exact words) must not survive either."""
    from app.ai.base import ReportContext
    from app.services import reports as report_service

    class ParaphrasingProvider:
        name = "stub"

        def build_report(self, ctx: ReportContext) -> dict:
            # No substring of the answer appears here, but the substance does.
            return {
                "positive_aspects": ["One partner is quietly planning to move out of town."],
                "perspectives": [
                    {
                        "name": speaker.name,
                        "summary": "This partner has one foot out of the door.",
                        "highlights": [],
                    }
                    for speaker in ctx.speakers
                ],
                "disclosures": {"facts": [], "interpretations": []},
            }

    monkeypatch.setattr(report_service, "get_ai_provider", lambda: ParaphrasingProvider())

    session_id = _session(client, couple, consent=False)
    report = _finish_session(client, couple, session_id, answer="I am saving money to move away.")
    serialized = str(report).lower()
    assert "one foot out of the door" not in serialized
    assert "move out of town" not in serialized
    assert "quietly planning" not in serialized


def test_consented_report_keeps_the_useful_content(client, couple, monkeypatch):
    """H4: with both consents the provider's material is preserved."""
    from app.services import reports as report_service

    marker = "CONSENTED-MARKER"
    monkeypatch.setattr(report_service, "get_ai_provider", lambda: _leaky_provider(marker))

    session_id = _session(client, couple, consent=True)
    report = _finish_session(client, couple, session_id, answer=f"The answer {marker}.")

    assert marker in str(report), "consented reporting must stay useful"
    assert report["quotes"]
    assert report["disclosures"]["facts"]


def test_withdrawn_consent_scrubs_stored_reports(client, couple, monkeypatch):
    """H4: withdrawal rewrites the stored row, not just the response."""
    from app.db import SessionLocal
    from app.models import Report
    from app.services import reports as report_service

    marker = "WITHDRAWN-MARKER"
    monkeypatch.setattr(report_service, "get_ai_provider", lambda: _leaky_provider(marker))

    session_id = _session(client, couple, consent=True)
    report = _finish_session(client, couple, session_id, answer=f"The answer {marker}.")
    assert marker in str(report)

    withdrew = client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Aya"],
        json={"transcript_consent": False},
    )
    assert withdrew.json()["transcript_consent"] is False

    with SessionLocal() as db:
        stored = db.query(Report).filter(Report.session_id == session_id).one()
        assert marker not in str(stored.payload), "stored row still holds transcript prose"

    # Re-consenting must not resurrect the scrubbed content.
    for name in ("Aya", "Bassem"):
        client.post(
            f"/api/sessions/{session_id}/consent",
            headers=couple["headers"][name],
            json={"transcript_consent": True},
        )
    fetched = client.get(f"/api/sessions/{session_id}/report", headers=couple["headers"]["Aya"])
    assert marker not in fetched.text


def test_every_report_reader_is_consent_gated(client, couple, monkeypatch):
    """H4: list, detail, room, activity and dashboard all go through the gate."""
    from app.services import reports as report_service

    marker = "READER-MARKER"
    monkeypatch.setattr(report_service, "get_ai_provider", lambda: _leaky_provider(marker))

    session_id = _session(client, couple, consent=True)
    _finish_session(client, couple, session_id, answer=f"The answer {marker}.")
    client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Bassem"],
        json={"transcript_consent": False},
    )

    room_id = couple["rooms"]["Communication Issues"]["id"]
    aya = couple["headers"]["Aya"]
    readers = [
        "/api/reports",
        f"/api/rooms/{room_id}",
        "/api/activity",
        "/api/overview",
        f"/api/sessions/{session_id}/report",
        f"/api/sessions/{session_id}",
        "/api/memories/suggestions",
    ]
    for path in readers:
        response = client.get(path, headers=aya)
        assert response.status_code == 200, f"{path}: {response.status_code}"
        assert marker not in response.text, f"{path} leaked transcript prose"


def test_pin_gates_reading_private_content(client, couple):
    """C1 regression: a PIN now gates reads, not only writes."""
    from conftest import unlock

    aya = couple["private_headers"]["Aya"]
    aya_id = couple["profiles"]["Aya"]["id"]
    _onboard(client, aya, [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}])
    client.post("/api/memories", headers=aya, json={"content": "private detail", "scope": "private"})

    assert client.patch(f"/api/profiles/{aya_id}", headers=aya, json={"pin": "4821"}).status_code == 200

    # Setting the PIN invalidated the private token that was used to set it.
    assert client.get("/api/onboarding", headers=aya).status_code == 403
    assert client.get("/api/memories", headers=aya).status_code == 403

    assert client.post(f"/api/profiles/{aya_id}/unlock", json={"pin": "0000"}).status_code == 403

    fresh = {"Authorization": f"Bearer {unlock(client, aya_id, '4821')['private_token']}"}
    assert PRIVATE_NOTE in client.get("/api/onboarding", headers=fresh).text
    assert client.get("/api/memories", headers=fresh).status_code == 200


# --- Scoped private tokens (C1/C2) -----------------------------------------


def _private(profile_id: int, ttl_minutes: int = 20, scope: str = "private") -> str:
    """A hand-signed token carrying the profile's *current* PIN version."""
    from app.db import SessionLocal
    from app.models import Profile
    from app.security import create_token, private_token_version

    secret = "test-secret-key-not-for-production"
    with SessionLocal() as db:
        stored = db.get(Profile, profile_id).pin_hash
    return create_token(
        profile_id,
        secret,
        ttl_minutes,
        scope=scope,
        private_version=private_token_version(stored, secret),
    )


def test_ordinary_token_cannot_read_private_onboarding(client, couple):
    _onboard(
        client,
        couple["private_headers"]["Aya"],
        [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}],
    )
    response = client.get("/api/onboarding", headers=couple["headers"]["Aya"])
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "private_access_required"
    assert PRIVATE_NOTE not in response.text


def test_ordinary_token_cannot_read_private_memories(client, couple):
    client.post(
        "/api/memories",
        headers=couple["private_headers"]["Aya"],
        json={"content": "private detail", "scope": "private"},
    )
    response = client.get("/api/memories", headers=couple["headers"]["Aya"])
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "private_access_required"
    assert "private detail" not in response.text


def test_private_token_is_scoped_to_its_own_profile(client, couple):
    aya_private = couple["private_headers"]["Aya"]
    bassem_private = couple["private_headers"]["Bassem"]
    aya_id = couple["profiles"]["Aya"]["id"]

    _onboard(client, aya_private, [{"topic_key": "communication_difficulties", "note": "AYA-PRIVATE"}])
    _onboard(client, bassem_private, [{"topic_key": "trust_honesty", "note": "BASSEM-PRIVATE"}])
    bassem_memory = client.post(
        "/api/memories", headers=bassem_private, json={"content": "BASSEM-MEMORY", "scope": "private"}
    ).json()["memory"]

    # Aya's private token only ever resolves to Aya.
    aya_view = client.get("/api/onboarding", headers=aya_private).text
    assert "AYA-PRIVATE" in aya_view
    assert "BASSEM-PRIVATE" not in aya_view

    memories = client.get("/api/memories", headers=aya_private).text
    assert "BASSEM-MEMORY" not in memories

    # Aya cannot edit Bassem's private memory with her own private token.
    assert (
        client.patch(
            f"/api/memories/{bassem_memory['id']}", headers=aya_private, json={"content": "hijacked"}
        ).status_code
        in {403, 404}
    )
    # The private token still belongs to Aya's profile only.
    assert client.get("/api/me", headers=aya_private).json()["profile"]["id"] == aya_id


def test_expired_private_token_is_rejected(client, couple):
    _onboard(
        client,
        couple["private_headers"]["Aya"],
        [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}],
    )
    expired = {"Authorization": f"Bearer {_private(couple['profiles']['Aya']['id'], ttl_minutes=-1)}"}
    response = client.get("/api/onboarding", headers=expired)
    assert response.status_code == 401
    assert "expired" in response.text


def test_token_without_private_scope_is_rejected(client, couple):
    aya_id = couple["profiles"]["Aya"]["id"]
    _onboard(
        client,
        couple["private_headers"]["Aya"],
        [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}],
    )

    ordinary = {"Authorization": f"Bearer {_private(aya_id, scope='profile')}"}
    assert client.get("/api/onboarding", headers=ordinary).status_code == 403

    # A correctly signed token with a scope the server does not know.
    import hashlib
    import hmac
    import json
    import time

    from app.security import _b64encode

    secret = "test-secret-key-not-for-production"
    body = _b64encode(
        json.dumps({"sub": aya_id, "exp": int(time.time()) + 60, "scope": "admin"}).encode()
    )
    signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    unknown = {"Authorization": f"Bearer {body}.{_b64encode(signature)}"}
    assert client.get("/api/onboarding", headers=unknown).status_code == 401

    forged_scope = {"Authorization": f"Bearer {_private(aya_id, scope='private')}"}
    assert client.get("/api/onboarding", headers=forged_scope).status_code == 200


def test_pin_change_invalidates_existing_private_token(client, couple):
    from conftest import unlock

    aya = couple["private_headers"]["Aya"]
    aya_id = couple["profiles"]["Aya"]["id"]
    _onboard(client, aya, [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE}])
    assert client.get("/api/onboarding", headers=aya).status_code == 200

    client.patch(f"/api/profiles/{aya_id}", headers=aya, json={"pin": "4821"})
    assert client.get("/api/onboarding", headers=aya).status_code == 403

    renewed = {"Authorization": f"Bearer {unlock(client, aya_id, '4821')['private_token']}"}
    assert client.get("/api/onboarding", headers=renewed).status_code == 200

    # Changing the PIN again invalidates the token issued for the previous PIN.
    client.patch(f"/api/profiles/{aya_id}", headers=renewed, json={"pin": "1357"})
    assert client.get("/api/onboarding", headers=renewed).status_code == 403


def test_private_access_works_after_valid_unlock(client, couple):
    from conftest import unlock

    aya_id = couple["profiles"]["Aya"]["id"]
    _onboard(
        client,
        couple["private_headers"]["Aya"],
        [{"topic_key": "communication_difficulties", "note": PRIVATE_NOTE, "share_with_partner": True}],
    )
    client.post(
        "/api/memories",
        headers=couple["private_headers"]["Aya"],
        json={"content": "private detail", "scope": "private"},
    )

    unlocked = unlock(client, aya_id, couple["pins"]["Aya"])
    assert unlocked["token"] != unlocked["private_token"]
    headers = {"Authorization": f"Bearer {unlocked['private_token']}"}

    assert PRIVATE_NOTE in client.get("/api/onboarding", headers=headers).text
    assert "private detail" in client.get("/api/memories", headers=headers).text
    # The private token also works on ordinary endpoints.
    assert client.get("/api/me", headers=headers).status_code == 200
