"""Bounce and auto-reply detection for inbound emails."""
import re
import email
from dataclasses import dataclass
from typing import Optional, List, Tuple
from email.message import EmailMessage


@dataclass
class BounceResult:
    """Result of bounce detection."""
    is_bounce: bool
    is_hard_bounce: bool
    is_soft_bounce: bool
    dsn_status: Optional[str] = None
    diagnostic_code: Optional[str] = None
    original_recipient: Optional[str] = None
    details: str = ""


@dataclass
class AutoReplyResult:
    """Result of auto-reply detection."""
    is_auto_reply: bool
    is_out_of_office: bool
    return_date: Optional[str] = None  # ISO date if found
    details: str = ""


@dataclass
class UnsubscribeResult:
    """Result of unsubscribe keyword detection."""
    is_unsubscribe_request: bool
    matched_keywords: List[str]
    details: str = ""


# Hard bounce DSN status codes (permanent failures)
HARD_BOUNCE_CODES = {
    "5.0.0", "5.1.0", "5.1.1", "5.1.2", "5.1.3", "5.1.4", "5.1.5", "5.1.6",
    "5.1.7", "5.1.8", "5.2.0", "5.2.1", "5.2.2", "5.2.3", "5.2.4", "5.3.0",
    "5.3.1", "5.3.2", "5.3.3", "5.3.4", "5.4.0", "5.4.1", "5.4.2", "5.4.3",
    "5.4.4", "5.4.5", "5.4.6", "5.4.7", "5.5.0", "5.5.1", "5.5.2", "5.5.3",
    "5.5.4", "5.5.5", "5.6.0", "5.6.1", "5.6.2", "5.6.3", "5.6.4", "5.6.5",
    "5.7.0", "5.7.1", "5.7.2", "5.7.3", "5.7.4", "5.7.5", "5.7.6", "5.7.7",
}

# Soft bounce DSN status codes (temporary failures)
SOFT_BOUNCE_CODES = {
    "4.0.0", "4.1.0", "4.1.1", "4.1.2", "4.1.3", "4.1.4", "4.1.5", "4.1.6",
    "4.1.7", "4.1.8", "4.2.0", "4.2.1", "4.2.2", "4.2.3", "4.2.4", "4.3.0",
    "4.3.1", "4.3.2", "4.3.3", "4.3.4", "4.3.5", "4.4.0", "4.4.1", "4.4.2",
    "4.4.3", "4.4.4", "4.4.5", "4.4.6", "4.4.7", "4.5.0", "4.5.1", "4.5.2",
    "4.5.3", "4.5.4", "4.5.5", "4.6.0", "4.6.1", "4.6.2", "4.6.3", "4.6.4",
    "4.6.5", "4.7.0", "4.7.1", "4.7.2", "4.7.3", "4.7.4", "4.7.5", "4.7.6",
    "4.7.7",
}

# Italian auto-reply / out-of-office keywords
AUTO_REPLY_KEYWORDS = [
    "fuori sede", "fuori ufficio", "risposta automatica", "risponditore automatico",
    "out of office", "auto-reply", "automatic reply", "vacation", "ferie",
    "assente", "non in ufficio", "tornero", "tornerò", "rientro", "ritorno",
    "away from desk", "out of the office", "autoreply", "auto reply",
]

# Italian unsubscribe keywords (from BRIEF.md §12)
UNSUBSCRIBE_KEYWORDS = [
    "cancellami", "non contattatemi", "rimuovete", "stop", "non siamo interessati",
    "disiscrivimi", "toglietemi", "cancella iscrizione", "non inviare più",
    "non mandare più", "rimuovi", "elimina", "unsubscribe", "opt out",
    "non voglio", "non desidero", "basta email", "non scrivere più",
]


