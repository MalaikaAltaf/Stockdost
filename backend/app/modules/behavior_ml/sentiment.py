"""Bilingual (English + Urdu / Roman-Urdu) Financial Sentiment Scorer.

Base paper references:
- Malo et al. (2014), JASIST — Financial PhraseBank polarity definitions
- Huang, Wang, & Yang (2023), Contemporary Accounting Research — FinBERT
- Qureshi et al. (2022), IEEE Access — Roman Urdu / Urdu sentiment normalization

Supports optional FinBERT (HuggingFace `ProsusAI/finbert`) when `transformers` is
installed, with an instant CPU-friendly bilingual financial fallback for offline/CI runs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SentimentResult:
    score: float  # [-1.0, +1.0]
    label: str  # "negative" | "neutral" | "positive"
    backend: str  # "finbert" | "bilingual_lexicon_fallback"


# Domain-calibrated English, Urdu script, and Roman-Urdu financial sentiment cues
_NEGATIVE_CUES: dict[str, float] = {
    # English financial cues (Financial PhraseBank / FinBERT domain)
    "crash": 1.0,
    "plunge": 0.95,
    "plunged": 0.95,
    "panic": 1.0,
    "selloff": 0.9,
    "sell-off": 0.9,
    "default": 1.0,
    "loss": 0.75,
    "losses": 0.8,
    "decline": 0.7,
    "declined": 0.7,
    "drop": 0.65,
    "dropped": 0.65,
    "slump": 0.85,
    "downgrade": 0.85,
    "inflation": 0.55,
    "recession": 0.9,
    "deficit": 0.65,
    "fear": 0.85,
    "risk": 0.45,
    "bearish": 0.8,
    "weak": 0.6,
    # Roman Urdu financial / panic cues (Qureshi et al., 2022 domain adaptation)
    "nuqsan": 0.85,
    "nuksan": 0.85,
    "ghata": 0.85,
    "gir": 0.7,
    "gira": 0.75,
    "girawat": 0.8,
    "dar": 0.8,
    "darr": 0.8,
    "khauf": 0.9,
    "bech": 0.5,
    "khatra": 0.75,
    "manfi": 0.7,
    "bura": 0.7,
    "tabah": 0.95,
    # Urdu Nastaliq script cues
    "نقصان": 0.85,
    "خوف": 0.9,
    "گراوٹ": 0.85,
    "مندی": 0.8,
    "خطرہ": 0.75,
    "کمی": 0.65,
    "خسارہ": 0.85,
    "بحران": 0.9,
}

_POSITIVE_CUES: dict[str, float] = {
    # English financial cues
    "profit": 0.8,
    "profits": 0.8,
    "growth": 0.75,
    "surge": 0.9,
    "surged": 0.9,
    "rally": 0.85,
    "gain": 0.7,
    "gains": 0.75,
    "dividend": 0.7,
    "upgrade": 0.85,
    "bullish": 0.8,
    "strong": 0.65,
    "recovery": 0.75,
    "record": 0.6,
    "beat": 0.7,
    "exceeded": 0.75,
    "stable": 0.5,
    # Roman Urdu cues
    "munafa": 0.85,
    "faida": 0.8,
    "behtar": 0.7,
    "tezi": 0.8,
    "acha": 0.65,
    "achha": 0.65,
    "mazboot": 0.75,
    "musbat": 0.75,
    "barh": 0.65,
    "oopar": 0.65,
    # Urdu Nastaliq script cues
    "منافع": 0.85,
    "اضافہ": 0.75,
    "تیزی": 0.8,
    "مضبوط": 0.75,
    "بہتر": 0.7,
    "مثبت": 0.75,
    "فائدہ": 0.8,
}

_NEGATIONS = {"not", "no", "never", "nahi", "nahin", "na", "نہیں", "نہ"}


class FinancialSentimentAnalyzer:
    """Scores English, Urdu, and Roman-Urdu financial headlines & user reflections."""

    def __init__(self, use_finbert: bool = False) -> None:
        self._finbert_pipe = None
        if use_finbert:
            try:
                from transformers import pipeline  # type: ignore

                self._finbert_pipe = pipeline(
                    "sentiment-analysis",
                    model="ProsusAI/finbert",
                    tokenizer="ProsusAI/finbert",
                )
            except Exception:
                self._finbert_pipe = None

    def score_text(self, text: str) -> SentimentResult:
        cleaned = text.strip()
        if not cleaned:
            return SentimentResult(score=0.0, label="neutral", backend="bilingual_lexicon_fallback")

        # Use FinBERT for pure ASCII/English when enabled and available
        if self._finbert_pipe is not None and cleaned.isascii():
            out = self._finbert_pipe(cleaned[:512])[0]
            lbl = out["label"].lower()
            conf = float(out["score"])
            if lbl == "positive":
                val = conf
            elif lbl == "negative":
                val = -conf
            else:
                val = 0.0
            return SentimentResult(score=round(val, 4), label=lbl, backend="finbert")

        tokens = re.findall(r"[\w\u0600-\u06FF'-]+", cleaned.lower())
        pos_sum = 0.0
        neg_sum = 0.0

        for idx, tok in enumerate(tokens):
            prev_negated = idx > 0 and tokens[idx - 1] in _NEGATIONS
            if tok in _POSITIVE_CUES:
                w = _POSITIVE_CUES[tok]
                if prev_negated:
                    neg_sum += w * 0.85
                else:
                    pos_sum += w
            elif tok in _NEGATIVE_CUES:
                w = _NEGATIVE_CUES[tok]
                if prev_negated:
                    pos_sum += w * 0.65
                else:
                    neg_sum += w

        total = pos_sum + neg_sum
        if total == 0.0:
            return SentimentResult(score=0.0, label="neutral", backend="bilingual_lexicon_fallback")

        raw = (pos_sum - neg_sum) / (total + 0.5)
        score = round(max(-1.0, min(1.0, raw)), 4)
        if score >= 0.15:
            label = "positive"
        elif score <= -0.15:
            label = "negative"
        else:
            label = "neutral"

        return SentimentResult(score=score, label=label, backend="bilingual_lexicon_fallback")
