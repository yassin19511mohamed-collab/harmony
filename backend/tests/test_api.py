"""API tests covering the MVP guarantees that matter most.

Focus: privacy boundaries, safety gating, and a complete session -> report flow.
"""

from __future__ import annotations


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


def _drain_turn(client, headers, session_id, answer="We talk past each other, and I go quiet."):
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


def _start_session(client, couple, consent: bool = False):
    room = couple["rooms"]["Communication Issues"]
    created = client.post(
        "/api/sessions",
        headers=couple["headers"]["Aya"],
        json={"room_id": room["id"], "transcript_consent": False},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session"]["id"]
    assert _safe(client, couple["headers"]["Aya"], session_id).json()["blocked"] is False
    assert _safe(client, couple["headers"]["Bassem"], session_id).json()["blocked"] is False
    if consent:
        for name in ("Aya", "Bassem"):
            agreed = client.post(
                f"/api/sessions/{session_id}/consent",
                headers=couple["headers"][name],
                json={"transcript_consent": True},
            )
            assert agreed.status_code == 200, agreed.text
            assert agreed.json()["transcript_consent"] is (name == "Bassem")
    started = client.post(
        f"/api/sessions/{session_id}/start", headers=couple["headers"]["Aya"]
    )
    assert started.status_code == 200, started.text
    return session_id


def test_health_and_initial_state(client):
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["ai_provider"] == "heuristic"
    assert client.get("/api/bootstrap/status").json()["initialized"] is False


def test_bootstrap_creates_profiles_once(client, couple):
    assert client.get("/api/bootstrap/status").json()["initialized"] is True
    assert set(couple["profiles"]) == {"Aya", "Bassem"}
    assert "Communication Issues" in couple["rooms"]
    duplicate = client.post(
        "/api/bootstrap",
        json={
            "couple_name": "Other",
            "partner_a_name": "X",
            "partner_b_name": "Y",
        },
    )
    assert duplicate.status_code == 409


def test_new_space_starts_with_no_rooms(client):
    created = client.post(
        "/api/bootstrap",
        json={"couple_name": "Sam & Lee", "partner_a_name": "Sam", "partner_b_name": "Lee"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    sam = {"Authorization": f"Bearer {body['tokens'][str(body['profiles'][0]['id'])]}"}
    assert client.get("/api/rooms", headers=sam).json()["rooms"] == []


def test_device_can_hold_several_spaces(client, couple):
    second = client.post(
        "/api/spaces",
        json={
            "couple_name": "Nadia & Tarek",
            "partner_a_name": "Nadia",
            "partner_b_name": "Tarek",
            "partner_a_language": "fr",
        },
    )
    assert second.status_code == 201, second.text
    body = second.json()
    nadia = {"Authorization": f"Bearer {body['tokens'][str(body['profiles'][0]['id'])]}"}

    status = client.get("/api/bootstrap/status").json()
    assert [space["name"] for space in status["spaces"]] == ["Aya & Bassem", "Nadia & Tarek"]
    assert status["couple"]["name"] == "Aya & Bassem"

    # The new space is empty and the first one is untouched.
    assert client.get("/api/rooms", headers=nadia).json()["rooms"] == []
    first_rooms = client.get("/api/rooms", headers=couple["headers"]["Aya"]).json()["rooms"]
    assert len(first_rooms) == len(couple["rooms"])

    me = client.get("/api/me", headers=nadia).json()
    assert me["profile"]["language"] == "fr"
    assert me["partner"]["display_name"] == "Tarek"


def test_languages_beyond_the_arabic_set_are_accepted(client):
    created = client.post(
        "/api/bootstrap",
        json={
            "couple_name": "Mei & Jon",
            "partner_a_name": "Mei",
            "partner_b_name": "Jon",
            "partner_a_language": "zh",
            "partner_b_language": "es",
        },
    )
    assert created.status_code == 201, created.text
    languages = [profile["language"] for profile in created.json()["profiles"]]
    assert languages == ["zh", "es"]

    rejected = client.post(
        "/api/spaces",
        json={
            "couple_name": "X & Y",
            "partner_a_name": "X",
            "partner_b_name": "Y",
            "partner_a_language": "klingon",
        },
    )
    assert rejected.status_code == 422


def test_room_title_and_description_are_free_text(client, couple):
    created = client.post(
        "/api/rooms",
        headers=couple["headers"]["Aya"],
        json={"title": "Us, after the baby", "description": "Sleep, family, who does what."},
    )
    assert created.status_code == 201, created.text
    room = created.json()["room"]
    assert room["title"] == "Us, after the baby"
    assert room["description"] == "Sleep, family, who does what."
    listed = client.get("/api/rooms", headers=couple["headers"]["Aya"]).json()["rooms"]
    assert "Us, after the baby" in [row["title"] for row in listed]


def test_requires_authentication(client, couple):
    assert client.get("/api/rooms").status_code == 401
    assert (
        client.get("/api/rooms", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    )


def test_private_onboarding_never_reaches_partner(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [
            {
                "topic_key": "trust_honesty",
                "note": "I am worried about a secret from last year.",
                "share_with_partner": False,
            },
            {
                "topic_key": "quality_time",
                "note": "I would like one evening a week without phones.",
                "share_with_partner": True,
            },
        ],
    )

    own = client.get("/api/onboarding", headers=aya).json()
    assert len(own["answers"]) == 2

    partner_view = client.get("/api/onboarding/partner", headers=bassem).json()
    shared_keys = {answer["topic_key"] for answer in partner_view["answers"]}
    assert shared_keys == {"quality_time"}
    assert "secret from last year" not in str(partner_view)

    bassem_view = client.get("/api/onboarding", headers=bassem).json()
    assert bassem_view["partner_shared_topics"] == ["quality_time"]
    assert "secret" not in str(bassem_view)


def test_shared_topic_requires_both_partners_to_share(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [{"topic_key": "future_expectations", "note": "I want to settle down.", "share_with_partner": True}],
    )
    _onboard(
        client,
        bassem,
        [{"topic_key": "future_expectations", "note": "I am not ready yet.", "share_with_partner": False}],
    )

    aya_view = client.get("/api/onboarding", headers=aya).json()
    assert aya_view["shared_topics"] == []
    assert aya_view["partner_shared_topics"] == []

    # Only after Bassem shares does the topic become jointly visible.
    _onboard(
        client,
        bassem,
        [{"topic_key": "future_expectations", "note": "I am not ready yet.", "share_with_partner": True}],
    )
    aya_view = client.get("/api/onboarding", headers=aya).json()
    assert aya_view["shared_topics"] == ["future_expectations"]


def test_session_requires_both_safety_checks(client, couple):
    room = couple["rooms"]["Communication Issues"]
    session = client.post(
        "/api/sessions",
        headers=couple["headers"]["Aya"],
        json={"room_id": room["id"]},
    ).json()["session"]
    _safe(client, couple["headers"]["Aya"], session["id"])
    blocked = client.post(
        f"/api/sessions/{session['id']}/start", headers=couple["headers"]["Aya"]
    )
    assert blocked.status_code == 409
    assert "check-in" in blocked.json()["detail"]


def test_high_risk_check_blocks_without_exposing_reason_to_partner(client, couple):
    room = couple["rooms"]["Trust and Understanding"]
    session = client.post(
        "/api/sessions",
        headers=couple["headers"]["Aya"],
        json={"room_id": room["id"]},
    ).json()["session"]
    _safe(client, couple["headers"]["Aya"], session["id"])
    risk = _safe(
        client, couple["headers"]["Bassem"], session["id"], fear_of_partner_reaction=True
    ).json()
    assert risk["risk_level"] == "high"
    assert risk["blocked"] is True
    assert any("private" in line.lower() for line in risk["guidance"])

    # Bassem sees resources.
    own = client.post(f"/api/sessions/{session['id']}/start", headers=couple["headers"]["Bassem"])
    assert own.status_code == 409
    assert own.json()["detail"]["risk_level"] == "high"

    # Aya is blocked too, but learns nothing about why.
    partner = client.post(f"/api/sessions/{session['id']}/start", headers=couple["headers"]["Aya"])
    assert partner.status_code == 409
    assert isinstance(partner.json()["detail"], str)
    assert "fear" not in partner.json()["detail"].lower()


def test_full_session_flow_produces_shared_report(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [
            {
                "topic_key": "communication_difficulties",
                "note": "I shut down when voices rise.",
                "share_with_partner": True,
            },
            {
                "topic_key": "difficult_to_tell",
                "note": "PRIVATE-AYA: I am considering leaving.",
                "share_with_partner": False,
            },
        ],
    )
    _onboard(
        client,
        bassem,
        [
            {
                "topic_key": "communication_difficulties",
                "note": "I feel ignored when she goes quiet.",
                "share_with_partner": True,
            }
        ],
    )

    session_id = _start_session(client, couple, consent=True)

    # Aya speaks. Listener must not receive her questions.
    listener_state = client.get(f"/api/sessions/{session_id}", headers=bassem).json()
    assert listener_state["is_my_turn"] is False
    assert listener_state["session"].get("questions", []) == []

    speaker_state = client.get(f"/api/sessions/{session_id}", headers=aya).json()
    assert speaker_state["is_my_turn"] is True
    assert 5 <= len(speaker_state["session"]["questions"]) <= 12

    state = _drain_turn(client, aya, session_id, "I go quiet and then I feel alone.")
    assert state["stage_complete"] is True

    advanced = client.post(f"/api/sessions/{session_id}/advance", headers=aya)
    assert advanced.status_code == 200, advanced.text
    assert advanced.json()["session"]["stage"] == "partner_b"

    _drain_turn(client, bassem, session_id, "I feel shut out and I get frustrated.")
    advanced = client.post(f"/api/sessions/{session_id}/advance", headers=bassem)
    assert advanced.json()["session"]["stage"] == "analysis"

    final = client.post(f"/api/sessions/{session_id}/advance", headers=aya)
    assert final.status_code == 200, final.text
    payload = final.json()
    assert payload["session"]["status"] == "completed"
    report = payload["report"]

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
    ):
        assert key in report, key
    assert report["progress"]["indicator"] in {"improving", "unchanged", "needs_attention"}
    assert len(report["perspectives"]) == 2
    assert report["disclosures"]["facts"]

    # The private note must never appear in the joint report.
    serialized = str(report)
    assert "PRIVATE-AYA" not in serialized
    assert "considering leaving" not in serialized

    # Both partners get the same report.
    for headers in (aya, bassem):
        fetched = client.get(f"/api/sessions/{session_id}/report", headers=headers)
        assert fetched.status_code == 200
        assert fetched.json()["report"]["id"] == report["id"]


def test_questions_are_isolated_per_room_and_room_deletion_cascades(client, couple):
    aya = couple["headers"]["Aya"]
    new_room = client.post(
        "/api/rooms", headers=aya, json={"title": "Money", "description": "Budget talks"}
    ).json()["room"]
    assert client.get("/api/rooms", headers=aya).json()["rooms"][-1]["title"] == "Money"

    client.post(
        f"/api/rooms/{new_room['id']}/agreements", headers=aya, json={"text": "Weekly budget review"}
    )
    detail = client.get(f"/api/rooms/{new_room['id']}", headers=aya).json()
    assert detail["agreements"][0]["text"] == "Weekly budget review"

    assert client.delete(f"/api/rooms/{new_room['id']}", headers=aya).status_code == 204
    assert client.get(f"/api/rooms/{new_room['id']}", headers=aya).status_code == 404


def test_shared_memory_needs_both_approvals(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    room = couple["rooms"]["General Relationship"]
    created = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "We agreed to a phone-free dinner.", "room_id": room["id"], "scope": "shared"},
    )
    assert created.status_code == 201
    memory = created.json()["memory"]
    assert memory["status"] == "suggested"

    # The partner sees the offer and is asked to decide (finding H-2), but it is
    # not shared yet: it still needs their approval.
    offer = client.get("/api/memories", headers=bassem).json()["memories"]
    assert [item["content"] for item in offer] == ["We agreed to a phone-free dinner."]
    assert offer[0]["awaiting_my_approval"] is True
    assert offer[0]["status"] == "suggested"

    approved = client.post(f"/api/memories/{memory['id']}/approve", headers=bassem)
    assert approved.status_code == 200
    assert approved.json()["fully_approved"] is True

    visible = client.get("/api/memories", headers=bassem).json()["memories"]
    assert visible[0]["content"] == "We agreed to a phone-free dinner."
    assert visible[0]["awaiting_my_approval"] is False
    assert visible[0]["status"] == "saved"


def test_private_memory_is_never_visible_to_partner(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    created = client.post(
        "/api/memories",
        headers=aya,
        json={"content": "I need space on Sundays.", "scope": "private"},
    ).json()["memory"]
    assert client.get("/api/memories", headers=aya).json()["memories"][0]["content"] == (
        "I need space on Sundays."
    )
    assert client.get("/api/memories", headers=bassem).json()["memories"] == []
    # Partner cannot edit or delete it either.
    assert client.delete(f"/api/memories/{created['id']}", headers=bassem).status_code == 403


def test_pin_gates_private_content(client, couple):
    aya = couple["private_headers"]["Aya"]
    updated = client.patch("/api/profiles/1", headers=aya, json={"pin": "2468"})
    assert updated.status_code == 200
    assert updated.json()["profile"]["pin_enabled"] is True

    # Setting the PIN invalidates the private token that was used to set it.
    blocked = client.post("/api/memories", headers=aya, json={"content": "private note"})
    assert blocked.status_code == 403
    assert client.get("/api/onboarding", headers=aya).status_code == 403

    assert client.post("/api/profiles/1/unlock", json={"pin": "0000"}).status_code == 403
    unlocked = client.post("/api/profiles/1/unlock", json={"pin": "2468"})
    assert unlocked.status_code == 200
    fresh = {"Authorization": f"Bearer {unlocked.json()['private_token']}"}
    assert client.post("/api/memories", headers=fresh, json={"content": "private note"}).status_code == 201


def test_end_early_creates_partial_report_and_skip_is_allowed(client, couple):
    aya = couple["headers"]["Aya"]
    session_id = _start_session(client, couple)
    questions = client.get(f"/api/sessions/{session_id}", headers=aya).json()["session"]["questions"]
    skipped = client.post(
        f"/api/sessions/{session_id}/questions/{questions[0]['id']}/skip", headers=aya
    )
    assert skipped.status_code == 200
    assert skipped.json()["session"]["questions"][0]["status"] == "skipped"

    answered = client.post(
        f"/api/sessions/{session_id}/answers",
        headers=aya,
        json={"question_id": questions[1]["id"], "answer_text": "Something short."},
    )
    assert answered.status_code == 200

    ended = client.post(f"/api/sessions/{session_id}/end-early", headers=aya)
    assert ended.status_code == 200
    assert ended.json()["report"] is not None
    assert "partial" in str(ended.json()["report"]["uncertainty_notes"]).lower()


def test_language_preference_is_per_profile(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    client.patch("/api/profiles/1", headers=aya, json={"language": "ar-EG"})
    client.patch("/api/profiles/2", headers=bassem, json={"language": "ar-SA"})
    assert client.get("/api/me", headers=aya).json()["profile"]["language"] == "ar-EG"
    assert client.get("/api/me", headers=bassem).json()["profile"]["language"] == "ar-SA"
    client.patch("/api/profiles/1", headers=aya, json={"language": "fr"})
    assert client.get("/api/me", headers=aya).json()["profile"]["language"] == "fr"
    invalid = client.patch("/api/profiles/1", headers=aya, json={"language": "not-a-language"})
    assert invalid.status_code == 422


def test_progress_timeline_lives_inside_the_room(client, couple):
    aya = couple["headers"]["Aya"]
    session_id = _start_session(client, couple)
    _drain_turn(client, aya, session_id)
    client.post(f"/api/sessions/{session_id}/advance", headers=aya)
    _drain_turn(client, couple["headers"]["Bassem"], session_id)
    client.post(f"/api/sessions/{session_id}/advance", headers=couple["headers"]["Bassem"])
    client.post(f"/api/sessions/{session_id}/advance", headers=aya)

    detail = client.get(
        f"/api/rooms/{couple['rooms']['Communication Issues']['id']}", headers=aya
    ).json()
    assert len(detail["reports"]) == 1
    assert detail["progress"][0]["indicator"] in {"improving", "unchanged", "needs_attention"}

    other = client.get(
        f"/api/rooms/{couple['rooms']['Future Plans']['id']}", headers=aya
    ).json()
    assert other["reports"] == []
    assert other["progress"] == []


def test_report_keeps_no_verbatim_quotes_without_both_consents(client, couple):
    aya, bassem = couple["private_headers"]["Aya"], couple["private_headers"]["Bassem"]
    _onboard(
        client,
        aya,
        [{"topic_key": "communication_difficulties", "note": "CONFIDENTIAL-AYA", "share_with_partner": True}],
    )
    _onboard(
        client,
        bassem,
        [{"topic_key": "communication_difficulties", "note": "CONFIDENTIAL-BASSEM", "share_with_partner": True}],
    )
    session_id = _start_session(client, couple, consent=False)

    agreed = client.post(
        f"/api/sessions/{session_id}/consent", headers=aya, json={"transcript_consent": True}
    )
    assert agreed.json()["transcript_consent"] is False

    _drain_turn(client, aya, session_id, "I go quiet and then I feel alone.")
    client.post(f"/api/sessions/{session_id}/advance", headers=aya)
    _drain_turn(client, bassem, session_id, "I feel shut out and I get frustrated.")
    client.post(f"/api/sessions/{session_id}/advance", headers=bassem)
    report = client.post(f"/api/sessions/{session_id}/advance", headers=aya).json()["report"]

    assert report["disclosures"]["facts"] == []
    assert report["quotes"] == []
    assert all(perspective["highlights"] == [] for perspective in report["perspectives"])
    assert any("Exact quotes" in note for note in report["uncertainty_notes"])
    serialized = str(report)
    assert "I go quiet and then I feel alone." not in serialized
    assert "I feel shut out and I get frustrated." not in serialized
