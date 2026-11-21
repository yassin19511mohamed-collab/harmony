"""Unit tests for the provider-independent AI layer."""

from __future__ import annotations

from app.ai.base import QuestionContext, ReportContext, SpeakerContext
from app.ai.heuristic import HeuristicProvider
from app.ai.registry import ResilientProvider


class BrokenProvider:
    name = "broken"

    def generate_questions(self, ctx):
        raise RuntimeError("provider down")

    def generate_follow_up(self, ctx, question, answer):
        raise RuntimeError("provider down")

    def build_report(self, ctx):
        raise RuntimeError("provider down")


def _question_context(**overrides) -> QuestionContext:
    speaker = SpeakerContext(
        profile_id=1,
        name="Aya",
        language="en",
        own_topics=["trust_honesty"],
        shared_notes=[],
        private_notes=["secret"],
    )
    defaults = dict(room_title="General", speaker=speaker, listener_name="Bassem")
    defaults.update(overrides)
    return QuestionContext(**defaults)


def test_fallback_keeps_session_working_when_provider_fails():
    provider = ResilientProvider(BrokenProvider(), HeuristicProvider())
    questions = provider.generate_questions(_question_context())
    assert 5 <= len(questions) <= 8
    assert all("text" in question for question in questions)


def test_private_topics_never_appear_in_question_wording():
    provider = HeuristicProvider()
    questions = provider.generate_questions(
        _question_context(shared_topics=[], partner_shared_topics=[])
    )
    text = " ".join(question["text"] for question in questions).lower()
    assert "trust" not in text
    assert "honesty" not in text
    assert "secret" not in text


def test_shared_topics_do_shape_questions():
    provider = HeuristicProvider()
    questions = provider.generate_questions(
        _question_context(shared_topics=["communication_difficulties"])
    )
    assert any("communication" in question["text"].lower() for question in questions)


def test_report_separates_facts_from_interpretations():
    provider = HeuristicProvider()
    ctx = ReportContext(
        couple_name="Aya & Bassem",
        room_title="Communication",
        language="en",
        speakers=[
            SpeakerContext(
                profile_id=1,
                name="Aya",
                language="en",
                answers=[("What happens?", "I go quiet and feel alone.")],
            ),
            SpeakerContext(
                profile_id=2,
                name="Bassem",
                language="ar",
                answers=[("What happens?", "I feel shut out and frustrated.")],
            ),
        ],
        shared_topics=["communication_difficulties"],
    )
    report = provider.build_report(ctx)
    assert report["disclosures"]["facts"]
    assert report["disclosures"]["interpretations"]
    assert "I go quiet and feel alone." in str(report["disclosures"]["facts"])
    assert report["progress"]["indicator"] in {"improving", "unchanged", "needs_attention"}
    assert report["perspectives"][0]["name"] == "Aya"
