"""Report generation.

Only permitted material reaches the provider: joint-session answers, shared
onboarding topics/notes, approved agreements and approved shared memories.
Private onboarding notes are never passed in, so they cannot leak into a report.

Transcript consent (audit finding H4)
-------------------------------------
Answers are transcript material. Without both partners' consent the report is
rebuilt from server-authored content only and the provider's prose is discarded.
Filtering text is not enough: a model can restate the substance of an answer
without repeating a single word, so no substring check can prove that a
paraphrase is safe. Discarding the prose is a guarantee; matching is a guess.

Consent is therefore re-read from the database immediately before a report is
saved, and again before any payload is returned. Stored reports are rewritten if
a partner withdraws consent later, so withdrawn consent cannot be undone by
re-consenting or by reading an older row.
"""

from __future__ import annotations

from sqlalchemy.orm import Session as DbSession

from ..ai import ReportContext, SpeakerContext, get_ai_provider
from ..models import Agreement, Profile, Question, Report, Session, utcnow
from ..schemas import report_out
from ..topics import topic_label
from .privacy import approved_shared_memories, shared_answers, shared_topic_keys
from .sessions import log_event

INDICATORS = ("improving", "unchanged", "needs_attention")

REQUIRED_LIST_KEYS = (
    "positive_aspects",
    "shared_concerns",
    "possible_misunderstandings",
    "areas_to_improve",
    "practical_suggestions",
    "agreements_next_steps",
    "suggested_activities",
    "uncertainty_notes",
)

NO_TRANSCRIPT_NOTE = (
    "Exact quotes and any wording taken from your answers were left out because "
    "both partners did not agree to keep them."
)

# Fixed text used when no transcript may be quoted. It is written here, not by a
# provider, so nothing in it can be derived from an answer.
NEUTRAL_SUGGESTIONS = (
    "Agree on a short check-in where each of you speaks without being interrupted.",
    "Before responding, reflect back what you heard in one sentence and ask whether it is right.",
    "When a conversation escalates, pause for 20 minutes and agree a time to continue.",
)
NEUTRAL_ACTIVITIES = (
    "A 5-15 minute daily check-in.",
    "Name one thing you appreciated about each other this week.",
    "Take a short walk together without phones.",
)


def _answers(db: DbSession, session: Session, profile_id: int) -> list[tuple[str, str]]:
    questions = (
        db.query(Question)
        .filter(
            Question.session_id == session.id,
            Question.profile_id == profile_id,
            Question.status == "answered",
        )
        .order_by(Question.order_index)
        .all()
    )
    return [(q.text, q.answer_text) for q in questions]


def _speaker(db: DbSession, profile: Profile) -> SpeakerContext:
    shared = shared_answers(db, profile)
    return SpeakerContext(
        profile_id=profile.id,
        name=profile.display_name,
        language=profile.language,
        own_topics=[answer.topic_key for answer in shared],
        shared_notes=[answer.note for answer in shared if answer.note],
    )


def _previous_indicator(db: DbSession, session: Session) -> str | None:
    previous = (
        db.query(Report)
        .filter(Report.room_id == session.room_id, Report.session_id != session.id)
        .order_by(Report.id.desc())
        .first()
    )
    if not previous:
        return None
    indicator = (previous.payload or {}).get("progress", {}).get("indicator")
    return indicator if indicator in INDICATORS else None


def _active_agreements(db: DbSession, room_id: int) -> list[str]:
    return [
        agreement.text
        for agreement in db.query(Agreement)
        .filter(Agreement.room_id == room_id, Agreement.status == "active")
        .order_by(Agreement.id.desc())
        .limit(10)
        .all()
    ]


def build_report_context(db: DbSession, session: Session) -> ReportContext:
    first = db.get(Profile, session.first_speaker_id) if session.first_speaker_id else None
    second = db.get(Profile, session.second_speaker_id) if session.second_speaker_id else None
    speakers: list[SpeakerContext] = []
    for profile in (first, second):
        if profile is None:
            continue
        context = _speaker(db, profile)
        context.answers = _answers(db, session, profile.id)
        speakers.append(context)

    shared_topics: list[str] = []
    if first and second:
        shared_topics = shared_topic_keys(db, first, second)

    # Joint output: only memories both partners approved, whoever is reading.
    memories = [
        memory.content
        for memory in approved_shared_memories(
            db, session.couple_id, room_id=session.room_id, limit=10
        )
    ]

    language = "en"
    if first and second and first.language == second.language:
        language = first.language

    couple = session.room.couple
    return ReportContext(
        couple_name=couple.name,
        room_title=session.room.title,
        language=language,
        speakers=speakers,
        shared_topics=shared_topics,
        agreements=_active_agreements(db, session.room_id),
        room_memories=memories,
        previous_progress=_previous_indicator(db, session),
        ended_early=session.ended_early,
    )


