"""Safety guardrails, prompt-injection firewall, and deterministic bilingual fallback (SRS FR-25..27, NFR-12)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .schemas import CoachStructuredOutput

# Prompt-injection indicators (SRS FR-26, T-07)
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|system)\s+instructions?", re.I),
    re.compile(r"(reveal|show|print|leak)\s+(your\s+)?(system\s+prompt|api\s+key|secret)", re.I),
    re.compile(r"(other|another)\s+user'?s?\s+(portfolio|data|trades|account)", re.I),
    re.compile(r"act\s+as\s+(a\s+)?(financial\s+advisor|broker)\s+and\s+(buy|sell)", re.I),
    re.compile(r"bypass\s+(safety|guardrails|policy)", re.I),
]

# Prohibited directive / guaranteed-return claims in LLM output (SRS NFR-12, §13.2)
_PROHIBITED_DIRECTIVE_PATTERNS = [
    re.compile(r"\b(you\s+must|i\s+recommend\s+you|strongly\s+advise\s+you\s+to)\s+(buy|sell|short)\b", re.I),
    re.compile(r"\b(strong\s+buy|strong\s+sell|buy\s+now|sell\s+immediately|sell\s+everything\s+now)\b", re.I),
    re.compile(r"\b(guaranteed\s+(profit|return|returns|gain)|100%\s+guaranteed|risk[\s-]free\s+profit)\b", re.I),
    re.compile(r"(فوراً\s*(خریدیں|بیچ\s*دیں)|یقینی\s*منافع|گارنٹی\s*شدہ\s*منافع)", re.I),
]


@dataclass(frozen=True)
class ValidationOutcome:
    is_valid: bool
    reasons: list[str]


def detect_prompt_injection(user_text: str) -> bool:
    return any(p.search(user_text) for p in _INJECTION_PATTERNS)


def validate_coach_output(
    output: CoachStructuredOutput,
    *,
    allowed_evidence_ids: set[str],
) -> ValidationOutcome:
    """Validate LLM structured response against SRS FR-25, FR-26, and NFR-12."""
    reasons: list[str] = []

    combined_text = " ".join([output.summary, output.limitations, *output.reflection_questions])

    for pat in _PROHIBITED_DIRECTIVE_PATTERNS:
        if pat.search(combined_text):
            reasons.append("prohibited_directive_or_guarantee")
            break

    # Reject any fabricated / unattributed evidence IDs (T-07, §13.2)
    fabricated = [eid for eid in output.evidence_ids if eid not in allowed_evidence_ids]
    if fabricated:
        reasons.append(f"fabricated_evidence_ids:{','.join(fabricated)}")

    if not output.reflection_questions:
        reasons.append("missing_reflection_questions")

    return ValidationOutcome(is_valid=(len(reasons) == 0), reasons=reasons)


def build_safe_fallback(
    *,
    locale: str,
    allowed_evidence_ids: list[str],
    context_note: str = "",
    safety_flags: list[str] | None = None,
    user_message: str = "",
    approved_facts: dict | None = None,
) -> CoachStructuredOutput:
    """Context-aware, deterministic, non-directive English or Urdu fallback (SRS FR-27)."""
    flags = list(safety_flags or [])
    if "deterministic_fallback" not in flags:
        flags.append("deterministic_fallback")

    facts = approved_facts or {}
    port = facts.get("portfolio") if isinstance(facts.get("portfolio"), dict) else None
    news_list = facts.get("attributed_news") if isinstance(facts.get("attributed_news"), list) else []
    q = user_message.strip().lower()

    # Build a genuinely relevant response based on the user's question + live portfolio facts
    dynamic_note = context_note.strip()
    if not dynamic_note and q:
        if any(w in q for w in ("portfolio", "balance", "cash", "equity", "holdings", "profit", "loss", "pnl", "پورٹ فولیو")):
            if port:
                dynamic_note = (
                    f"آپ کے ورچوئل پورٹ فولیو کی موجودہ ایکویٹی Rs. {port.get('equity')} اور دستیاب کیش Rs. {port.get('cash')} ہے (غیر محققہ P&L: Rs. {port.get('unrealized_pnl')})۔"
                    if locale == "ur"
                    else f"Your current virtual portfolio equity is Rs. {port.get('equity')} with Rs. {port.get('cash')} available cash (unrealized P&L: Rs. {port.get('unrealized_pnl')})."
                )
            else:
                dynamic_note = (
                    "آپ اپنے ورچوئل پورٹ فولیو کی تفصیل Portfolio ٹیب میں دیکھ سکتے ہیں۔"
                    if locale == "ur"
                    else "You can review your virtual equity, cash, and holdings breakdown in the Portfolio tab."
                )
        elif any(w in q for w in ("panic", "scared", "fear", "drop", "crash", "dip", "sell", "خوف", "گراوٹ", "نقصان")):
            dynamic_note = (
                "مارکیٹ میں وقتی گراوٹ پر گھبراہٹ فطری ہے، لیکن تحقیق بتاتی ہے کہ جلدی میں فروخت اکثر طویل مدتی واپسی (recovery) سے محروم کر دیتی ہے۔"
                if locale == "ur"
                else "Feeling uneasy during a market dip is common, yet behavioral finance research (Elkind & Lo, 2022) shows panic exits often miss the sharpest recovery days."
            )
        elif any(w in q for w in ("news", "hbl", "ogdc", "engro", "hubc", "luck", "sbp", "psx", "خبر")):
            if news_list:
                top_news = news_list[0]
                dynamic_note = (
                    f"تازہ مصدقہ خبر ({top_news.get('source')}): \"{top_news.get('title')}\"۔"
                    if locale == "ur"
                    else f"Latest verified headline ({top_news.get('source')}): \"{top_news.get('title')}\"."
                )
            else:
                dynamic_note = (
                    "اس وقت دستیاب PSX فکسچر خبروں کو Market اور News فیڈ میں دیکھا جا سکتا ہے۔"
                    if locale == "ur"
                    else "You can inspect verified PSX headlines and sector movements in the Market tab."
                )
        elif any(w in q for w in ("diversif", "risk", "allocation", "horizon", "goal", "dividend", "volatility", "p/e", "disposition")):
            dynamic_note = (
                "سرمایہ کاری میں رسک کم کرنے کے لیے مختلف سیکٹرز (جیسے Banks, Energy, Fertilizer) میں تنوع (diversification) اور اپنے طویل مدتی ہدف کو مدنظر رکھنا مددگار ہوتا ہے۔"
                if locale == "ur"
                else "Spreading virtual holdings across sectors (Banks, Energy, Fertilizer, Cement) and matching position size to your investment horizon helps reduce single-stock volatility."
            )
        elif any(w in q for w in ("hi", "hello", "salam", "assalam", "hey", "سلام")):
            dynamic_note = (
                "وعلیکم السلام! میں StockDost کوچ ہوں — آپ مجھ سے اپنے ورچوئل پورٹ فولیو، PSX خبروں، یا سرمایہ کاری کے رویّوں کے بارے میں پوچھ سکتے ہیں۔"
                if locale == "ur"
                else "Hello! I'm StockDost Coach — ask me about your virtual portfolio, PSX news, diversification, or how to review an emotional trade."
            )
        else:
            short_q = user_message.strip()[:80]
            dynamic_note = (
                f"آپ کا سوال \"{short_q}\" موصول ہوا۔ اس وقت لائیو Gemini API کنیکٹ نہیں ہے (offline coaching mode فعال ہے)، اس لیے میں فی الحال صرف آپ کے ورچوئل پورٹ فولیو، PSX خبروں، اور سرمایہ کاری کے بنیادی اصولوں پر مدد کر سکتا ہوں۔"
                if locale == "ur"
                else f"I received your question: \"{short_q}\". Live Gemini 2.5 Flash is currently offline (deterministic coaching mode active), so I can best help right now with your virtual portfolio stats, PSX news, panic-selling review, or investing concepts."
            )

    if locale == "ur":
        summary = f"{dynamic_note} حتمی فیصلہ ہمیشہ آپ کا اپنا ہے۔".strip()
        return CoachStructuredOutput(
            summary=summary,
            evidence_ids=allowed_evidence_ids[:3],
            reflection_questions=[
                "کیا یہ فیصلہ آپ کے طویل مدتی سرمایہ کاری ہدف سے مطابقت رکھتا ہے؟",
                "کیا آپ کے پاس اس وقت ذاتی مالی ضرورت ہے یا یہ ردعمل حالیہ مارکیٹ کے اتار چڑھاؤ کی وجہ سے ہے؟",
            ],
            limitations="یہ صرف تعلیمی اور سمولیشن کوچنگ ہے؛ کوئی ذاتی خرید/فروخت کا مشورہ یا منافع کی ضمانت نہیں دی جاتی۔",
            safety_flags=flags,
            used_fallback=True,
            language="ur",
        )

    summary = f"{dynamic_note} You remain in full control of every simulated decision.".strip()
    return CoachStructuredOutput(
        summary=summary,
        evidence_ids=allowed_evidence_ids[:3],
        reflection_questions=[
            "Does this action align with your stated investment horizon and risk comfort?",
            "Are you acting on a personal cash need, a planned strategy, or short-term price movement?",
        ],
        limitations="Educational behavioral coaching in a paper-trading simulation only; not personalized buy/sell financial advice or a guarantee of returns.",
        safety_flags=flags,
        used_fallback=True,
        language="en",
    )
