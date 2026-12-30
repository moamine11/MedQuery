"""Pluggable, conservative rule-based intent classification."""

from __future__ import annotations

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
        "توجيه",
    ),
}


class RuleIntentClassifier:
    """Small multilingual keyword and phrase intent classifier."""

    def classify(self, text: str) -> tuple[Intent, float]:
        if not isinstance(text, str):
            raise TypeError("text must be a string")

        lowered = text.lower()
        matches: dict[Intent, int] = {}
        for intent, phrases in INTENT_RULES.items():
            count = sum(1 for phrase in phrases if phrase in lowered)
            if count:
                matches[intent] = count

        if not matches:
            return "other", 0.0

        ranked = sorted(matches.items(), key=lambda item: (-item[1], item[0]))
        intent, count = ranked[0]
        confidence = min(0.95, 0.55 + 0.10 * count)
        return intent, confidence
