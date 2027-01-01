"""What the service answers, as JSON. Never a detail of a failure, an address or a key."""

from assistant.answer import Statement
from assistant.quote_check import find_quote
from assistant.systems import Kind, Outcome
from pipeline.manifest import LICENCE, SOURCE
from pipeline.passages import Passage

DISCLAIMER = "Cet outil informe. Il ne remplace pas un conseil juridique ni le site officiel."

ABSTENTION = "Les fiches officielles trouvées ne permettent pas de répondre à cette question."
# What is wrong with the request: nothing failed in the service
REFUSALS = {
    "busy": "Une autre question est en cours. Réessayez dans un instant.",
    "invalid_request": 'La demande doit être un objet JSON avec le seul champ "question".',
    "request_too_large": "La demande est trop grosse.",
    "empty_question": "La question est vide.",
    "question_too_long": "La question dépasse 500 caractères.",
}
ERRORS = {
    "search_unavailable": "la recherche dans les fiches est indisponible.",
    "model_unavailable": "le modèle de réponse est indisponible.",
    "model_error": "le modèle de réponse a refusé la demande ou répondu de travers.",
    "invalid_reply": "la réponse du modèle est inutilisable.",
    "not_ready": "l'index des fiches n'est pas prêt ou la base de données est injoignable.",
    "internal_error": "une erreur inattendue s'est produite.",
}


def from_outcome(outcome: Outcome, snapshot_date: str | None) -> dict:
    if outcome.kind is Kind.ERROR:
        return error(outcome.reason.value, snapshot_date)
    passages = outcome.search.passages if outcome.search else ()
    if outcome.kind is Kind.ABSTENTION:
        closest = {}
        for passage in passages:
            closest.setdefault(passage.sheet_id, _sheet(passage))
        return _reply(
            Kind.ABSTENTION,
            outcome.reason.value,
            ABSTENTION,
            snapshot_date,
            closest_sheets=list(closest.values()),
        )
    statements = [_statement(s, passages[s.passage - 1]) for s in outcome.statements]
    return _reply(Kind.ANSWER, None, None, snapshot_date, statements=statements)


def error(reason: str, snapshot_date: str | None = None) -> dict:
    """No answer and no abstention: it says nothing about what the sheets hold."""
    message = REFUSALS.get(reason) or f"Erreur technique : {ERRORS[reason]}"
    return _reply(Kind.ERROR, reason, message, snapshot_date)


def credit(snapshot_date: str | None, searched: bool) -> str:
    """The source, with the date of the sheets when they were looked at."""
    text = f"Source : {SOURCE}, {LICENCE}."
    if snapshot_date:
        date = "/".join(reversed(snapshot_date.split("-")))
        return f"{text} Fiches téléchargées : version du {date}."
    return f"{text} Fiches téléchargées : version de date inconnue." if searched else text


def _reply(
    kind: Kind,
    reason: str | None,
    message: str | None,
    snapshot_date: str | None,
    statements: list | None = None,
    closest_sheets: list | None = None,
) -> dict:
    return {
        "kind": kind.value,
        "reason": reason,
        "message": message,
        "statements": statements or [],
        "closest_sheets": closest_sheets or [],
        "source": {
            "credit": credit(snapshot_date, kind is not Kind.ERROR),
            "snapshot_date": snapshot_date,
        },
        "disclaimer": DISCLAIMER,
    }


def _sheet(passage: Passage) -> dict:
    return {
        "sheet_title": passage.sheet_title,
        "sheet_url": passage.url,
        "sheet_date": str(passage.updated),
    }


def _statement(statement: Statement, passage: Passage) -> dict:
    return {
        "text": statement.text,
        "quote": _source_words(statement.quote, passage),
        **_sheet(passage),
        "conditions": list(passage.conditions),
        "section_path": list(passage.path),
        "notice": passage.notice,
    }


def _source_words(quote: str, passage: Passage) -> str:
    """The quote as the sheet writes it: the model may have changed apostrophes or spaces."""
    for text in (passage.text, passage.notice or ""):
        found = find_quote(quote, text)
        if found:
            return text[found[0] : found[1]]
    return quote
