"""Onboarding topic catalog.

Keys are stable identifiers stored in the database. Labels are presentation
only, so adding a language never requires a migration. Modern Standard Arabic
labels are provided; Egyptian and Saudi profiles fall back to MSA labels while
AI responses use the profile's own dialect.
"""

from __future__ import annotations

TOPIC_GROUPS: list[dict] = [
    {
        "key": "challenges",
        "title": "Relationship challenges",
        "title_ar": "تحديات العلاقة",
        "topics": [
            ("communication_difficulties", "Communication difficulties", "صعوبات في التواصل"),
            ("frequent_disagreements", "Frequent disagreements", "خلافات متكررة"),
            ("trust_honesty", "Trust and honesty", "الثقة والصدق"),
            ("jealousy_insecurity", "Jealousy or insecurity", "الغيرة أو انعدام الأمان"),
            (
                "feeling_ignored",
                "Feeling ignored, neglected or misunderstood",
                "الشعور بالتجاهل أو الإهمال أو سوء الفهم",
            ),
            ("emotional_distance", "Emotional distance", "الفتور العاطفي"),
            (
                "different_needs",
                "Different needs and expectations",
                "اختلاف الاحتياجات والتوقعات",
            ),
            ("boundaries_space", "Boundaries and personal space", "الحدود والمساحة الشخصية"),
            ("financial_disagreements", "Financial disagreements", "خلافات مالية"),
            ("family_inlaws", "Family or in-law disagreements", "خلافات مع العائلة أو الأهل"),
            ("intimacy_affection", "Intimacy and affection", "الحميمية والمودة"),
        ],
    },
    {
        "key": "strengthening",
        "title": "Strengthening the relationship",
        "title_ar": "تقوية العلاقة",
        "topics": [
            ("understand_each_other", "Understanding each other better", "فهم بعضنا أفضل"),
            ("emotional_closeness", "Becoming emotionally closer", "زيادة القرب العاطفي"),
            ("improve_communication", "Improving communication", "تحسين التواصل"),
            ("quality_time", "Spending more quality time", "قضاء وقت نوعي أكثر"),
            ("show_appreciation", "Showing appreciation", "إظهار التقدير"),
            ("build_trust", "Building trust", "بناء الثقة"),
            ("healthy_relationship", "Maintaining a healthy relationship", "الحفاظ على علاقة صحية"),
            ("handle_disagreements", "Handling disagreements better", "التعامل مع الخلافات بشكل أفضل"),
        ],
    },
    {
        "key": "future",
        "title": "Future plans",
        "title_ar": "خطط المستقبل",
        "topics": [
            ("marriage_commitment", "Marriage and commitment", "الزواج والالتزام"),
            ("children_parenting", "Having children and parenting", "الإنجاب والتربية"),
            ("financial_planning", "Financial planning", "التخطيط المالي"),
            ("where_to_live", "Where to live", "مكان السكن"),
            ("career_education", "Career and education plans", "خطط العمل والتعليم"),
            ("lifestyle_differences", "Lifestyle differences", "اختلافات نمط الحياة"),
            ("long_distance", "Long-distance relationship plans", "خطط علاقة عن بُعد"),
            ("future_expectations", "Future expectations", "توقعات المستقبل"),
            ("readiness_next_step", "Readiness for the next step", "الاستعداد للخطوة التالية"),
        ],
    },
    {
        "key": "feelings",
        "title": "Personal feelings",
        "title_ar": "المشاعر الشخصية",
        "topics": [
            ("difficult_to_tell", "Something difficult to tell my partner", "أمر يصعب إخبار شريكي به"),
            (
                "wish_understood",
                "Something I wish my partner understood",
                "أمر أتمنى أن يفهمه شريكي",
            ),
            ("something_bothering", "Something bothering me", "أمر يزعجني"),
            ("something_worrying", "Something I am worried about", "أمر يقلقني"),
            ("appreciation", "Something I appreciate about my partner", "أمر أقدره في شريكي"),
            ("want_to_change", "Something I want to change about myself", "أمر أريد تغييره في نفسي"),
            ("unsure_feelings", "I am unsure what is wrong with how I feel", "لست متأكدًا مما أشعر به"),
        ],
    },
    {
        "key": "other",
        "title": "Something else",
        "title_ar": "شيء آخر",
        "topics": [
            ("something_else", "Something else I want to talk about", "شيء آخر أريد الحديث عنه"),
        ],
    },
]

TOPIC_INDEX: dict[str, dict] = {
    topic_key: {"key": topic_key, "group": group["key"], "label": label, "label_ar": label_ar}
    for group in TOPIC_GROUPS
    for topic_key, label, label_ar in group["topics"]
}


def topic_catalog() -> list[dict]:
    return [
        {
            "key": group["key"],
            "title": group["title"],
            "title_ar": group["title_ar"],
            "topics": [
                {"key": key, "label": label, "label_ar": label_ar}
                for key, label, label_ar in group["topics"]
            ],
        }
        for group in TOPIC_GROUPS
    ]


def topic_label(topic_key: str) -> str:
    return TOPIC_INDEX.get(topic_key, {}).get("label", topic_key.replace("_", " "))
