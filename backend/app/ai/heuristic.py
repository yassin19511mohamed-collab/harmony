"""Deterministic, dependency-free provider.

This is the default so Harmony works with no API key, no cost and no network.
It is intentionally rule-based: it chooses question topics, asks one grounded
follow-up, and assembles a report that separates verbatim statements from
clearly-labelled AI observations.
"""

from __future__ import annotations

import re

from ..topics import topic_label
from .base import AIProvider, QuestionContext, ReportContext

TOPIC_QUESTIONS: dict[str, str] = {
    "communication_difficulties": "When communication gets hard between you and {listener}, what usually happens first?",
    "frequent_disagreements": "What do you and {listener} most often disagree about, and what tends to set it off?",
    "trust_honesty": "What would help you feel more confident that you and {listener} are being honest with each other?",
    "jealousy_insecurity": "When insecurity comes up for you, what do you notice happening inside you, and what helps?",
    "feeling_ignored": "What does feeling ignored or misunderstood look like in everyday moments with {listener}?",
    "emotional_distance": "When you feel distant from {listener}, what would help you feel closer?",
    "different_needs": "Where do your needs and {listener}'s needs seem to pull in different directions?",
    "boundaries_space": "Which boundaries or personal space matter most to you, and how could {listener} support them?",
    "financial_disagreements": "What is the hardest part of money conversations with {listener} for you?",
    "family_inlaws": "Which family situations create tension, and what would make them easier for you?",
    "intimacy_affection": "How do you like affection to be shown, and what makes it feel safe for you?",
    "understand_each_other": "What is one thing you wish {listener} understood about how you think?",
    "emotional_closeness": "What small moments make you feel emotionally close to {listener}?",
    "improve_communication": "What would a good conversation with {listener} feel like from your side?",
    "quality_time": "What kind of time together feels most meaningful to you, and what gets in the way?",
    "show_appreciation": "What does {listener} do that you appreciate, and how do you like to be appreciated?",
    "build_trust": "What builds trust for you, and what quietly erodes it?",
    "healthy_relationship": "What does a healthy relationship look like to you in ordinary daily life?",
    "handle_disagreements": "How would you like the two of you to handle disagreements differently?",
    "marriage_commitment": "What does commitment mean to you at this stage, and what are you unsure about?",
    "children_parenting": "What are your hopes and worries about children and parenting?",
    "financial_planning": "What future financial decisions feel most important to you?",
    "where_to_live": "What matters most to you about where you live together?",
    "career_education": "How do your career or education plans affect the life you want with {listener}?",
    "lifestyle_differences": "Which lifestyle differences feel workable, and which feel harder?",
    "long_distance": "What would make a long-distance period feel sustainable for you?",
    "future_expectations": "What do you expect from the next year together, and does {listener} know that?",
    "readiness_next_step": "What would tell you that you are ready for the next step?",
    "difficult_to_tell": "You mentioned something difficult to say. What would make it safer to say it in your own words, at your own pace?",
    "wish_understood": "If {listener} could truly understand one thing about you, what should it be?",
    "something_bothering": "What is bothering you most right now, and how does it show up day to day?",
    "something_worrying": "What worries you most, and what would help you feel steadier?",
    "appreciation": "What do you appreciate about {listener} that you may not say often enough?",
    "want_to_change": "What would you like to change about how you show up in the relationship?",
    "unsure_feelings": "When you are unsure what is wrong, what do you notice in your body or your thoughts?",
    "something_else": "What would you most like {listener} to hear from you today?",
}

GENERIC_QUESTIONS = [
    "What would you like {listener} to understand about this situation?",
    "What is one moment recently that stayed with you, and why?",
    "What do you need most from {listener} when this comes up?",
    "What part of this feels most important to solve first?",
    "What have you tried already, and what happened?",
    "What would a small improvement look like this week?",
]

FOLLOW_UPS = [
    "Could you say a little more about what that was like for you?",
    "What did you need most in that moment?",
    "Can you think of a recent example?",
    "What would you want {listener} to do differently next time?",
]

ABSOLUTES = re.compile(r"\b(always|never|every time|nothing|nobody)\b", re.IGNORECASE)
NEGATIVE = re.compile(
    r"\b(angry|hurt|ignored|alone|sad|tired|frustrat\w*|worried|afraid|scared|"
    r"unfair|disappoint\w*|argu\w*|fight\w*|silent|shut down)\b",
    re.IGNORECASE,
)
POSITIVE = re.compile(
    r"\b(appreciat\w*|grateful|love|care|kind|better|hope|try\w*|listen\w*|"
    r"support\w*|closer|understand\w*|thank\w*)\b",
    re.IGNORECASE,
)

