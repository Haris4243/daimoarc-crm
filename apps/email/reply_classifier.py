"""Reply classification for inbound emails."""
import re
import logging
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from email.message import EmailMessage

from apps.llm.gateway import LLMGateway, LLMRequest
from apps.llm.schemas import LLMSchemaValidator
from apps.llm.prompts import get_prompt

logger = logging.getLogger(__name__)


@dataclass
class ClassificationResult:
    """Result of reply classification."""
    classification: str  # interested, question, not_interested, out_of_office, unsubscribe, other
    confidence: int  # 0-100
    reasoning: str
    suggested_reply_it: Optional[str] = None
    suggested_reply_en: Optional[str] = None
    extracted_info: Dict[str, Any] = None

    def __post_init__(self):
        if self.extracted_info is None:
            self.extracted_info = {}


# Rule-based keywords for each category
INTERESTED_KEYWORDS = [
    "interessato", "interessata", "vorrei", "vorremmo", "mi interessa", "ci interessa",
    "quanto costa", "qual è il prezzo", "preventivo", "quotazione", "costi",
    "incontro", "chiamata", "call", "videochiamata", "meeting", "appuntamento",
    "demo", "dimostrazione", "vedere", "visionare", "prova",
    "maggiori informazioni", "più info", "dettagli", "approfondire",
    "parlare", "sentire", "contattare", "risentirci",
    "quando", "come funziona", "cosa include", "servizi",
    "interested", "would like", "price", "quote", "meeting", "call", "demo",
]

QUESTION_KEYWORDS = [
    "come", "cosa", "quale", "quali", "quanto tempo", "tempi", "tempistica",
    "funziona", "lavorate", "fate", "offrite", "servizi", "cosa include",
    "garanzia", "supporto", "manutenzione", "aggiornamenti",
    "seo", "google ads", "pubblicità", "pubblicita", "automazione", "ai",
    "how", "what", "which", "how long", "timeline", "do you", "services",
]

NOT_INTERESTED_KEYWORDS = [
    "non interessato", "non interessata", "non ci interessa", "già un sito",
    "abbiamo già", "abbiamo un sito", "sito web fatto", "già fatto",
    "non serve", "non serve nulla", "a posto così", "va bene così",
    "non abbiamo budget", "budget", "troppo caro", "costoso",
    "già un fornitore", "già un'agenzia", "già un partner",
    "non contattare", "non chiamare", "non scrivere",
    "not interested", "already have", "have a website", "no budget",
]

OUT_OF_OFFICE_KEYWORDS = [
    "fuori sede", "fuori ufficio", "risposta automatica", "risponditore automatico",
    "out of office", "auto-reply", "automatic reply", "vacation", "ferie",
    "assente", "non in ufficio", "tornero", "tornerò", "rientro", "ritorno",
    "away from desk", "out of the office", "autoreply", "auto reply",
]

UNSUBSCRIBE_KEYWORDS = [
    "cancellami", "non contattatemi", "rimuovete", "stop", "non siamo interessati",
    "disiscrivimi", "toglietemi", "cancella iscrizione", "non inviare più",
    "non mandare più", "rimuovi", "elimina", "unsubscribe", "opt out",
    "non voglio", "non desidero", "basta email", "non scrivere più",
]


def classify_with_rules(body_text: str, subject: str = "") -> ClassificationResult:
    """
    Rule-based classification using keyword matching.

    Returns ClassificationResult with confidence based on keyword matches.
    """
    text = (subject + " " + body_text).lower()

    # Check each category
    scores = {}
    matched = {}

    for category, keywords in [
        ("interested", INTERESTED_KEYWORDS),
        ("question", QUESTION_KEYWORDS),
        ("not_interested", NOT_INTERESTED_KEYWORDS),
        ("out_of_office", OUT_OF_OFFICE_KEYWORDS),
        ("unsubscribe", UNSUBSCRIBE_KEYWORDS),
    ]:
        matches = [kw for kw in keywords if kw in text]
        matched[category] = matches
        scores[category] = len(matches)

    # Determine winner
    if not any(scores.values()):
        return ClassificationResult(
            classification="other",
            confidence=30,
            reasoning="No keyword matches found",
        )

    # Priority: unsubscribe > out_of_office > not_interested > interested > question
    priority = ["unsubscribe", "out_of_office", "not_interested", "interested", "question"]

    best_category = max(priority, key=lambda c: (scores[c] > 0, scores[c], priority.index(c)))
    best_score = scores[best_category]

    # Calculate confidence (max 90 for rules, leave room for LLM to boost)
    confidence = min(90, 40 + best_score * 15)

    return ClassificationResult(
        classification=best_category,
        confidence=confidence,
        reasoning=f"Rule-based: matched {best_category} keywords: {matched[best_category]}",
        extracted_info={"rule_matches": matched},
    )


