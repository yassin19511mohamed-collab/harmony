"""Task 07A: finished sessions can be reviewed, and only reviewed.

The review view is read-only. Answers are transcript material, so a partner's
wording is only returned while both partners' consent stands (audit finding
H4); the viewer always reads their own words.
"""

from __future__ import annotations

from app.config import get_settings
from app.db import SessionLocal
from app.models import Couple, Profile
from app.security import create_token

AYA_WORDS = "I go quiet and then I feel alone."
BASSEM_WORDS = "I feel shut out when the room goes silent."
BASSEM_REFLECTION = "I understood that silence is how she protects herself."

SAFE_ANSWERS = {
    "comfortable_speaking": True,
    "fear_of_partner_reaction": False,
    "pressure_to_participate": False,
    "feel_safe": True,
    "harm_or_threats": False,
}


def _create_session(client, couple, room_title="Communication Issues", *, consent=False):
    room = couple["rooms"][room_title]
    created = client.post(
        "/api/sessions",
        headers=couple["headers"]["Aya"],
        json={"room_id": room["id"], "transcript_consent": False},
    )
    assert created.status_code == 201, created.text
    session_id = created.json()["session"]["id"]
    for name in ("Aya", "Bassem"):
        checked = client.post(
            f"/api/sessions/{session_id}/safety",
            headers=couple["headers"][name],
            json={"answers": SAFE_ANSWERS},
        )
        assert checked.status_code == 200, checked.text
    if consent:
        for name in ("Aya", "Bassem"):
            agreed = client.post(
                f"/api/sessions/{session_id}/consent",
                headers=couple["headers"][name],
                json={"transcript_consent": True},
            )
            assert agreed.status_code == 200, agreed.text
    started = client.post(f"/api/sessions/{session_id}/start", headers=couple["headers"]["Aya"])
    assert started.status_code == 200, started.text
    return session_id, room["id"]


def _drain_turn(client, headers, session_id, text, *, skip_last=False):
    """Answer every pending question; optionally skip the last one."""
    skipped = 0
    for _ in range(20):
        state = client.get(f"/api/sessions/{session_id}", headers=headers).json()
        pending = [q for q in state["session"]["questions"] if q["status"] == "pending"]
        if not pending:
            return state
        for index, question in enumerate(pending):
            last = skip_last and index == len(pending) - 1
            if last:
                response = client.post(
                    f"/api/sessions/{session_id}/questions/{question['id']}/skip",
                    headers=headers,
                )
                skipped += 1
            else:
                response = client.post(
                    f"/api/sessions/{session_id}/answers",
                    headers=headers,
                    json={"question_id": question["id"], "answer_text": text},
                )
            assert response.status_code == 200, response.text
    raise AssertionError("turn did not finish")


def _complete_session(client, couple, *, consent=False):
    """Run the four stages and return (session_id, room_id, aya_question_id)."""
    session_id, room_id = _create_session(client, couple, consent=consent)
    aya, bassem = couple["headers"]["Aya"], couple["headers"]["Bassem"]

    state = _drain_turn(client, aya, session_id, AYA_WORDS)
    aya_question_id = state["last_answered_question_id"]
    assert client.post(f"/api/sessions/{session_id}/advance", headers=aya).status_code == 200

    reflected = client.post(
        f"/api/sessions/{session_id}/comprehension",
        headers=bassem,
        json={"question_id": aya_question_id, "understood": BASSEM_REFLECTION},
    )
    assert reflected.status_code == 200, reflected.text

    _drain_turn(client, bassem, session_id, BASSEM_WORDS, skip_last=True)
    assert client.post(f"/api/sessions/{session_id}/advance", headers=bassem).status_code == 200
    final = client.post(f"/api/sessions/{session_id}/advance", headers=aya)
    assert final.status_code == 200, final.text
    assert final.json()["session"]["status"] == "completed"
    return session_id, room_id, aya_question_id


def _review(client, headers, room_id, session_id):
    return client.get(f"/api/rooms/{room_id}/sessions/{session_id}/review", headers=headers)


def _speakers(payload):
    return {speaker["name"]: speaker for speaker in payload["speakers"]}


def test_completed_session_review_hides_partner_wording_without_consent(client, couple):
    session_id, room_id, aya_question_id = _complete_session(client, couple)
    aya = couple["headers"]["Aya"]

    response = _review(client, aya, room_id, session_id)
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["read_only"] is True
    assert payload["session"]["status"] == "completed"
    assert payload["session"]["stage"] == "report"
    assert payload["room"]["title"] == "Communication Issues"
    assert payload["consent"] == {"mine": False, "partner": False, "both": False}
    assert payload["report_id"] is not None
    assert client.get(f"/api/reports/{payload['report_id']}", headers=aya).status_code == 200

    speakers = _speakers(payload)
    assert [speaker["name"] for speaker in payload["speakers"]] == ["Aya", "Bassem"]
    assert speakers["Aya"]["is_me"] is True and speakers["Bassem"]["is_me"] is False

    # The viewer reads her own words, follow-ups included.
    mine = speakers["Aya"]["questions"]
    assert any(question["kind"] == "follow_up" for question in mine)
    assert all(question["answer_text"] == AYA_WORDS for question in mine if question["status"] == "answered")
    assert not any(question["answer_withheld"] for question in mine)

    # The partner's wording stays closed, but the fact he answered does not.
    partner = speakers["Bassem"]["questions"]
    answered = [question for question in partner if question["status"] == "answered"]
    assert answered
    assert all(question["answer_text"] is None for question in answered)
    assert all(question["answer_withheld"] is True for question in answered)
    assert any(question["status"] == "skipped" for question in partner)

    # Bassem reflected on Aya's answer; the reflection is withheld from her.
    reflection = next(
        question["reflections"][0]
        for question in mine
        if question["id"] == aya_question_id
    )
    assert reflection["name"] == "Bassem"
    assert reflection["text"] is None and reflection["withheld"] is True

    serialized = str(payload)
    assert BASSEM_WORDS not in serialized
    assert BASSEM_REFLECTION not in serialized
    assert AYA_WORDS in serialized


