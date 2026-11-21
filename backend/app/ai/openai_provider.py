"""OpenAI-compatible chat provider.

Works with any endpoint that implements ``POST /chat/completions`` (OpenAI,
Groq, OpenRouter, a local llama.cpp server, ...), so the vendor stays
replaceable. No private onboarding note is ever included in a prompt: only
shared topics, shared notes and in-session answers.
"""

from __future__ import annotations

import json
import logging

import httpx

from ..topics import topic_label
from .base import AIProvider, QuestionContext, ReportContext

logger = logging.getLogger(__name__)

LANGUAGE_NAMES = {
    "en": "English",
    "ar": "Modern Standard Arabic",
    "ar-EG": "Egyptian Arabic",
    "ar-SA": "Saudi Arabic",
}

SYSTEM_PROMPT = """You are Harmony, a calm, neutral relationship-support assistant for adult couples.
You are not a therapist and never diagnose, treat, or replace professional counselling.
Rules you must follow:
- Never take sides, assign blame, or guess a partner's intentions as fact.
- Never reveal or hint at information marked private. Only use what is explicitly provided.
- Distinguish clearly between what a partner actually said, your observations, and your suggestions.
- Keep language plain, warm and concrete.
- Reply in the requested language, preserving meaning rather than translating literally.
- Return valid JSON only, with no markdown fences."""


class OpenAIProvider(AIProvider):
    name = "openai"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _chat(self, messages: list[dict]) -> dict:
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "messages": messages,
                "temperature": 0.4,
                "response_format": {"type": "json_object"},
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return json.loads(content)

    # -- questions ---------------------------------------------------------
    def generate_questions(self, ctx: QuestionContext) -> list[dict]:
        speaker = ctx.speaker
        shared_topic_labels = [topic_label(t) for t in ctx.shared_topics]
        partner_topic_labels = [topic_label(t) for t in ctx.partner_shared_topics]
        answer_block = "\n".join(
            f"Q: {q}\nA: {a}" for q, a in speaker.answers
        ) or "(no answers yet)"
        prompt = f"""Prepare between 5 and {ctx.max_questions} main questions for {speaker.name}
in a joint session about the room "{ctx.room_title}". {ctx.listener_name} is listening.

Topics both partners agreed to share: {shared_topic_labels or "none"}.
Topics {ctx.listener_name} agreed to share: {partner_topic_labels or "none"}.
Shared notes (permitted): {speaker.shared_notes or "none"}.
Relevant approved room memories: {ctx.room_memories or "none"}.
Previous session summaries: {ctx.prior_report_summaries or "none"}.
Already asked (do not repeat): {ctx.already_asked or "none"}.
Answers so far in this session:
{answer_block}

Language: {LANGUAGE_NAMES.get(speaker.language, speaker.language)}.
Ask open, specific questions that help {speaker.name} express feelings, context, expectations
and possible solutions. Do not quote private information. Do not ask about topics that were
not shared unless {speaker.name} already raised them in this session.
Return JSON: {{"questions": ["...", "..."]}}"""
        data = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ]
        )
        questions = [
            {"text": str(item).strip(), "kind": "main"}
            for item in data.get("questions", [])
            if str(item).strip()
        ]
        return questions[: ctx.max_questions]

    def generate_follow_up(self, ctx: QuestionContext, question: str, answer: str) -> str | None:
        if ctx.follow_ups_used >= 4:
            return None
        prompt = f"""In a couples session, {ctx.speaker.name} was asked: "{question}"
They answered: "{answer}"

Decide whether one short clarifying follow-up would genuinely help. Avoid repetition and
avoid interrogation. If no follow-up is needed return {{"follow_up": null}}.
Language: {LANGUAGE_NAMES.get(ctx.speaker.language, ctx.speaker.language)}.
Return JSON: {{"follow_up": "..." | null}}"""
        data = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ]
        )
        follow_up = data.get("follow_up")
        return str(follow_up).strip() if follow_up else None

    # -- report ------------------------------------------------------------
    def build_report(self, ctx: ReportContext) -> dict:
        blocks = []
        for speaker in ctx.speakers:
            answers = "\n".join(f"Q: {q}\nA: {a}" for q, a in speaker.answers)
            blocks.append(
                f"### {speaker.name} (language: {LANGUAGE_NAMES.get(speaker.language, speaker.language)})\n"
                f"Shared notes: {speaker.shared_notes or 'none'}\n{answers or '(no answers)'}"
            )
        prompt = f"""Write a joint relationship report for {ctx.couple_name} from the room
"{ctx.room_title}". Both partners will receive the same report.

Shared topics: {[topic_label(t) for t in ctx.shared_topics] or "none"}.
Approved agreements: {ctx.agreements or "none"}.
Approved room memories: {ctx.room_memories or "none"}.
Previous progress indicator: {ctx.previous_progress or "none"}.
Session ended early: {ctx.ended_early}.

Transcript material (statements only, nothing else):
{chr(10).join(blocks)}

Return JSON with exactly these keys:
{{
 "session_overview": {{"couple": str, "room": str, "speakers": [str], "answers_recorded": int,
                       "shared_topics": [str]}},
 "positive_aspects": [str],
 "perspectives": [{{"name": str, "summary": str, "highlights": [str]}}],
 "shared_concerns": [str],
 "possible_misunderstandings": [str],
 "areas_to_improve": [str],
 "practical_suggestions": [str],
 "agreements_next_steps": [str],
 "suggested_activities": [str],
 "progress": {{"indicator": "improving"|"unchanged"|"needs_attention", "summary": str}},
 "disclosures": {{"facts": [str], "interpretations": [str]}},
 "quotes": [{{"name": str, "text": str}}],
 "uncertainty_notes": [str],
 "suggested_memories": [{{"content": str, "scope": "shared", "reason": str}}]
}}

Facts must be verbatim statements from the transcript. Interpretations must be clearly
labelled as AI observations. Do not diagnose, do not rank the relationship, do not assign blame.
Write in {LANGUAGE_NAMES.get(ctx.language, ctx.language)}."""
        data = self._chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ]
        )
        data.setdefault("provider", f"openai:{self.model}")
        return data
