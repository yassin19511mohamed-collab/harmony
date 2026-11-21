"""Provider selection with a guaranteed offline fallback."""

from __future__ import annotations

import logging

from ..config import get_settings
from .base import AIProvider, QuestionContext, ReportContext
from .heuristic import HeuristicProvider
from .openai_provider import OpenAIProvider

logger = logging.getLogger(__name__)


class ResilientProvider(AIProvider):
    """Delegates to a remote provider and falls back on any failure.

    A provider outage must never block a couple mid-session or lose their work.
    """

    def __init__(self, primary: AIProvider, fallback: AIProvider) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name

    def generate_questions(self, ctx: QuestionContext) -> list[dict]:
        try:
            questions = self.primary.generate_questions(ctx)
            if questions:
                return questions
        except Exception:  # noqa: BLE001 - provider failures are expected
            logger.warning("Primary AI provider failed; using heuristic fallback", exc_info=True)
        return self.fallback.generate_questions(ctx)

    def generate_follow_up(self, ctx: QuestionContext, question: str, answer: str) -> str | None:
        try:
            return self.primary.generate_follow_up(ctx, question, answer)
        except Exception:  # noqa: BLE001
            logger.warning("Primary AI follow-up failed; using heuristic fallback", exc_info=True)
            return self.fallback.generate_follow_up(ctx, question, answer)

    def build_report(self, ctx: ReportContext) -> dict:
        try:
            report = self.primary.build_report(ctx)
            if report and report.get("session_overview"):
                return report
        except Exception:  # noqa: BLE001
            logger.warning("Primary AI report failed; using heuristic fallback", exc_info=True)
        return self.fallback.build_report(ctx)


def get_ai_provider() -> AIProvider:
    settings = get_settings()
    fallback = HeuristicProvider()
    if settings.ai_provider == "openai" and settings.ai_api_key:
        primary = OpenAIProvider(
            base_url=settings.ai_base_url,
            api_key=settings.ai_api_key,
            model=settings.ai_model,
            timeout=settings.ai_timeout_seconds,
        )
        return ResilientProvider(primary, fallback)
    return fallback
