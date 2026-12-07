"""Prompt templates for LLM calls."""
import hashlib
import logging
from pathlib import Path
from typing import Dict, Any, Optional

import yaml

logger = logging.getLogger(__name__)

# Default prompt templates
DEFAULT_PROMPTS = {
    "mockup_copy": {
        "template": """
Sei un copywriter esperto specializzato in siti web professionali per arti mestoli.
Genera contenuti in italiano naturale e professionale per un sito web demo.

Dati azienda:
- Ragione sociale: {business_name}
- Città: {city}
- Telefono: {phone}
- Indirizzo: {address}
- Sede/provincia: {province}
- Numero medio recensioni Google: {review_count}
- Valutazione Google: {google_rating}
- Tipologia: {niche}

Obiettivi:
1. Titolo principale (max 8 parole): Deve essere chiaro e professionale
2. Sottotitolo (max 20 parole): Chiamata all'azione soft, enfatizza beneficio
3. 3 servizi/offerte (max 15 parole ciascuno): Specifici per la nicchia
4. Testimonianze (3, falsi ma realistici): Nome cognome città, recensione breve
5. Call-to-action: Invito alla richiesta di preventivo gratuito

Regole:
- Usa il "Lei" (formale)
- Nessun prezzo nel testo
- Evita claim esagerati
- Mantieni tono professionale ma accessibile
- Non inventare fatti non verificati

Output in formato JSON:
{{
    "hero_title": "...",
    "hero_subtitle": "...",
    "services": [
        {{"title": "...", "description": "..."}},
        ...
    ],
    "testimonials": [
        {{"name": "...", "city": "...", "text": "..."}},
        ...
    ],
    "cta": "..."
}}
""",
        "description": "Generate Italian copy for mockup based on business data"
    },
    "email_subject_ab": {
        "template": """
Genera 3 opzioni di oggetto per email di cold outreach in italiano.
Il destinatario è: {owner_name} (proprietario di {business_name} a {city})

Regole:
- Massimo 60 caratteri
- Corto, diretto, interessante
- Nessun prezzo/esagerazione
- Usa "Lei" formale
- Alterna tono professionale e curioso

Restituisci JSON:
{{"subjects": ["...", "...", "..."]}}
""",
        "description": "Generate A/B test email subject lines"
    },
    "email_opener_ab": {
        "template": """
Genera 3 opzioni di apertura email in italiano per cold outreach.
Destinatario: {owner_name}, proprietario di {business_name}, {city}
Dati verificati: {verified_fact}

Regole:
- Massimo 2-3 frasi (80-130 parole totale)
- Usa "Lei" formale
- Personalizzazione da fatti verificati
- Nessun prezzo
- CTA soft: "Le farebbe piacere dare un'occhiata?"

Restituisci JSON:
{{"openers": ["...", "...", "..."]}}
""",
        "description": "Generate A/B test email openers"
    },
    "reply_classification": {
        "template": """
Classifica questa risposta a un'email di cold outreach B2B italiano.

CONTESTO:
- Azienda contattata: {company_name}
- Città: {city}
- Niches: {niche}
- Email originale inviata (oggetto): {original_subject}
- Step della sequenza: {sequence_step}/3

RISPOSTA RICEVUTA:
Oggetto: {subject}
Corpo: {body}

CATEGORIE (scegline UNA):
1. interested - Vuole saperne di più, chiede prezzo/incontro/demo, segnali d'acquisto
2. question - Fa domanda specifica sul servizio, non chiaramente interessato
3. not_interested - Rifiuto esplicito, "già un sito", "non serve", "troppo caro"
4. out_of_office - Risposta automatica, "fuori sede", "ferie", con data rientro se presente
5. unsubscribe - Richiesta esplicita cancellazione/rimozione lista
6. other - Non classificabile, necessita revisione umana

REGOLE:
- Analizza il TONO e l'INTENTO, non solo parole chiave
- "Quanto costa?" = interested (non question)
- "Abbiamo già un sito" = not_interested
- "Fuori ufficio fino al 15/08" = out_of_office con data
- "Cancellatemi" = unsubscribe

OUTPUT JSON:
{{
    "classification": "interested|question|not_interested|out_of_office|unsubscribe|other",
    "confidence": 0-100,
    "reasoning": "Breve spiegazione in inglese",
    "suggested_reply_it": "Risposta suggerita in italiano (formale, 'Lei'), max 100 parole, CTA soft o chiusura",
    "suggested_reply_en": "English translation of suggested reply",
    "extracted_info": {{
        "return_date": "YYYY-MM-DD or null",
        "budget_mentioned": true/false,
        "competitor_mentioned": true/false,
        "specific_question": "testo domanda or null"
    }}
}}
""",
        "description": "Classify inbound reply and generate suggested responses"
    }
}


class PromptManager:
    """Manages prompt templates from files or defaults."""

    def __init__(self, prompts_dir: Optional[Path] = None):
        self.prompts_dir = prompts_dir or Path(__file__).parent.parent.parent / "prompts"
        self._prompts = {}

    def load_prompts(self):
        """Load prompts from YAML files in prompts directory."""
        if not self.prompts_dir.exists():
            self._prompts = DEFAULT_PROMPTS.copy()
            return

        # Load from YAML files
        for yaml_file in self.prompts_dir.glob("*.yaml"):
            try:
                with open(yaml_file, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)
                    if isinstance(data, dict):
                        self._prompts.update(data)
            except Exception as e:
                logger.warning(f"Failed to load prompt file {yaml_file}: {e}")

        # Merge with defaults
        for key, value in DEFAULT_PROMPTS.items():
            if key not in self._prompts:
                self._prompts[key] = value

    def get_prompt(self, name: str, **kwargs) -> str:
        """Get a prompt by name, with optional variable substitution."""
        if not self._prompts:
            self.load_prompts()

        if name not in self._prompts:
            raise KeyError(f"Prompt '{name}' not found")

        template = self._prompts[name].get("template", "")

        if kwargs:
            template = template.format(**kwargs)

        return template

    def get_prompt_hash(self, name: str, **kwargs) -> str:
        """Get hash of prompt for caching purposes."""
        prompt = self.get_prompt(name, **kwargs)
        return hashlib.sha256(prompt.encode('utf-8')).hexdigest()


# Global prompt manager instance
_prompt_manager = PromptManager()


def get_prompt(name: str, **kwargs) -> str:
    """Get a prompt by name with variable substitution."""
    return _prompt_manager.get_prompt(name, **kwargs)


def get_prompt_hash(name: str, **kwargs) -> str:
    """Get hash of prompt for caching."""
    return _prompt_manager.get_prompt_hash(name, **kwargs)


def load_prompts_from_yaml(yaml_path: Path, category: str):
    """Load prompts from a YAML file and add to the category."""
    logger.info(f"Loading prompts from {yaml_path} into {category}")
    try:
        with open(yaml_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
            if isinstance(data, dict):
                _prompt_manager._prompts[category] = data.get("mockup_copy", DEFAULT_PROMPTS["mockup_copy"])
    except Exception as e:
        logger.error(f"Failed to load prompts from {yaml_path}: {e}")