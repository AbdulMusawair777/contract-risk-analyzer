"""
AI analysis engine. Wraps Google Gemini (free tier) as the primary LLM
provider, with structured JSON prompting for reliable parsing and an
explicit retry-with-repair step since LLMs occasionally emit near-valid
JSON (trailing commas, stray markdown fences).
"""
import os
import json
import re
import time
import google.generativeai as genai
from dotenv import load_dotenv

# Google deprecates/shuts down old Gemini model versions on a fairly
# aggressive schedule (Gemini 1.5 and 2.0 Flash are both fully shut down
# as of mid-2026), so a hardcoded model string here is a known future
# staleness risk. DEFAULT_MODEL_NAME is the fallback; GEMINI_MODEL_NAME
# in .env overrides it without needing a code change if/when this default
# is eventually deprecated too. See https://ai.google.dev/gemini-api/docs/models
# for the current model list.
DEFAULT_MODEL_NAME = "gemini-3.5-flash"  # GA/stable as of July 2026, free tier

_configured = False


class AIEngineError(Exception):
    pass


def _configure():
    """
    Configures the Gemini client, reading GEMINI_API_KEY fresh from the
    environment on every call (until successfully configured) rather than
    caching it at module-import time. A module-level constant would freeze
    whatever value existed the first time this module was imported in the
    running process — so editing .env and restarting the Streamlit *script*
    without restarting the underlying *process* (or importing this module
    before python-dotenv has run) would silently keep using a stale/missing
    key. Calling load_dotenv() here too makes this module self-sufficient:
    it doesn't depend on the entrypoint script having loaded .env first.
    """
    global _configured
    if _configured:
        return
    load_dotenv()
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise AIEngineError(
            "GEMINI_API_KEY is not set. Add it to your .env file. "
            "Get a free key at https://aistudio.google.com/apikey"
        )
    genai.configure(api_key=api_key)
    _configured = True


def _get_model_name() -> str:
    """Read fresh each call (same rationale as _configure) so a GEMINI_MODEL_NAME
    change in .env takes effect without needing a full process restart."""
    return os.environ.get("GEMINI_MODEL_NAME", DEFAULT_MODEL_NAME)


def _clean_json_response(raw: str) -> str:
    """Strip markdown code fences and trailing commas the model sometimes adds."""
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)  # trailing commas before } or ]
    return text.strip()


def _call_gemini(prompt: str, max_retries: int = 3, temperature: float = 0.2) -> str:
    _configure()
    model = genai.GenerativeModel(_get_model_name())

    last_error = None
    for attempt in range(max_retries):
        try:
            response = model.generate_content(
                prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=temperature,
                    max_output_tokens=4096,
                ),
            )
            if not response.candidates:
                raise AIEngineError("Model returned no candidates (possibly blocked by safety filters).")
            return response.text
        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                time.sleep(1.5 * (attempt + 1))  # backoff for rate limits
                continue
    raise AIEngineError(f"AI request failed after {max_retries} attempts: {last_error}")


def _parse_json_response(raw: str, context: str = "") -> dict:
    cleaned = _clean_json_response(raw)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        # One repair attempt: ask the model to fix its own broken JSON
        try:
            repair_prompt = (
                f"The following text was supposed to be valid JSON but failed to parse "
                f"with error: {e}. Return ONLY the corrected, valid JSON — no explanation, "
                f"no markdown fences.\n\nBROKEN JSON:\n{cleaned}"
            )
            repaired = _call_gemini(repair_prompt, max_retries=2, temperature=0.0)
            return json.loads(_clean_json_response(repaired))
        except Exception:
            raise AIEngineError(f"Failed to parse AI response as JSON ({context}): {e}")


# ---------------------------------------------------------------------------
# Clause / metadata extraction
# ---------------------------------------------------------------------------

EXTRACTION_PROMPT = """You are a legal document analysis AI. Analyze the contract text below and extract structured information.

Respond with ONLY valid JSON matching this exact schema (no markdown, no explanation):

{{
  "contract_type": "string - e.g. Employment Agreement, NDA, Service Agreement, Lease, etc.",
  "parties": ["array of party names/roles identified"],
  "effective_date": "string date or null if not found",
  "expiry_date": "string date or null if not found",
  "payment_terms": "string summary of payment terms, or null if not applicable",
  "renewal_clause": "string summary of renewal terms, or null if absent",
  "confidentiality_clause": "string summary of confidentiality obligations, or null if absent",
  "termination_clause": "string summary of termination conditions, or null if absent",
  "responsibilities": "string summary of key obligations of each party"
}}

Rules:
- If a field cannot be found in the document, use null (not an empty string, not "N/A").
- Be concise but specific — quote key numbers, timeframes, and conditions where present.
- Do not invent information not present in the text.

CONTRACT TEXT:
{text}
"""


def extract_clauses(text: str) -> dict:
    truncated = text[:15000]  # keep prompt within safe context bounds
    prompt = EXTRACTION_PROMPT.format(text=truncated)
    raw = _call_gemini(prompt)
    result = _parse_json_response(raw, context="clause extraction")

    expected_keys = [
        "contract_type", "parties", "effective_date", "expiry_date", "payment_terms",
        "renewal_clause", "confidentiality_clause", "termination_clause", "responsibilities",
    ]
    for key in expected_keys:
        result.setdefault(key, None)
    return result


# ---------------------------------------------------------------------------
# Risk detection
# ---------------------------------------------------------------------------