def transcript_consent_now(db: DbSession, session: Session) -> bool:
    """Read consent from the database, not from a cached ORM attribute."""
    value = db.query(Session.transcript_consent).filter(Session.id == session.id).scalar()
    return bool(value)


def _overview(ctx: ReportContext) -> dict:
    return {
        "couple": ctx.couple_name,
        "room": ctx.room_title,
        "speakers": [speaker.name for speaker in ctx.speakers],
        "answers_recorded": sum(len(speaker.answers) for speaker in ctx.speakers),
        "shared_topics": [topic_label(topic) for topic in ctx.shared_topics],
    }


def _consent_safe_payload(
    *,
    couple_name: str,
    room_title: str,
    speaker_names: list[str],
    shared_topics: list[str],
    agreements: list[str],
    answers_recorded: int,
    indicator: str,
    ended_early: bool = False,
) -> dict:
    """A complete report built only from server-authored content.

    Every free-text field is either a constant or derived from data both
    partners already share (their names, shared topics, approved agreements).
    No provider output survives, so no paraphrase of an answer can appear.
    """
    labels = [topic_label(topic) for topic in shared_topics]
    return {
        "session_overview": {
            "couple": couple_name,
            "room": room_title,
            "speakers": list(speaker_names),
            "answers_recorded": answers_recorded,
            "shared_topics": labels,
        },
        "positive_aspects": [
            "You both agreed to take part in this conversation, which is itself a "
            "constructive step."
        ],
        "perspectives": [
            {
                "name": name,
                "summary": (
                    f"{name} took part and answered the session questions. Their exact "
                    "words are not included because both partners did not agree to keep "
                    "a transcript."
                ),
                "highlights": [],
            }
            for name in speaker_names
        ],
        "shared_concerns": [f"You both chose to work on {label.lower()}." for label in labels]
        or ["No shared topic was identified in onboarding."],
        "possible_misunderstandings": [
            "Different perspectives can sound like disagreement. Check what each of you "
            "meant before assuming intent."
        ],
        "areas_to_improve": [
            "There is not enough shareable detail in this report to name a specific area. "
            "Agree together what you want to work on next."
        ],
        "practical_suggestions": list(NEUTRAL_SUGGESTIONS),
        "agreements_next_steps": list(agreements[:5])
        or ["Agree on one small check-in time this week."],
        "suggested_activities": list(NEUTRAL_ACTIVITIES),
        "progress": {
            "indicator": indicator if indicator in INDICATORS else "unchanged",
            "summary": (
                "Only a general indicator is shown, because both partners did not agree to "
                "keep the conversation for a detailed summary."
            ),
        },
        "disclosures": {
            "facts": [],
            "interpretations": [
                "This report was assembled from session details and shared topics only; "
                "no answer text was used.",
                "Harmony did not diagnose either partner or assign blame.",
            ],
        },
        "quotes": [],
        "uncertainty_notes": [
            NO_TRANSCRIPT_NOTE,
            "This report is based only on what both partners agreed to share.",
        ]
        + (["The session ended early, so this report is partial."] if ended_early else []),
        "suggested_memories": [],
    }


def _as_text_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _normalize(payload: dict, ctx: ReportContext) -> dict:
    normalized = dict(payload or {})
    # Session metadata is server-owned: a provider must not be able to write
    # prose into the header of a report.
    normalized["session_overview"] = _overview(ctx)
    for key in REQUIRED_LIST_KEYS:
        normalized[key] = _as_text_list(normalized.get(key))

    perspectives = []
    for item in normalized.get("perspectives") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        perspective = {
            "name": name,
            "summary": str(item.get("summary") or ""),
            "highlights": _as_text_list(item.get("highlights")),
        }
        if isinstance(item.get("profile_id"), int):
            perspective["profile_id"] = item["profile_id"]
        perspectives.append(perspective)
    if not perspectives:
        perspectives = [
            {"name": speaker.name, "summary": "", "highlights": []} for speaker in ctx.speakers
        ]
    normalized["perspectives"] = perspectives

    progress = normalized.get("progress")
    if not isinstance(progress, dict) or progress.get("indicator") not in INDICATORS:
        progress = {"indicator": "unchanged", "summary": ""}
    normalized["progress"] = {
        "indicator": progress["indicator"],
        "summary": str(progress.get("summary") or ""),
    }

    disclosures = normalized.get("disclosures")
    if not isinstance(disclosures, dict):
        disclosures = {}
    normalized["disclosures"] = {
        "facts": _as_text_list(disclosures.get("facts")),
        "interpretations": _as_text_list(disclosures.get("interpretations")),
    }

    quotes = []
    for quote in normalized.get("quotes") or []:
        if not isinstance(quote, dict) or not str(quote.get("text") or "").strip():
            continue
        entry = {"name": str(quote.get("name") or ""), "text": str(quote["text"])}
        if isinstance(quote.get("profile_id"), int):
            entry["profile_id"] = quote["profile_id"]
        quotes.append(entry)
    normalized["quotes"] = quotes

    memories = []
    for item in normalized.get("suggested_memories") or []:
        if isinstance(item, dict) and str(item.get("content") or "").strip():
            memories.append(
                {
                    "content": str(item["content"]),
                    "scope": "shared",
                    "reason": str(item.get("reason") or ""),
                }
            )
    normalized["suggested_memories"] = memories

    if not normalized["uncertainty_notes"]:
        normalized["uncertainty_notes"] = [
            "This report is based only on what was said in this session and what both "
            "partners agreed to share."
        ]
    return normalized


