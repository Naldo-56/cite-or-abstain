"""Passages and their vectors in PostgreSQL with pgvector.

Each function runs in its own transaction, or joins the one the caller has open.
"""

from dataclasses import dataclass, fields

import psycopg
from psycopg import sql

from pipeline.passages import Passage

# The text search configuration built by create_schema
_SEARCH_CONFIG = "cite_french"

# PostgreSQL's French stop list lacks "les", and keeps the words that only make a
# question. Stop words can only be listed in a file on the server, so these are
# removed after stemming instead, from passages and queries alike.
_EXTRA_STOP_WORDS = "les quel comment"


def _lexemes(text: sql.Composable) -> sql.Composed:
    """The SQL that reduces `text` to the words worth searching."""
    return sql.SQL(
        "ts_delete(to_tsvector({config}, {text}), "
        "tsvector_to_array(to_tsvector({config}, {extra})))"
    ).format(
        config=sql.Literal(_SEARCH_CONFIG),
        text=text,
        extra=sql.Literal(_EXTRA_STOP_WORDS),
    )


_COLUMNS = (
    "id",
    "sheet_id",
    "sheet_title",
    "theme",
    "updated",
    "url",
    "path",
    "conditions",
    "text",
    "notice",
)


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float  # higher is better; only comparable within one search


@dataclass(frozen=True)
class IndexInfo:
    """What the index was built from, to detect a stale or mismatched one."""

    snapshot_sha256: str
    model_name: str
    model_revision: str | None
    dimension: int


def create_schema(conn: psycopg.Connection, dimension: int) -> None:
    """Create what is missing. Running it again changes nothing."""
    with conn.transaction():
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
        _create_search_config(conn)
        conn.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS passages (
                    -- The C collation gives the same tie-break order on every server
                    id text COLLATE "C" PRIMARY KEY,
                    sheet_id text NOT NULL,
                    sheet_title text NOT NULL,
                    theme text,
                    updated date NOT NULL,
                    url text NOT NULL,
                    path text[] NOT NULL,
                    conditions text[] NOT NULL,
                    text text NOT NULL,
                    context text NOT NULL,
                    notice text,
                    embedding vector({dimension}) NOT NULL,
                    search tsvector GENERATED ALWAYS AS ({lexemes}) STORED
                )
                """
            ).format(
                dimension=sql.SQL(str(int(dimension))),
                lexemes=_lexemes(sql.Identifier("context")),
            )
        )
        conn.execute("CREATE INDEX IF NOT EXISTS passages_search ON passages USING gin (search)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS index_info (
                single_row boolean PRIMARY KEY DEFAULT true CHECK (single_row),
                snapshot_sha256 text NOT NULL,
                model_name text NOT NULL,
                model_revision text,
                dimension integer NOT NULL
            )
            """
        )


