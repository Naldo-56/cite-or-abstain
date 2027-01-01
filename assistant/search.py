"""Search the index by meaning and by keywords, and merge the two rankings."""

import argparse
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction

import psycopg

from assistant.retrieval import SearchResult, SearchUnavailable
from assistant.settings import SettingsError, load_database_url
from pipeline.embed import Embedder, LocalEmbedder
from pipeline.passages import Passage
from pipeline.store import Hit, IndexInfo, read_info, search_by_keywords, search_by_meaning

CONNECT_TIMEOUT_SECONDS = 5


@dataclass(frozen=True)
class SearchParameters:
    """All that shapes the ranking, so that a saved run can record it.

    The defaults were chosen on the development questions.
    """

    candidates: int = 20  # taken from each of the two lists
    rrf_constant: int = 0  # the first places of either list weigh the most
    limit: int = 5  # passages returned

    def __post_init__(self) -> None:
        if self.candidates < 1 or self.limit < 1 or self.rrf_constant < 0:
            raise ValueError(f"Invalid search parameters: {self}")


@dataclass(frozen=True)
class Ranked:
    passage: Passage
    meaning_rank: int | None  # from 1, None when not in that list
    keyword_rank: int | None


@dataclass(frozen=True)
class Ranking:
    passages: tuple[Ranked, ...]
    similarity: float | None  # best cosine similarity, not the fusion score


def fuse(meaning: list[Hit], keywords: list[Hit], constant: int) -> list[Ranked]:
    """Reciprocal rank fusion: each list gives a passage 1 / (constant + its rank)."""
    passages: dict[str, Passage] = {}
    ranks: list[dict[str, int]] = []
    for hits in (meaning, keywords):
        passages.update((hit.passage.id, hit.passage) for hit in hits)
        ranks.append({hit.passage.id: rank for rank, hit in enumerate(hits, 1)})

    def score(id: str) -> Fraction:
        # Exact, so that equal scores are really equal and the id decides
        return sum(Fraction(1, constant + found[id]) for found in ranks if id in found)

    order = sorted(passages, key=lambda id: (-score(id), id))
    return [Ranked(passages[id], ranks[0].get(id), ranks[1].get(id)) for id in order]


class HybridSearcher:
    """The Searcher of the assistant, over the PostgreSQL index."""

    def __init__(
        self,
        database_url: str,
        embedder: Embedder,
        parameters: SearchParameters = SearchParameters(),
    ):
        self._database_url = database_url
        self.embedder = embedder
        self.parameters = parameters

    def search(self, question: str) -> SearchResult:
        ranking = self.rank(question)
        return SearchResult(
            tuple(ranked.passage for ranked in ranking.passages), ranking.similarity
        )

    def rank(self, question: str) -> Ranking:
        """Like `search`, with the place each passage had in the two lists."""
        vector = self.embedder.embed_query(question)
        candidates = self.parameters.candidates
        with _database(self._database_url) as conn:
            self._check(_info(conn))
            meaning = search_by_meaning(conn, vector, candidates)
            keywords = search_by_keywords(conn, question, candidates)
        merged = fuse(meaning, keywords, self.parameters.rrf_constant)
        return Ranking(
            tuple(merged[: self.parameters.limit]),
            meaning[0].score if meaning else None,
        )

    def _check(self, info: IndexInfo) -> None:
        """Vectors of another model cannot be compared with those of the question."""
        built = (info.model_name, info.model_revision, info.dimension)
        used = (
            self.embedder.name,
            getattr(self.embedder, "revision", None),
            self.embedder.dimension,
        )
        if built != used:
            raise SearchUnavailable(
                "the index was built with another embedding model: "
                f"{_describe(*built)}, not {_describe(*used)}"
            )


def read_index_info(database_url: str) -> IndexInfo:
    """What the index was built from. Raise SearchUnavailable when there is none."""
    with _database(database_url) as conn:
        return _info(conn)


def _describe(name: str, revision: str | None, dimension: int) -> str:
    return f"{name} (revision {revision}, dimension {dimension})"


def _info(conn: psycopg.Connection) -> IndexInfo:
    info = read_info(conn)
    if info is None:
        raise SearchUnavailable("the search index has not been built")
    return info


@contextmanager
def _database(url: str) -> Iterator[psycopg.Connection]:
    """One transaction seeing one state of the index, even during a rebuild.

    Database failures become SearchUnavailable. Their messages are dropped, cause included:
    they can quote the connection string or name the server.
    """
    try:
        conn = psycopg.connect(url, connect_timeout=CONNECT_TIMEOUT_SECONDS)
    except psycopg.Error:
        raise SearchUnavailable("cannot connect to the search database") from None
    try:
        with conn:
            conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            with conn.transaction():
                yield conn
    except psycopg.errors.UndefinedTable:
        raise SearchUnavailable("the search index has not been built") from None
    except psycopg.errors.UndefinedColumn:
        raise SearchUnavailable("the search index comes from an older version") from None
    # Other programming errors are bugs and propagate
    except (
        psycopg.OperationalError,
        psycopg.InternalError,
        psycopg.errors.InsufficientPrivilege,
    ) as error:
        raise SearchUnavailable(f"the search database failed ({type(error).__name__})") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show the passages found for a question.")
    parser.add_argument("question")
    parser.add_argument("--limit", type=_positive, default=SearchParameters.limit)
    # The answering model occupies the graphics card
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = parser.parse_args(argv)
    try:
        database_url = load_database_url(env_file=".env")
        # The question has to be embedded by the model that built the index
        info = read_index_info(database_url)
        try:
            embedder = LocalEmbedder(info.model_name, info.model_revision, args.device)
        except (ImportError, OSError, RuntimeError, ValueError) as error:
            print(f"error: cannot load the model: {error}", file=sys.stderr)
            return 1
        parameters = SearchParameters(limit=args.limit)
        ranking = HybridSearcher(database_url, embedder, parameters).rank(args.question)
    except (SearchUnavailable, SettingsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(_report(ranking))
    return 0


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def _report(ranking: Ranking) -> str:
    if not ranking.passages:
        return "Nothing found."
    lines = []
    for rank, ranked in enumerate(ranking.passages, 1):
        passage = ranked.passage
        meaning, keyword = ranked.meaning_rank or "-", ranked.keyword_rank or "-"
        lines += [
            f"{rank}. {passage.id}  {passage.sheet_title}",
            f"   Headings: {' > '.join(passage.path) or '-'}",
            f"   Conditions: {' > '.join(passage.conditions) or '-'}",
            f"   Rank by meaning: {meaning}, by keywords: {keyword}",
        ]
    similarity = "-" if ranking.similarity is None else f"{ranking.similarity:.4f}"
    lines.append(f"Best similarity: {similarity}")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
