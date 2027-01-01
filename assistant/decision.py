"""Decide which statements of a model reply can be shown, from checks made in code."""

from collections.abc import Sequence
from dataclasses import dataclass

from assistant.answer import Statement
from assistant.figure_check import check_figures
from assistant.quote_check import QuoteReason, check_quote
from pipeline.passages import Passage


@dataclass(frozen=True)
class Rejected:
    statement: Statement
    quote: QuoteReason  # OK when only the figures failed
    missing_figures: tuple[str, ...]  # figures of the statement that its quote does not contain


@dataclass(frozen=True)
class Decision:
    kept: tuple[Statement, ...]  # empty means abstain
    rejected: tuple[Rejected, ...]


def decide(statements: Sequence[Statement], passages: Sequence[Passage]) -> Decision:
    """Keep the proven statements, or none when a needed one is not proven."""
    kept: list[Statement] = []
    rejected: list[Rejected] = []
    for statement in statements:
        quote = _check_quote(statement, passages)
        figures = check_figures(statement.text, statement.quote)
        if quote is QuoteReason.OK and figures.ok:
            kept.append(statement)
        else:
            rejected.append(Rejected(statement, quote, tuple(figures.missing)))

    # A reply that marks nothing as needed cannot be trusted on what may be dropped.
    none_marked = not any(statement.needed for statement in statements)
    if any(none_marked or failure.statement.needed for failure in rejected):
        kept = []
    return Decision(tuple(kept), tuple(rejected))


def _check_quote(statement: Statement, passages: Sequence[Passage]) -> QuoteReason:
    """Look for the quote in the passage's text, then in its notice."""
    texts = [passage.text for passage in passages]
    reason = check_quote(statement.quote, statement.passage, texts).reason
    if reason is QuoteReason.NOT_FOUND:
        # Never glued to the text: a quote must not span both.
        notices = [passage.notice or "" for passage in passages]
        reason = check_quote(statement.quote, statement.passage, notices).reason
    return reason