def replace_all(
    conn: psycopg.Connection,
    passages: list[Passage],
    vectors: list[list[float]],
    info: IndexInfo,
) -> None:
    """Swap the whole index in one transaction: a failure keeps the old one."""
    if len(passages) != len(vectors):
        raise ValueError(f"{len(passages)} passages but {len(vectors)} vectors")
    if any(len(vector) != info.dimension for vector in vectors):
        raise ValueError(f"Every vector must have {info.dimension} values")

    rows = [
        (
            passage.id,
            passage.sheet_id,
            passage.sheet_title,
            passage.theme,
            passage.updated,
            passage.url,
            list(passage.path),
            list(passage.conditions),
            passage.text,
            passage.context,
            # Not every version of Passage has a notice
            getattr(passage, "notice", None),
            _vector(vector),
        )
        for passage, vector in zip(passages, vectors)
    ]
    with conn.transaction():
        # Not TRUNCATE: other sessions keep reading the old rows until the commit
        conn.execute("DELETE FROM passages")
        _set_dimension(conn, info.dimension)
        with conn.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO passages (id, sheet_id, sheet_title, theme, updated, url,
                                      path, conditions, text, context, notice, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                """,
                rows,
            )
        conn.execute("DELETE FROM index_info")
        conn.execute(
            """
            INSERT INTO index_info (snapshot_sha256, model_name, model_revision, dimension)
            VALUES (%s, %s, %s, %s)
            """,
            (info.snapshot_sha256, info.model_name, info.model_revision, info.dimension),
        )


def read_info(conn: psycopg.Connection) -> IndexInfo | None:
    """What the current index was built from, or None before the first build."""
    with conn.transaction():
        row = conn.execute(
            "SELECT snapshot_sha256, model_name, model_revision, dimension FROM index_info"
        ).fetchone()
    return IndexInfo(*row) if row else None


def search_by_meaning(conn: psycopg.Connection, vector: list[float], limit: int) -> list[Hit]:
    """The passages with the highest cosine similarity to `vector`.

    Every row is compared: an approximate index would not give reproducible results.
    """
    query = sql.SQL(
        """
        SELECT {columns}, 1 - (embedding <=> %(vector)s::vector) AS score
        FROM passages
        ORDER BY embedding <=> %(vector)s::vector, id
        LIMIT %(limit)s
        """
    ).format(columns=sql.SQL(", ").join(map(sql.Identifier, _COLUMNS)))
    return _hits(conn, query, {"vector": _vector(vector), "limit": limit})


def search_by_keywords(conn: psycopg.Connection, query: str, limit: int) -> list[Hit]:
    """The passages sharing words with `query`: most distinct words first, then ts_rank.

    A natural question is rarely matched in full, so any of its words is enough.
    The words are the lexemes PostgreSQL extracts, each quoted before it is put
    in a tsquery: nothing the user types is read as query syntax.
    """
    statement = sql.SQL(
        r"""
        WITH words AS (
            SELECT '''' || replace(replace(word, '\', '\\'), '''', '''''') || '''' AS word
            FROM unnest(tsvector_to_array({lexemes})) AS word
        ),
        wanted AS (
            SELECT string_agg(word, ' | ')::tsquery AS any_word,
                   array_agg(word::tsquery) AS each_word
            FROM words
        )
        SELECT {columns},
               -- The count of words found, then ts_rank scaled below 1 (32) and
               -- lowered for long passages (1)
               (SELECT count(*) FROM unnest(each_word) AS one WHERE search @@ one)
                   + ts_rank(search, any_word, 1 | 32) AS score
        FROM passages, wanted
        WHERE search @@ any_word
        ORDER BY score DESC, id
        LIMIT %(limit)s
        """
    ).format(
        lexemes=_lexemes(sql.SQL("%(query)s")),
        columns=sql.SQL(", ").join(map(sql.Identifier, _COLUMNS)),
    )
    # PostgreSQL text cannot hold the NUL character
    return _hits(conn, statement, {"query": query.replace("\0", " "), "limit": limit})


def _create_search_config(conn: psycopg.Connection) -> None:
    """French search that ignores accents: stop words, then unaccent, then stemming."""
    exists = conn.execute(
        "SELECT 1 FROM pg_ts_config WHERE cfgname = %s "
        "AND cfgnamespace = current_schema()::regnamespace",
        (_SEARCH_CONFIG,),
    ).fetchone()
    if exists:
        return
    # Stop words are dropped first, while they still have their accents
    conn.execute(
        "CREATE TEXT SEARCH DICTIONARY cite_french_stop "
        "(TEMPLATE = pg_catalog.simple, STOPWORDS = french, ACCEPT = false)"
    )
    conn.execute("CREATE TEXT SEARCH CONFIGURATION cite_french (COPY = pg_catalog.french)")
    conn.execute(
        "ALTER TEXT SEARCH CONFIGURATION cite_french ALTER MAPPING "
        "FOR asciiword, asciihword, hword_asciipart, word, hword, hword_part "
        "WITH cite_french_stop, unaccent, french_stem"
    )


def _hits(conn: psycopg.Connection, query: sql.Composed, parameters: dict) -> list[Hit]:
    with conn.transaction():
        rows = conn.execute(query, parameters).fetchall()
    known = {field.name for field in fields(Passage)}
    hits = []
    for *values, score in rows:
        record = dict(zip(_COLUMNS, values))
        record["path"] = tuple(record["path"])
        record["conditions"] = tuple(record["conditions"])
        hits.append(Hit(Passage(**{k: v for k, v in record.items() if k in known}), float(score)))
    return hits


def _set_dimension(conn: psycopg.Connection, dimension: int) -> None:
    """Resize the emptied vector column when the new model has another dimension."""
    (current,) = conn.execute(
        "SELECT atttypmod FROM pg_attribute "
        "WHERE attrelid = 'passages'::regclass AND attname = 'embedding'"
    ).fetchone()
    if current != dimension:
        conn.execute(
            sql.SQL("ALTER TABLE passages ALTER COLUMN embedding TYPE vector({})").format(
                sql.SQL(str(int(dimension)))
            )
        )


def _vector(values: list[float]) -> str:
    return "[" + ",".join(repr(float(value)) for value in values) + "]"