IMPROVEMENT_HINTS = (
    "may need more room to feel heard before solutions are discussed",
    "may need clearer signals that the conversation is still safe",
    "may benefit from naming one concrete request instead of the whole pattern",
)

ACTIVITIES = [
    "A 10-minute daily check-in where each person shares one highlight and one strain.",
    "Once this week, name one specific thing you appreciate about each other.",
    "Take a 15-minute walk together without phones.",
    "Cook or prepare one meal together, with no discussion of problems.",
    "Practise a short speaker/listener exchange: one speaks for two minutes, the other reflects back before replying.",
]


def _fill(template: str, listener: str) -> str:
    return template.replace("{listener}", listener)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part.strip()]


class HeuristicProvider(AIProvider):
    name = "heuristic"

    # -- questions ---------------------------------------------------------
    def generate_questions(self, ctx: QuestionContext) -> list[dict]:
        speaker = ctx.speaker
        listener = ctx.listener_name
        # Privacy rule: only topics both partners agreed to share may shape the
        # wording of a question. Private topic selections are never named,
        # because the listening partner would hear the question.
        ordered_topics = _dedupe(ctx.shared_topics + ctx.partner_shared_topics)
        questions: list[str] = []
        for topic in ordered_topics:
            template = TOPIC_QUESTIONS.get(topic)
            if template:
                questions.append(_fill(template, listener))
            if len(questions) >= ctx.max_questions - 1:
                break

        for template in GENERIC_QUESTIONS:
            if len(questions) >= max(5, min(ctx.max_questions, 7)):
                break
            questions.append(_fill(template, listener))

        # Prefer continuity: if earlier answers exist, ground one question in them.
        if ctx.answers:
            last_question, last_answer = ctx.answers[-1]
            excerpt = _sentences(last_answer)[0][:120]
            questions.insert(
                min(2, len(questions)),
                f'You mentioned "{excerpt}". What matters most to you about that?',
            )

        asked = {q.strip().lower() for q in ctx.already_asked}
        unique: list[str] = []
        for question in questions:
            if question.strip().lower() in asked:
                continue
            asked.add(question.strip().lower())
            unique.append(question)

        if not unique:
            unique = [_fill(GENERIC_QUESTIONS[0], listener)]
        return [{"text": text, "kind": "main"} for text in unique[: ctx.max_questions]]

    # -- follow-up ---------------------------------------------------------
    def generate_follow_up(self, ctx: QuestionContext, question: str, answer: str) -> str | None:
        if ctx.follow_ups_used >= 4:
            return None
        stripped = answer.strip()
        if len(stripped) < 90:
            return "Could you say a little more about what that was like for you?"
        absolute = ABSOLUTES.search(stripped)
        if absolute:
            return (
                f'You used the word "{absolute.group(1)}". Can you think of one recent '
                "example that shows what you mean?"
            )
        if NEGATIVE.search(stripped) and not POSITIVE.search(stripped):
            return f"What would you want {ctx.listener_name} to do differently next time?"
        if len(stripped) > 400:
            return "What is the most important part of that for you to be understood on?"
        return None

    # -- report ------------------------------------------------------------
    def build_report(self, ctx: ReportContext) -> dict:
        speakers = ctx.speakers
        positive: list[str] = []
        concerns: list[str] = []
        improvements: list[str] = []
        misunderstandings: list[str] = []
        perspectives: list[dict] = []
        quotes: list[dict] = []
        facts: list[str] = []
        uncertainty: list[str] = []
        negative_hits = 0
        positive_hits = 0

        for speaker in speakers:
            speaker_negative = 0
            speaker_positive = 0
            highlights: list[str] = []
            for question, answer in speaker.answers:
                if not answer.strip():
                    continue
                first = _sentences(answer)[0]
                highlights.append(first)
                facts.append(f"{speaker.name} said: “{first}”")
                quotes.append({"profile_id": speaker.profile_id, "name": speaker.name, "text": first})
                speaker_negative += len(NEGATIVE.findall(answer))
                speaker_positive += len(POSITIVE.findall(answer))
            negative_hits += speaker_negative
            positive_hits += speaker_positive

            unique_highlights = _dedupe(highlights)
            if unique_highlights:
                count = len(unique_highlights)
                summary = (
                    f"{speaker.name} shared one response in their own words. "
                    if count == 1
                    else f"{speaker.name} shared {count} responses in their own words. "
                )
            else:
                summary = f"{speaker.name} did not add much detail in this session."
            if speaker_negative > speaker_positive:
                summary += "Their account carried more strain than warmth."
                hint = IMPROVEMENT_HINTS[len(improvements) % len(IMPROVEMENT_HINTS)]
                improvements.append(f"{speaker.name} {hint}.")
            elif speaker_positive:
                summary += "They also named things that are working."
                positive.append(f"{speaker.name} noticed something constructive in the relationship.")
            perspectives.append(
                {
                    "profile_id": speaker.profile_id,
                    "name": speaker.name,
                    "summary": summary.strip(),
                    "highlights": unique_highlights[:3],
                }
            )

        if len(speakers) >= 2 and any(speaker.answers for speaker in speakers):
            positive.insert(
                0,
                "Both of you stayed in the conversation and described your own side, which is a constructive starting point.",
            )
        if ctx.shared_topics:
            positive.append(
                f"You both chose to work on {topic_label(ctx.shared_topics[0]).lower()}, "
                "so you are starting from a shared topic."
            )

        for topic in ctx.shared_topics[:6]:
            label = topic_label(topic)
            concerns.append(f"You both chose to work on {label.lower()}.")
            misunderstandings.append(
                f"On {label.lower()}, you may be describing the same moments from different angles. "
                "Check what each of you meant before assuming intent."
            )

        if not ctx.shared_topics:
            uncertainty.append(
                "You did not select any shared topics, so this report focuses only on what was said today."
            )
        if not any(speaker.answers for speaker in speakers):
            uncertainty.append("There were no recorded answers, so the analysis is very limited.")

        if len(speakers) < 2:
            uncertainty.append("Only one partner's perspective was available.")

        if negative_hits > positive_hits:
            indicator, progress_summary = (
                "needs_attention",
                "Strain was more prominent than warmth in this session. A gentle next step matters more than a big one.",
            )
        elif positive_hits > 0:
            indicator, progress_summary = (
                "improving",
                "Both of you named things that are working, which is a useful foundation.",
            )
        else:
            indicator, progress_summary = (
                "unchanged",
                "There is not enough evidence of change yet. That is normal after one session.",
            )

        if ctx.previous_progress:
            progress_summary += f" Previous session indicator: {ctx.previous_progress}."

        agreements = ctx.agreements[:5] or [
            "Agree on one small check-in time this week.",
            "Agree that either person can pause a conversation and return to it later.",
        ]
        suggestions = [
            "Before responding, reflect back what you heard in one sentence and ask if it is right.",
            "Separate the problem from the person: describe the situation, not a character judgement.",
            "When a conversation escalates, pause for 20 minutes and agree a time to continue.",
        ]
        if ctx.ended_early:
            uncertainty.append("The session ended early, so this report is partial.")

        return {
            "session_overview": {
                "couple": ctx.couple_name,
                "room": ctx.room_title,
                "speakers": [speaker.name for speaker in speakers],
                "answers_recorded": sum(len(speaker.answers) for speaker in speakers),
                "shared_topics": [topic_label(topic) for topic in ctx.shared_topics],
            },
            "positive_aspects": _dedupe(positive) or [
                "Both partners agreed to talk together, which is itself a positive step."
            ],
            "perspectives": perspectives,
            "shared_concerns": _dedupe(concerns) or ["No shared topic was identified in onboarding."],
            "possible_misunderstandings": _dedupe(misunderstandings)
            or ["No clear misunderstanding could be identified from the available answers."],
            "areas_to_improve": _dedupe(improvements)
            or ["There is not enough evidence yet to name a specific area."],
            "practical_suggestions": suggestions,
            "agreements_next_steps": agreements,
            "suggested_activities": ACTIVITIES[:3],
            "progress": {"indicator": indicator, "summary": progress_summary},
            "disclosures": {
                "facts": _dedupe(facts),
                "interpretations": [
                    "Interpretations above are AI observations, not established facts.",
                    "The AI did not diagnose either partner or assign blame.",
                ],
            },
            "quotes": _dedupe_quotes(quotes),
            "uncertainty_notes": uncertainty,
            "suggested_memories": [
                {
                    "content": agreements[0],
                    "scope": "shared",
                    "reason": "This looks like an agreement you may want to keep.",
                }
            ],
            "provider": self.name,
        }


def _dedupe_quotes(quotes: list[dict]) -> list[dict]:
    seen: set[tuple[int, str]] = set()
    unique: list[dict] = []
    for quote in quotes:
        key = (quote["profile_id"], quote["text"].strip().lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(quote)
    return unique
