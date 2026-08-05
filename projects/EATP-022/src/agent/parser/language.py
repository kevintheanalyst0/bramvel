"""Spanish/English detection -- a closed-vocabulary stopword vote, not a
language-ID model. `docs/governance/stack.md` names no NLP/language-detection
library, and a ~20-word stopword list is enough to call ES vs EN correctly on
the short business questions this project handles (see evals/ for the
measured split).
"""

from __future__ import annotations

_ES_STOPWORDS = {
    "el",
    "la",
    "los",
    "las",
    "de",
    "del",
    "en",
    "por",
    "para",
    "que",
    "cual",
    "cuál",
    "cuanto",
    "cuánto",
    "cuantos",
    "cuántos",
    "cuales",
    "cuáles",
    "fue",
    "fueron",
    "es",
    "trimestre",
    "mes",
    "año",
    "ano",
    "fecha",
    "vendimos",
    "vendieron",
    "cuánta",
    "cuanta",
    "nuestra",
    "nuestro",
    "tenemos",
}
_EN_STOPWORDS = {
    "the",
    "of",
    "in",
    "for",
    "what",
    "which",
    "how",
    "was",
    "were",
    "is",
    "are",
    "quarter",
    "month",
    "year",
    "date",
    "did",
    "we",
    "sell",
    "sold",
    "our",
    "have",
    "last",
    "this",
}


def detect_language(question: str) -> str:
    """Returns "es" or "en". Ties (including zero signal from either list,
    e.g. a bare metric name with no stopwords at all) default to "en" --
    English is this project's fallback language per its charter.
    """
    tokens = {t.strip(".,?¿!¡").lower() for t in question.split()}
    es_hits = len(tokens & _ES_STOPWORDS)
    en_hits = len(tokens & _EN_STOPWORDS)
    has_es_accent_or_punct = any(ch in question for ch in "áéíóúñ¿¡")
    if es_hits > en_hits or (es_hits == en_hits and has_es_accent_or_punct):
        return "es"
    return "en"