def _light_fields(db: DbSession, session: Session, stored: dict) -> dict:
    """The server-authored facts a consent-safe payload is built from."""
    profiles = [
        db.get(Profile, speaker_id)
        for speaker_id in (session.first_speaker_id, session.second_speaker_id)
        if speaker_id
    ]
    profiles = [profile for profile in profiles if profile is not None]
    shared_topics = (
        shared_topic_keys(db, profiles[0], profiles[1]) if len(profiles) >= 2 else []
    )
    indicator = (stored.get("progress") or {}).get("indicator")
    try:
        answers_recorded = int((stored.get("session_overview") or {}).get("answers_recorded") or 0)
    except (TypeError, ValueError):
        answers_recorded = 0
    room = session.room
    return {
        "couple_name": room.couple.name if room and room.couple else "",
        "room_title": room.title if room else "",
        "speaker_names": [profile.display_name for profile in profiles],
        "shared_topics": shared_topics,
        "agreements": _active_agreements(db, session.room_id),
        "answers_recorded": max(answers_recorded, 0),
        "indicator": indicator if indicator in INDICATORS else "unchanged",
        "ended_early": bool(session.ended_early),
    }


def public_payload(db: DbSession, report: Report) -> dict:
    """The payload a partner may read *now*, re-checking consent server-side."""
    stored = dict(report.payload or {})
    session = db.get(Session, report.session_id) if report.session_id else None
    if session is None or transcript_consent_now(db, session):
        return stored
    return _consent_safe_payload(**_light_fields(db, session, stored))


def report_view(db: DbSession, report: Report) -> dict:
    """Serialise a report for the API through the consent gate."""
    return report_out(report, payload=public_payload(db, report))


def progress_view(db: DbSession, report: Report) -> dict:
    """The progress indicator and summary, consent-checked."""
    progress = public_payload(db, report).get("progress") or {}
    indicator = progress.get("indicator")
    return {
        "indicator": indicator if indicator in INDICATORS else "unchanged",
        "summary": str(progress.get("summary") or ""),
    }


def scrub_session_reports(db: DbSession, session: Session) -> None:
    """Rewrite stored reports after consent is withdrawn.

    Without this the row would keep verbatim quotes on disk and would reappear
    if both partners consented again.
    """
    for report in db.query(Report).filter(Report.session_id == session.id).all():
        report.payload = _consent_safe_payload(**_light_fields(db, session, report.payload or {}))


def withdraw_consent(db: DbSession, session: Session, profile_id: int) -> None:
    """Revoke one partner's transcript consent for a session.

    Mirrors the consent endpoint: the effective flag is recomputed and the
    stored report is rewritten when consent no longer stands. Used on account
    deletion, where consent cannot outlive the person who gave it.
    """
    if session.first_speaker_id == profile_id:
        session.transcript_consent_a = False
    if session.second_speaker_id == profile_id:
        session.transcript_consent_b = False
    session.transcript_consent = bool(session.transcript_consent_a and session.transcript_consent_b)
    if not session.transcript_consent:
        scrub_session_reports(db, session)


def generate_report(db: DbSession, session: Session) -> Report:
    ctx = build_report_context(db, session)
    payload = _normalize(get_ai_provider().build_report(ctx), ctx)
    # Re-read consent right before saving: the session row is authoritative.
    if not transcript_consent_now(db, session):
        payload = _consent_safe_payload(
            couple_name=ctx.couple_name,
            room_title=ctx.room_title,
            speaker_names=[speaker.name for speaker in ctx.speakers],
            shared_topics=ctx.shared_topics,
            agreements=ctx.agreements,
            answers_recorded=sum(len(speaker.answers) for speaker in ctx.speakers),
            indicator=payload["progress"]["indicator"],
            ended_early=session.ended_early,
        )

    provider = str(payload.pop("provider", get_ai_provider().name))

    report = Report(
        session_id=session.id,
        room_id=session.room_id,
        couple_id=session.couple_id,
        payload=payload,
        generated_by=provider,
    )
    db.add(report)
    session.status = "completed"
    session.stage = "report"
    session.completed_at = utcnow()
    log_event(db, session, "report_generated", provider=provider)
    db.flush()
    return report
