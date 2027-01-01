"""Passages and their vectors in PostgreSQL with pgvector.

Each function runs in its own transaction, or joins the one the caller has open.
"""

from dataclasses import dataclass, fields

import psycopg
from psycopg import sql

from pipeline.passages import Passage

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
                    embedding vector({dimension}) NOT NULL
                )
                """
            ).format(dimension=sql.SQL(str(int(dimension))))
        )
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