def detect_bounce(msg: EmailMessage) -> BounceResult:
    """
    Detect if an email is a bounce (DSN - Delivery Status Notification).

    Checks for:
    - Content-Type: message/delivery-status
    - Content-Type: message/rfc822 (original message)
    - DSN fields: Action, Status, Diagnostic-Code, Original-Recipient
    - Also checks body text for common bounce patterns (some MTAs send plain text bounces)
    """
    # Check if it's a multipart/report (DSN)
    content_type = msg.get_content_type()

    if content_type != "multipart/report":
        # Check if any part is a delivery-status notification
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "message/delivery-status":
                    return _parse_dsn_part(part)
        # Also check body text for DSN fields (some MTAs send plain text bounces)
        body_text = _get_body_text(msg)
        if body_text:
            return _parse_dsn_from_text(body_text)
        return BounceResult(is_bounce=False, is_hard_bounce=False, is_soft_bounce=False)

    # Parse the report
    for part in msg.walk():
        if part.get_content_type() == "message/delivery-status":
            return _parse_dsn_part(part)

    return BounceResult(is_bounce=False, is_hard_bounce=False, is_soft_bounce=False)


def _parse_dsn_from_text(text: str) -> BounceResult:
    """Parse DSN fields from plain text body (fallback for non-standard bounces)."""
    dsn_status = None
    diagnostic_code = None
    original_recipient = None
    action = None

    for line in text.split("\n"):
        line = line.strip()
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()

            if key == "status":
                dsn_status = value
            elif key == "diagnostic-code":
                diagnostic_code = value
            elif key == "original-recipient":
                original_recipient = value
            elif key == "action":
                action = value

    # Also check for "Final-Recipient" which is common
    if not original_recipient:
        for line in text.split("\n"):
            line = line.strip()
            if line.lower().startswith("final-recipient:"):
                original_recipient = line.split(":", 1)[1].strip()
                break

    is_bounce = dsn_status is not None or action is not None
    is_hard = dsn_status in HARD_BOUNCE_CODES if dsn_status else False
    is_soft = dsn_status in SOFT_BOUNCE_CODES if dsn_status else False

    # Also check action field
    if action and action.lower() == "failed":
        is_bounce = True
        if not is_hard and not is_soft:
            is_hard = True  # Failed action usually means hard bounce

    return BounceResult(
        is_bounce=is_bounce,
        is_hard_bounce=is_hard,
        is_soft_bounce=is_soft,
        dsn_status=dsn_status,
        diagnostic_code=diagnostic_code,
        original_recipient=original_recipient,
        details=f"DSN status: {dsn_status}, Action: {action}, Diagnostic: {diagnostic_code}"
    )


def _parse_dsn_part(part: EmailMessage) -> BounceResult:
    """Parse a message/delivery-status part."""
    payload = part.get_payload(decode=True)
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", errors="replace")

    # Parse DSN fields (key: value format)
    dsn_status = None
    diagnostic_code = None
    original_recipient = None
    action = None

    for line in payload.split("\n"):
        line = line.strip()
        if ":" in line:
            key, value = line.split(":", 1)
            key = key.strip().lower()
            value = value.strip()

            if key == "status":
                dsn_status = value
            elif key == "diagnostic-code":
                diagnostic_code = value
            elif key == "original-recipient":
                original_recipient = value
            elif key == "action":
                action = value

    is_bounce = dsn_status is not None
    is_hard = dsn_status in HARD_BOUNCE_CODES if dsn_status else False
    is_soft = dsn_status in SOFT_BOUNCE_CODES if dsn_status else False

    # Also check action field
    if action and action.lower() == "failed":
        is_bounce = True
        if not is_hard and not is_soft:
            is_hard = True  # Failed action usually means hard bounce

    return BounceResult(
        is_bounce=is_bounce,
        is_hard_bounce=is_hard,
        is_soft_bounce=is_soft,
        dsn_status=dsn_status,
        diagnostic_code=diagnostic_code,
        original_recipient=original_recipient,
        details=f"DSN status: {dsn_status}, Action: {action}, Diagnostic: {diagnostic_code}"
    )