async def classify_with_llm(
    body_text: str,
    subject: str,
    gateway: LLMGateway,
    context: Optional[Dict[str, Any]] = None
) -> ClassificationResult:
    """
    LLM-based classification for ambiguous cases.

    Uses structured prompt to classify and generate suggested replies.
    """
    prompt = get_prompt(
        "reply_classification",
        subject=subject,
        body=body_text,
        context=context or {},
    )

    try:
        response = await gateway.generate(
            prompt=prompt,
            schema_name="reply_classification",
            temperature=0.3,
            max_tokens=800,
        )

        # Parse JSON response
        import json
        data = json.loads(response.content)

        validator = LLMSchemaValidator.validate_reply_classification(response.content)

        return ClassificationResult(
            classification=validator.classification,
            confidence=validator.confidence,
            reasoning=validator.reasoning,
            suggested_reply_it=validator.suggested_reply_it,
            suggested_reply_en=validator.suggested_reply_en,
            extracted_info=validator.extracted_info,
        )

    except Exception as e:
        logger.warning(f"LLM classification failed: {e}")
        return ClassificationResult(
            classification="other",
            confidence=10,
            reasoning=f"LLM error: {e}",
        )


async def classify_reply(
    body_text: str,
    subject: str,
    gateway: Optional[LLMGateway] = None,
    context: Optional[Dict[str, Any]] = None,
    llm_threshold: int = 70
) -> ClassificationResult:
    """
    Main classification function: rules first, LLM fallback for low confidence.

    Args:
        body_text: Plain text body of the reply
        subject: Email subject
        gateway: LLMGateway instance (optional, created if not provided)
        context: Additional context (company info, previous emails, etc.)
        llm_threshold: Confidence below which to use LLM (default 70)

    Returns:
        ClassificationResult with classification, confidence, and suggested replies
    """
    # Rule-based first pass
    result = classify_with_rules(body_text, subject)

    # If confidence is high enough, return early
    if result.confidence >= llm_threshold:
        return result

    # Otherwise try LLM (if gateway provided)
    if gateway:
        llm_result = await classify_with_llm(body_text, subject, gateway, context)

        # Use LLM result if it has higher confidence
        if llm_result.confidence > result.confidence:
            return llm_result

        # Or combine: use LLM's suggested replies with rule classification
        if llm_result.suggested_reply_it or llm_result.suggested_reply_en:
            result.suggested_reply_it = llm_result.suggested_reply_it
            result.suggested_reply_en = llm_result.suggested_reply_en
            result.reasoning += f"; LLM suggested replies"

    return result


def generate_suggested_replies(
    classification: str,
    company_name: str,
    owner_name: Optional[str] = None,
    language: str = "it"
) -> tuple[str, str]:
    """
    Generate fallback suggested replies when LLM is unavailable.

    Returns (italian_reply, english_reply)
    """
    greeting_it = f"Gentile {owner_name or 'Titolare'}"
    greeting_en = f"Dear {owner_name or 'Owner'}"
    closing_it = "Cordiali saluti,\nHaris | DaimoArc"
    closing_en = "Best regards,\nHaris | DaimoArc"

    if classification == "interested":
        body_it = f"{greeting_it},\n\ngrazie per l'interesse! Sarei felice di organizzare una breve chiamata per capire le sue esigenze e mostrarle come possiamo aiutare {company_name}. Quando le farebbe comodo?\n\n{closing_it}"
        body_en = f"{greeting_en},\n\nthank you for your interest! I'd be happy to schedule a brief call to understand your needs and show how we can help {company_name}. When would be convenient?\n\n{closing_en}"

    elif classification == "question":
        body_it = f"{greeting_it},\n\ngrazie per la domanda. Risponderò volentieri: [risposta personalizzata in base alla domanda]. Se ha altre domande o vuole approfondire, sono a disposizione.\n\n{closing_it}"
        body_en = f"{greeting_en},\n\nthank you for your question. I'll be happy to answer: [personalized answer based on question]. If you have other questions or want to learn more, I'm here.\n\n{closing_en}"

    elif classification == "not_interested":
        body_it = f"{greeting_it},\n\ncapisco perfettamente, la ringrazio per la risposta sincera. Non la disturberò più. Le auguro buon lavoro con {company_name}.\n\n{closing_it}"
        body_en = f"{greeting_en},\n\nI completely understand, thank you for the honest response. I won't bother you again. Best of luck with {company_name}.\n\n{closing_en}"

    elif classification == "out_of_office":
        body_it = f"{greeting_it},\n\nnessuna azione necessaria - questa è una risposta automatica. La ricontatterò al suo rientro.\n\n{closing_it}"
        body_en = f"{greeting_en},\n\nno action needed - this is an auto-reply. I'll follow up when you return.\n\n{closing_en}"

    else:  # unsubscribe or other
        body_it = f"{greeting_it},\n\nricevuto. La rimuoverò immediatamente dalla lista contatti. Non riceverà più comunicazioni da noi.\n\n{closing_it}"
        body_en = f"{greeting_en},\n\nreceived. I'll remove you from our contact list immediately. You won't receive further communications from us.\n\n{closing_en}"

    return body_it, body_en