"""Provider-independent AI contracts.

The rest of the application only knows these dataclasses and the ``AIProvider``
protocol. Swapping models or vendors therefore never touches session logic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class SpeakerContext:
    profile_id: int
    name: str
    language: str
    # Topics the speaker chose privately. Used to *choose* questions only.
    own_topics: list[str] = field(default_factory=list)
    # Notes the speaker agreed to share. Safe to quote.
    shared_notes: list[str] = field(default_factory=list)
    # Notes that must never appear in any output.
    private_notes: list[str] = field(default_factory=list)
    answers: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class QuestionContext:
    room_title: str
    speaker: SpeakerContext
    listener_name: str
    shared_topics: list[str] = field(default_factory=list)
    partner_shared_topics: list[str] = field(default_factory=list)
    room_memories: list[str] = field(default_factory=list)
    prior_report_summaries: list[str] = field(default_factory=list)
    already_asked: list[str] = field(default_factory=list)
    answers: list[tuple[str, str]] = field(default_factory=list)
    follow_ups_used: int = 0
    max_questions: int = 8


@dataclass
class ReportContext:
    couple_name: str
    room_title: str
    language: str
    speakers: list[SpeakerContext]
    shared_topics: list[str] = field(default_factory=list)
    agreements: list[str] = field(default_factory=list)
    room_memories: list[str] = field(default_factory=list)
    previous_progress: str | None = None
    ended_early: bool = False


class AIProvider(Protocol):
    name: str

    def generate_questions(self, ctx: QuestionContext) -> list[dict]:
        """Return ``[{"text": str, "kind": "main"}, ...]``.

        Implementations must never put private onboarding notes into question
        text: a listener may hear the question even though the note is private.
        """

    def generate_follow_up(self, ctx: QuestionContext, question: str, answer: str) -> str | None:
        ...

    def build_report(self, ctx: ReportContext) -> dict:
        ...
