"""Cut the sections of a sheet into passages that never lose their condition."""

import re

from llama_index.core.node_parser import SentenceSplitter

# The end of a sentence: punctuation, maybe a closing mark (French puts a space before "»"),
# then white space and a capital. A number or a lower-case word never starts a sentence here.
SENTENCE_END = re.compile(r'[.!?…](?:\s?[»")\]])*\s+(?=[A-ZÀ-ÖØ-Þ«"])')
# A dot that does not end a sentence: an initial or a usual French abbreviation.
ABBREVIATION = re.compile(r"(?:\b[A-Z]|\b(?:MM|Mme|Mmes|art|cf|ex|ch|St|Ste))\.$")


def split_sentences(text: str) -> list[str]:
    """The sentences of a line, each with its trailing space, so that they add up to the line."""
    sentences: list[str] = []
    start = 0
    for match in SENTENCE_END.finditer(text):
        before = text[: match.start() + 1]
        inside_brackets = before.count("(") > before.count(")")
        if inside_brackets or ABBREVIATION.search(before):
            continue
        sentences.append(text[start : match.end()])
        start = match.end()
    return [*sentences, text[start:]]


def split_line(line: str, budget: int) -> list[str]:
    """Cut a long line into runs of whole sentences of at most `budget` characters.

    A table row is never cut: its first columns say when the others apply. A sentence longer
    than the budget stays whole.
    """
    if len(line) <= budget or " | " in line:
        return [line]
    # Length in characters, and our own sentences: nothing has to be downloaded.
    splitter = SentenceSplitter(
        chunk_size=max(budget, 1),
        chunk_overlap=0,
        tokenizer=list,
        chunking_tokenizer_fn=split_sentences,
    )
    pieces: list[str] = []
    run = ""
    for sentence in split_sentences(line):
        # The splitter would cut inside a sentence that is too long, so it never sees one.
        if len(sentence.strip()) <= budget and len(sentence) <= budget:
            run += sentence
            continue
        if run:
            pieces.extend(splitter.split_text(run))
        pieces.append(sentence.strip())
        run = ""
    if run:
        pieces.extend(splitter.split_text(run))
    return pieces