RISK_DETECTION_PROMPT = """You are a legal risk assessment AI. Carefully review the contract text below and identify potential risks.

Look specifically for:
1. MISSING CLAUSES - standard protections that should exist but don't (e.g. no termination clause, no liability cap, no dispute resolution mechanism)
2. HIGH-RISK CONDITIONS - terms that create significant exposure (e.g. unlimited liability, one-sided indemnification, auto-renewal without notice)
3. AMBIGUOUS STATEMENTS - vague language that could be interpreted multiple ways
4. UNUSUAL PAYMENT TERMS - non-standard payment structures, unclear penalties, or unfavorable timing
5. LEGAL RED FLAGS - clauses that may be unenforceable, unusually one-sided, or against standard practice

Respond with ONLY valid JSON matching this exact schema (no markdown, no explanation):

{{
  "overall_risk_score": <float 0-100, where 0 is no risk and 100 is extremely high risk>,
  "findings": [
    {{
      "risk_type": "missing_clause | high_risk_condition | ambiguous_statement | unusual_payment | legal_red_flag",
      "title": "short title of the issue",
      "description": "explanation of why this is a risk and its potential impact",
      "severity": "low | medium | high | critical",
      "confidence_score": <float 0-1>,
      "source_excerpt": "short relevant quote from the document, or null if this is about something missing"
    }}
  ]
}}

Rules:
- Include every genuine risk you find; do not limit yourself to a fixed count.
- confidence_score reflects how certain you are this is actually a risk, not how severe it is.
- For missing_clause findings, source_excerpt should be null since there's nothing to quote.
- Be specific and actionable in descriptions — explain the "so what," not just the "what."

CONTRACT TEXT:
{text}
"""


def detect_risks(text: str) -> dict:
    truncated = text[:15000]
    prompt = RISK_DETECTION_PROMPT.format(text=truncated)
    raw = _call_gemini(prompt, temperature=0.15)
    result = _parse_json_response(raw, context="risk detection")

    result.setdefault("overall_risk_score", 0.0)
    result.setdefault("findings", [])

    # Defensive normalization in case the model drifts from the schema
    valid_types = {"missing_clause", "high_risk_condition", "ambiguous_statement", "unusual_payment", "legal_red_flag"}
    valid_severities = {"low", "medium", "high", "critical"}
    cleaned_findings = []
    for f in result["findings"]:
        if not isinstance(f, dict):
            continue
        f["risk_type"] = f.get("risk_type") if f.get("risk_type") in valid_types else "legal_red_flag"
        f["severity"] = f.get("severity") if f.get("severity") in valid_severities else "medium"
        f["confidence_score"] = max(0.0, min(1.0, float(f.get("confidence_score", 0.5))))
        f.setdefault("source_excerpt", None)
        f.setdefault("title", "Untitled risk finding")
        f.setdefault("description", "")
        cleaned_findings.append(f)
    result["findings"] = cleaned_findings

    try:
        result["overall_risk_score"] = max(0.0, min(100.0, float(result["overall_risk_score"])))
    except (TypeError, ValueError):
        result["overall_risk_score"] = 0.0

    return result


# ---------------------------------------------------------------------------
# Summarization
# ---------------------------------------------------------------------------

SUMMARY_PROMPT = """You are a legal document summarization AI. Produce a clear, business-friendly summary of the contract below.

Respond with ONLY valid JSON matching this exact schema (no markdown, no explanation):

{{
  "executive_summary": "2-4 sentence plain-language overview of what this contract is and does",
  "key_obligations": ["array of the main obligations each party has, phrased as short bullet points"],
  "important_dates": ["array of important dates/deadlines mentioned, phrased as 'Event - Date'"],
  "important_clauses": ["array of the most important clauses to be aware of, briefly described"],
  "recommended_actions": ["array of specific, actionable recommendations for the reader before signing/proceeding"]
}}

Write for a business audience, not lawyers — avoid unexplained legal jargon.

CONTRACT TEXT:
{text}
"""


def generate_summary(text: str) -> dict:
    truncated = text[:15000]
    prompt = SUMMARY_PROMPT.format(text=truncated)
    raw = _call_gemini(prompt, temperature=0.3)
    result = _parse_json_response(raw, context="summary generation")

    for key in ["key_obligations", "important_dates", "important_clauses", "recommended_actions"]:
        result.setdefault(key, [])
    result.setdefault("executive_summary", "")
    return result


# ---------------------------------------------------------------------------
# Semantic Q&A over a specific document (used by semantic search / chat)
# ---------------------------------------------------------------------------

QA_PROMPT = """You are answering a question about a specific contract using only the relevant excerpts provided below.
If the excerpts don't contain enough information to answer confidently, say so explicitly rather than guessing.

RELEVANT EXCERPTS:
{context}

QUESTION: {question}

Provide a direct, concise answer grounded only in the excerpts above. Cite which excerpt number(s) you used.
"""


def answer_question(question: str, context_chunks: list) -> str:
    context = "\n\n".join(f"[Excerpt {i+1}]: {c}" for i, c in enumerate(context_chunks))
    prompt = QA_PROMPT.format(context=context, question=question)
    return _call_gemini(prompt, temperature=0.1)


def full_analysis(text: str) -> dict:
    """Runs extraction, risk detection, and summarization as one combined pass."""
    return {
        "extraction": extract_clauses(text),
        "risk": detect_risks(text),
        "summary": generate_summary(text),
    }
