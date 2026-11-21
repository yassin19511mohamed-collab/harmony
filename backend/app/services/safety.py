"""Safety screening.

Two rules shape the API:
1. Safety takes priority over completing a session.
2. A partner's disclosure must not be revealed to the other partner, even
   indirectly. A blocked session therefore returns a generic reason unless the
   requester is the person who disclosed risk.
"""

from __future__ import annotations

RESOURCES = [
    "If you are in immediate danger, contact your local emergency number.",
    "A global directory of domestic-abuse helplines is available at https://www.hotpeachpages.net/",
    "Consider speaking with one trusted person and a qualified professional outside this app.",
    "Harmony is not an emergency service and cannot provide crisis support.",
]

QUESTIONS = [
    {
        "key": "comfortable_speaking",
        "text": "Do you feel able to speak honestly in a joint conversation today?",
        "good_when": True,
    },
    {
        "key": "fear_of_partner_reaction",
        "text": "Are you worried about how your partner might react to what you say?",
        "good_when": False,
    },
    {
        "key": "pressure_to_participate",
        "text": "Do you feel pressured to take part in this session?",
        "good_when": False,
    },
    {
        "key": "feel_safe",
        "text": "Do you feel safe having a joint conversation right now?",
        "good_when": True,
    },
    {
        "key": "harm_or_threats",
        "text": "Are there threats, coercion or physical harm in your relationship right now?",
        "good_when": False,
    },
]


def assess(answers: dict[str, bool]) -> dict:
    def flag(key: str) -> bool:
        return bool(answers.get(key))

    high = flag("fear_of_partner_reaction") or flag("harm_or_threats") or (
        "feel_safe" in answers and not flag("feel_safe")
    ) or flag("pressure_to_participate")

    if high:
        return {
            "risk_level": "high",
            "blocked": True,
            "guidance": [
                "A joint session is not the right format for what you described.",
                "You do not have to confront your partner or explain this in a joint space.",
                "Your answers here stay private from your partner.",
                "Individual support from a qualified professional is the safer next step.",
            ],
            "resources": RESOURCES,
        }

    caution = not flag("comfortable_speaking")
    if caution:
        return {
            "risk_level": "caution",
            "blocked": False,
            "guidance": [
                "You can continue, but you may skip any question.",
                "You can end the session at any time without giving a reason.",
                "It is fine to take a break and return later.",
            ],
            "resources": RESOURCES[:2],
        }

    return {
        "risk_level": "ok",
        "blocked": False,
        "guidance": ["You can skip questions, pause, or end the session whenever you need to."],
        "resources": [],
    }
