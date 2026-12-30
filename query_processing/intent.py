"""Pluggable, conservative rule-based intent classification."""

from __future__ import annotations

import re
from typing import Protocol

from .models import Intent


class IntentClassifier(Protocol):
    """Interface for rule or trained intent classifiers."""

    def classify(self, text: str) -> tuple[Intent, float]:
        """Return an intent and confidence in the range 0 to 1."""


INTENT_RULES: dict[Intent, tuple[str, ...]] = {
    "treatment": (
        "traitement",
        "prendre",
        "prescrire",
        "gestion",
        "management",
        "treatment",
        "administer",
        "give",
        "علاج",
        "يعالج",
        "التدبير",
        "traiter",
        "thérapie",
        "therapy",
        "first-line",
        "première ligne",
        "nécessite",
        "faut-il",
        "doit-il",
        "peut-on donner",
        "should",
        "تعطى",
        "يعطى",
        "التكفل",
    ),
    "dosage": (
        "dose",
        "dosage",
        "posologie",
        "how much",
        "how many",
        "combien",
        "mg",
        "جرعة",
        "كمية",
    ),
    "contraindication": (
        "contre-indication",
        "contre indication",
        "contraindication",
        "contraindications",
        "interdit",
        "avoid",
        "ne pas",
        "مضاد استطباب",
        "موانع",
        "contre-indiqué",
        "contre indiqué",
        "contraindicated",
        "safe",
        "safety",
        "sûr",
        "sans danger",
        "never give",
        "do not give",
        "ne jamais",
        "يمنع",
        "مانع",
        "ممنوع",
        "آمن",
        "لا تعطى",
        "عدم إعطاء",
    ),
    "monitoring": (
        "surveillance",
        "monitoring",
        "follow-up",
        "suivi",
        "control",
        "contrôle",
        "مراقبة",
        "متابعة",
        "فحص",
        "monitor",
        "surveiller",
        "نراقب",
    ),
    "protocol_lookup": (
        "protocole",
        "protocol",
        "directive",
        "guideline",
        "recommandation",
        "recommendation",
        "البرتوكل",
        "البروتوكول",
        "بروتوكول",
        "توجيه",
    ),
}


# Order used only to break ties between intents with the same number of matches.
INTENT_PRIORITY: tuple[Intent, ...] = (
    "dosage", "contraindication", "monitoring", "treatment", "protocol_lookup",
)

# A contraindication cue that is itself negated ("sans contre-indication", "no contraindication")
# does not make the question a contraindication question.
_NEGATED_CONTRAINDICATION = re.compile(
    r"(?:sans|without|no|pas de|aucune?|بدون|لا يوجد)\s+(?:contre[- ]?indication\w*|contraindication\w*|موانع|مانع)",
    re.IGNORECASE,
)


class RuleIntentClassifier:
    """Small multilingual keyword and phrase intent classifier."""

    def classify(self, text: str) -> tuple[Intent, float]:
        if not isinstance(text, str):
            raise TypeError("text must be a string")

        lowered = _NEGATED_CONTRAINDICATION.sub(" ", text.lower())
        matches: dict[Intent, int] = {}
        for intent, phrases in INTENT_RULES.items():
            count = sum(1 for phrase in phrases if phrase in lowered)
            if count:
                matches[intent] = count

        if not matches:
            return "other", 0.0

        ranked = sorted(
            matches.items(), key=lambda item: (-item[1], INTENT_PRIORITY.index(item[0]))
        )
        intent, count = ranked[0]
        confidence = min(0.95, 0.55 + 0.10 * count)
        return intent, confidence