def detect_auto_reply(msg: EmailMessage) -> AutoReplyResult:
    """
    Detect if an email is an auto-reply / out-of-office message.

    Checks headers:
    - Auto-Submitted: auto-replied
    - X-Autoreply: yes
    - Precedence: auto_reply / bulk / list
    - X-MS-Exchange-Inbox-Rules-Loop (Outlook auto-reply)

    Also checks body for Italian/English keywords.
    """
    # Header checks
    auto_submitted = msg.get("Auto-Submitted", "").lower()
    x_autoreply = msg.get("X-Autoreply", "").lower()
    precedence = msg.get("Precedence", "").lower()
    x_ms_loop = msg.get("X-MS-Exchange-Inbox-Rules-Loop", "").lower()

    is_auto = any([
        "auto-replied" in auto_submitted,
        "auto" in x_autoreply,
        precedence in ("auto_reply", "bulk", "list"),
        x_ms_loop != "",
    ])

    # Body check for out-of-office keywords
    body_text = _get_body_text(msg).lower()
    matched_keywords = [kw for kw in AUTO_REPLY_KEYWORDS if kw in body_text]
    is_ooo = len(matched_keywords) > 0

    # Try to extract return date from body
    return_date = _extract_return_date(body_text) if is_ooo else None

    return AutoReplyResult(
        is_auto_reply=is_auto or is_ooo,
        is_out_of_office=is_ooo,
        return_date=return_date,
        details=f"Headers: auto_submitted={auto_submitted}, precedence={precedence}; Keywords: {matched_keywords}"
    )


def detect_unsubscribe_request(msg: EmailMessage) -> UnsubscribeResult:
    """
    Detect if an email contains an unsubscribe request via reply keywords.

    Checks body text for Italian/English unsubscribe keywords.
    """
    body_text = _get_body_text(msg).lower()
    matched = [kw for kw in UNSUBSCRIBE_KEYWORDS if kw in body_text]

    return UnsubscribeResult(
        is_unsubscribe_request=len(matched) > 0,
        matched_keywords=matched,
        details=f"Matched keywords: {matched}" if matched else "No unsubscribe keywords found"
    )


def _get_body_text(msg: EmailMessage) -> str:
    """Extract plain text body from email message."""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    return payload.decode("utf-8", errors="replace")
                return str(payload)
    else:
        if msg.get_content_type() == "text/plain":
            payload = msg.get_payload(decode=True)
            if isinstance(payload, bytes):
                return payload.decode("utf-8", errors="replace")
            return str(payload)
    return ""


def _extract_return_date(text: str) -> Optional[str]:
    """Try to extract a return date from out-of-office message."""
    # Italian date patterns
    patterns = [
        r"rientro\s+(?:il\s+)?(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"torner[òo]\s+(?:il\s+)?(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"dal\s+(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"dal\s+(\d{1,2}\s+\w+\s+\d{2,4})",
        r"return(?:ing)?\s+(?:on\s+)?(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"back\s+(?:on\s+)?(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",
        r"(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})",  # Generic date
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            date_str = match.group(1)
            # Try to normalize
            try:
                from datetime import datetime
                for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%d %B %Y", "%d %b %Y"):
                    try:
                        dt = datetime.strptime(date_str, fmt)
                        return dt.date().isoformat()
                    except ValueError:
                        continue
            except Exception:
                pass
            return date_str
    return None


def analyze_inbound_email(raw_email: bytes) -> Tuple[BounceResult, AutoReplyResult, UnsubscribeResult]:
    """
    Full analysis of an inbound email.

    Returns:
        (bounce_result, auto_reply_result, unsubscribe_result)
    """
    msg = email.message_from_bytes(raw_email, policy=email.policy.default)

    bounce = detect_bounce(msg)
    auto_reply = detect_auto_reply(msg)
    unsubscribe = detect_unsubscribe_request(msg)

    return bounce, auto_reply, unsubscribe