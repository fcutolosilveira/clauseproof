"""Local PII redaction for ClauseProof (stdlib-only, no third-party dependencies).

Masks personally identifiable information (PII) locally -- BEFORE any text is
sent to an external service (e.g., the Nebius Token Factory VL API) -- so raw
identifiers never leave the machine.

Redacted categories and placeholders:
    - Email addresses              -> [EMAIL_REDACTED]
    - Phone numbers                -> [PHONE_REDACTED]
    - Brazilian CPF / CNPJ, US SSN -> [ID_REDACTED]

`redact_text` returns `(redacted_text, counts)` where counts always contains
every category key (initialized to 0) for a deterministic, auditable schema:
    {"email": int, "phone": int, "cpf": int, "cnpj": int, "ssn": int}

Patterns are processed in a fixed order (email -> CNPJ -> CPF -> SSN -> phone)
so structured document IDs are never mislabeled as phone numbers.

Privacy-first design decisions (documented, deterministic):
    - No check-digit validation: anything SHAPED like a CPF/CNPJ/SSN is
      redacted even if the digits are invalid. For redaction, false positives
      (extra masking) are far cheaper than false negatives (PII leaks).
    - Bare 11-digit and 14-digit digit runs are treated as CPF/CNPJ, so a
      run-on phone number without separators may be labeled [ID_REDACTED].
    - Phone candidates must contain 9-15 digits total; this rejects common
      non-phone numbers such as ISO dates (2024-01-15, 8 digits) and prices
      (48.500,00). 8-digit local phones (e.g., 3456-7890) are NOT covered.
    - Numbers immediately preceded by a word character, dot, or dash (e.g.,
      CNJ process numbers like 0001234-56.2024.8.26.0100) are never matched
      as phones, avoiding mid-number false positives.
"""

import re

EMAIL_PLACEHOLDER = "[EMAIL_REDACTED]"
PHONE_PLACEHOLDER = "[PHONE_REDACTED]"
ID_PLACEHOLDER = "[ID_REDACTED]"

# Local part: letters/digits/._%+- ; domain: letters/digits/.- plus a TLD.
EMAIL_RE = re.compile(r"[\w.+%-]+@[\w.\-]+\.[A-Za-z]{2,}")

# CNPJ: XX.XXX.XXX/YYYY-ZZ (separators optional); exactly 14 digits total.
CNPJ_RE = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")

# CPF: XXX.XXX.XXX-XX (separators optional); exactly 11 digits total.
CPF_RE = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")

# US SSN: XXX-XX-XXXX (dashes required so bare 9-digit runs are not touched).
SSN_RE = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")

# Phone: optional +country code and/or (area code), then 2-5 digit chunks.
# Separators between chunks: spaces/tabs, dots, or dashes (never newlines, so
# numbers on separate lines are never merged into one match).
PHONE_RE = re.compile(
    r"(?<![\w.\-])"          # start boundary: not inside a word/number
    r"(?:\+\d{1,3}[ \t.\-]*)?"   # optional international country code
    r"(?:\(\d{1,4}\)[ \t.\-]*)?"  # optional area code in parentheses
    r"\d{2,5}"                # first chunk
    r"(?:[ \t.\-]?\d{2,5}){1,3}"  # 1-3 more chunks (separator optional)
    r"(?!\w)"                 # end boundary: not followed by a word char
)

_MIN_PHONE_DIGITS = 9
_MAX_PHONE_DIGITS = 15


def _substitute(pattern: re.Pattern, text: str, placeholder: str,
                counts: dict, category: str) -> str:
    """Replace every match of `pattern`, bumping `counts[category]` each time."""

    def _replace(_match: re.Match) -> str:
        counts[category] += 1
        return placeholder

    return pattern.sub(_replace, text)


def _replace_phone(match: re.Match, counts: dict) -> str:
    """Keep the match unless it has a plausible phone digit count (9-15)."""
    digits = re.sub(r"\D", "", match.group(0))
    if not (_MIN_PHONE_DIGITS <= len(digits) <= _MAX_PHONE_DIGITS):
        return match.group(0)  # e.g., an ISO date (2024-01-15) or a price
    counts["phone"] += 1
    return PHONE_PLACEHOLDER


def redact_text(text: str) -> tuple[str, dict[str, int]]:
    """Mask emails, phones, and CPF/CNPJ/SSN IDs in `text`.

    Args:
        text: Plain text to redact. Must be a `str`.

    Returns:
        A tuple `(redacted_text, counts)` where `counts` maps each category
        ("email", "phone", "cpf", "cnpj", "ssn") to the number of matches
        replaced. All keys are always present, even when zero.

    Raises:
        TypeError: If `text` is not a `str`.
    """
    if not isinstance(text, str):
        raise TypeError(f"redact_text expects str, got {type(text).__name__}")

    counts: dict[str, int] = {"email": 0, "phone": 0, "cpf": 0, "cnpj": 0, "ssn": 0}

    text = _substitute(EMAIL_RE, text, EMAIL_PLACEHOLDER, counts, "email")
    text = _substitute(CNPJ_RE, text, ID_PLACEHOLDER, counts, "cnpj")
    text = _substitute(CPF_RE, text, ID_PLACEHOLDER, counts, "cpf")
    text = _substitute(SSN_RE, text, ID_PLACEHOLDER, counts, "ssn")

    text = PHONE_RE.sub(lambda m: _replace_phone(m, counts), text)

    return text, counts