def test_review_shows_both_partners_wording_when_both_consented(client, couple):
    session_id, room_id, aya_question_id = _complete_session(client, couple, consent=True)
    bassem = couple["headers"]["Bassem"]

    payload = _review(client, bassem, room_id, session_id).json()
    assert payload["consent"] == {"mine": True, "partner": True, "both": True}

    speakers = _speakers(payload)
    aya_questions = speakers["Aya"]["questions"]
    assert all(
        question["answer_text"] == AYA_WORDS
        for question in aya_questions
        if question["status"] == "answered"
    )
    assert all(
        question["answer_text"] == BASSEM_WORDS
        for question in speakers["Bassem"]["questions"]
        if question["status"] == "answered"
    )

    reflection = next(
        question["reflections"][0]
        for question in aya_questions
        if question["id"] == aya_question_id
    )
    assert reflection["text"] == BASSEM_REFLECTION
    assert reflection["is_me"] is True  # Bassem is reading his own reflection


def test_withdrawing_consent_hides_partner_wording_again(client, couple):
    session_id, room_id, _ = _complete_session(client, couple, consent=True)
    withdrawn = client.post(
        f"/api/sessions/{session_id}/consent",
        headers=couple["headers"]["Bassem"],
        json={"transcript_consent": False},
    )
    assert withdrawn.status_code == 200

    payload = _review(client, couple["headers"]["Aya"], room_id, session_id).json()
    assert payload["consent"]["both"] is False
    partner = _speakers(payload)["Bassem"]["questions"]
    assert all(question["answer_text"] is None for question in partner)
    assert BASSEM_WORDS not in str(payload)


def test_active_session_cannot_be_reviewed_but_can_be_resumed(client, couple):
    session_id, room_id = _create_session(client, couple)
    aya = couple["headers"]["Aya"]

    refused = _review(client, aya, room_id, session_id)
    assert refused.status_code == 409, refused.text

    state = client.get(f"/api/sessions/{session_id}", headers=aya)
    assert state.status_code == 200
    assert state.json()["is_my_turn"] is True
    assert state.json()["session"]["questions"]


def test_review_is_scoped_to_its_room_and_couple(client, couple):
    session_id, room_id, _ = _complete_session(client, couple)
    aya = couple["headers"]["Aya"]
    other_room = couple["rooms"]["Future Plans"]["id"]

    assert _review(client, aya, other_room, session_id).status_code == 404
    assert _review(client, aya, room_id, session_id + 999).status_code == 404

    with SessionLocal() as db:
        outsider = Couple(name="Other couple")
        db.add(outsider)
        db.flush()
        profile = Profile(couple_id=outsider.id, display_name="Outsider")
        db.add(profile)
        db.commit()
        outsider_id = profile.id

    token = create_token(outsider_id, get_settings().secret_key, 60, scope="profile")
    foreign = {"Authorization": f"Bearer {token}"}
    assert _review(client, foreign, room_id, session_id).status_code == 404


def test_completed_session_rejects_new_answers_and_restarts(client, couple):
    session_id, room_id, _ = _complete_session(client, couple)
    aya = couple["headers"]["Aya"]

    questions = client.get(f"/api/sessions/{session_id}", headers=aya).json()
    assert questions["session"]["status"] == "completed"

    answered = client.post(
        f"/api/sessions/{session_id}/answers",
        headers=aya,
        json={"question_id": 1, "answer_text": "A late edit."},
    )
    assert answered.status_code == 403
    skipped = client.post(f"/api/sessions/{session_id}/questions/1/skip", headers=aya)
    assert skipped.status_code == 403
    assert client.post(f"/api/sessions/{session_id}/advance", headers=aya).status_code == 409
    assert client.post(f"/api/sessions/{session_id}/start", headers=aya).status_code == 409
    assert client.post(f"/api/sessions/{session_id}/end-early", headers=aya).status_code == 409

    # Nothing changed on disk.
    after = _review(client, aya, room_id, session_id).json()
    mine = _speakers(after)["Aya"]["questions"]
    assert all(question["answer_text"] != "A late edit." for question in mine)


def test_cancelled_session_review_is_graceful(client, couple):
    session_id, room_id = _create_session(client, couple)
    aya = couple["headers"]["Aya"]
    ended = client.post(f"/api/sessions/{session_id}/end-early", headers=aya)
    assert ended.status_code == 200, ended.text
    assert ended.json()["report"] is None

    payload = _review(client, aya, room_id, session_id).json()
    assert payload["session"]["status"] == "cancelled"
    assert payload["report_id"] is None
    questions = [question for speaker in payload["speakers"] for question in speaker["questions"]]
    assert questions  # the first speaker's questions were generated
    assert all(question["status"] == "pending" for question in questions)
    assert all(question["answer_text"] is None for question in questions)
    assert all(question["answer_withheld"] is False for question in questions)
