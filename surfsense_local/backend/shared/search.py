import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from modules.embedding.active import ActiveIndex, require_active_index
from modules.embedding.vector_table import checked
from shared.tokenizer import terms

if TYPE_CHECKING:
    from modules.source_scope.resolve import ResolvedScope

# Each leg proposes this many for recall; the blend below orders the union.
CANDIDATES = 20

_COLUMNS = "c.id, c.document_id, d.title, c.content, c.start_line, c.end_line"


@dataclass(frozen=True)
class Hit:
    """A chunk a query reached, and where it sits."""

    chunk_id: int
    document_id: int
    content: str
    start_line: int | None
    end_line: int | None
    score: float
    title: str = ""


def retrieve(
    session: Session,
    workspace_id: int,
    query: str,
    top_k: int = 5,
    document_ids: Sequence[int] | None = None,
    scope: "ResolvedScope | None" = None,
) -> list[Hit]:
    """Rank a workspace's chunks against a query.

    A keyword leg (FTS5 BM25) and a semantic leg (sqlite-vec nearest neighbour)
    each propose candidates, and a weighted blend of both decides the order.
    Meaning alone used to decide it, which left an exact term findable only
    where the embedder happened to agree: a bare asset tag returned manuals in
    other languages while the document holding it ranked nowhere.

    `scope`, resolved on the server, wins over `document_ids`; both narrow the
    search inside each leg, so a small scope is never starved by the rest.
    """
    if scope is not None:
        document_ids = scope.ids
    if not query.strip() or (document_ids is not None and not document_ids):
        return []

    selected_document_ids = (
        json.dumps(list(dict.fromkeys(document_ids)))
        if document_ids is not None
        else None
    )

    # Lazy: pulls onnxruntime and the model, which only chat and ingest need.
    from sqlite_vec import serialize_float32

    from modules.embedding import encoder

    # The question is embedded by the index it is searched against, never by a
    # model configured on its own.
    index = require_active_index(session)
    vector = serialize_float32(
        encoder.embed(index.spec, [query], encoder.Purpose.QUERY)[0]
    )
    keyword = dict(_keyword_leg(session, workspace_id, query, selected_document_ids))
    candidates = keyword.keys() | set(
        _vector_leg(
            session, index.vector_table, workspace_id, vector, selected_document_ids
        )
    )
    if not candidates:
        return []

    return _best(session, index, keyword, candidates, vector, top_k)


def _keyword_leg(
    session: Session,
    workspace_id: int,
    query: str,
    document_ids: str | None,
) -> list[tuple[int, float]]:
    # Split by the index's own rule, or the question asks for terms it never
    # held: `स्कैनर` cut at its virama is `स` + `नर`, and this leg then abstains
    # on every Devanagari question.
    distinct = terms(query)
    if not distinct:
        return []

    # Quote each term against FTS5's grammar; OR keeps recall wide.
    candidates = _matching(
        session,
        workspace_id,
        " OR ".join(f'"{term}"' for term in distinct),
        document_ids,
    )
    if not candidates:
        return []

    # How much of the question a chunk answers lexically, which BM25 cannot say:
    # its scores only rank one query's candidates against each other, so its best
    # is 1.0 whether it matched every term or only "the". Coverage is comparable
    # across queries, which is what lets this leg abstain instead of guessing.
    # ponytail: one small indexed lookup per distinct term, so a long question
    # costs a few more. Move to an fts5vocab table if queries ever get long.
    covered = dict.fromkeys(candidates, 0)
    for term in distinct:
        for chunk_id in _matching(
            session, workspace_id, f'"{term}"', document_ids, within=candidates
        ):
            covered[chunk_id] += 1
    return [(chunk_id, count / len(distinct)) for chunk_id, count in covered.items()]


def _matching(
    session: Session,
    workspace_id: int,
    match: str,
    document_ids: str | None,
    within: Sequence[int] | None = None,
) -> list[int]:
    """The workspace's chunks matching an FTS5 expression, best BM25 first.

    `document_ids` is a JSON array, bound once whatever its length.
    """
    sql = (
        "SELECT c.id FROM chunks_fts "
        "JOIN chunks c ON c.id = chunks_fts.rowid "
        "JOIN documents d ON d.id = c.document_id "
        "WHERE chunks_fts MATCH :match AND d.workspace_id = :ws "
    )
    params: dict[str, object] = {"match": match, "ws": workspace_id, "k": CANDIDATES}
    expanding = []
    if document_ids is not None:
        sql += "AND c.document_id IN (SELECT value FROM json_each(:document_ids)) "
        params["document_ids"] = document_ids
    if within is not None:
        sql += "AND c.id IN :within "
        params["within"] = list(within)
        expanding.append(bindparam("within", expanding=True))
    sql += "ORDER BY bm25(chunks_fts) LIMIT :k"
    statement = text(sql).bindparams(*expanding) if expanding else text(sql)
    return [row[0] for row in session.execute(statement, params)]


def _vector_leg(
    session: Session,
    vector_table: str,
    workspace_id: int,
    vector: bytes,
    document_ids: str | None,
) -> list[int]:
    """The nearest chunks within the workspace or scope, proposed for ranking.

    `_best` measures every candidate's cosine, so a chunk this leg did not
    reach is unmeasured rather than unrelated.
    """
    # Filtered inside the KNN, in its own CTE as vec0 wants: sqlite-vec 0.1.9
    # applies `rowid IN (...)` before taking k, so another workspace's or an
    # unticked folder's chunks can never crowd these out.
    within = (
        "SELECT value FROM json_each(:document_ids)"
        if document_ids is not None
        else "SELECT id FROM documents WHERE workspace_id = :ws"
    )
    sql = (
        "WITH knn AS ("
        f"  SELECT rowid, distance FROM {checked(vector_table)} "
        "  WHERE embedding MATCH :vector AND k = :k "
        "  AND rowid IN (SELECT c.id FROM chunks c "
        f"                WHERE c.document_id IN ({within}))"
        ") "
        "SELECT c.id, knn.distance FROM knn "
        "JOIN chunks c ON c.id = knn.rowid "
        "JOIN documents d ON d.id = c.document_id "
        "WHERE d.workspace_id = :ws"
    )
    params: dict[str, object] = {
        "vector": vector,
        "k": CANDIDATES,
        "ws": workspace_id,
    }
    if document_ids is not None:
        params["document_ids"] = document_ids
    return [row.id for row in session.execute(text(sql), params)]


def _best(
    session: Session,
    index: ActiveIndex,
    keyword: dict[int, float],
    candidates: set[int],
    vector: bytes,
    top_k: int,
) -> list[Hit]:
    """The best `top_k` candidates blended, closest breaking any tie.

    Both legs are on absolute 0..1 scales, which matters more than the weight: a
    leg scaled against its own best candidate calls that candidate perfect
    however bad it is, so a query whose only keyword match is "a" would vote at
    full strength for nonsense.

    Every candidate is scored on its own cosine here rather than on the vector
    leg's, because that leg returns only the nearest `CANDIDATES` and a chunk
    outside them is unmeasured, not unrelated. Reading it as zero let a crowded
    workspace next door decide what this one ranked first.

    `score` stays the cosine similarity so a caller can still read how close a
    passage is, even though it no longer decides where the passage sits.
    """
    stmt = text(
        f"SELECT {_COLUMNS}, "
        "vec_distance_cosine(v.embedding, :vector) AS distance "
        f"FROM chunks c JOIN {checked(index.vector_table)} v ON v.rowid = c.id "
        "JOIN documents d ON d.id = c.document_id "
        "WHERE c.id IN :ids"
    ).bindparams(bindparam("ids", expanding=True))
    rows = session.execute(stmt, {"vector": vector, "ids": list(candidates)}).all()

    weight = index.spec.semantic_weight

    def blended(row) -> float:
        # A passage pointing the other way is no evidence rather than evidence
        # against, so cosine floors at nothing.
        return weight * max(0.0, 1.0 - row.distance) + (1.0 - weight) * keyword.get(
            row.id, 0.0
        )

    ordered = sorted(rows, key=lambda row: (-blended(row), row.distance))
    return [
        Hit(
            chunk_id=row.id,
            document_id=row.document_id,
            content=row.content,
            start_line=row.start_line,
            end_line=row.end_line,
            score=1.0 - row.distance,
            title=row.title,
        )
        for row in ordered[:top_k]
    ]


# A corpus-wide request ("summarise the sources") must be answered from every
# selected source. The five best-matching chunks clump in one or two documents
# and leave the rest unseen, which reads as a summary of the whole corpus.
COVERING_MAX = 28

# A request that asks about the selection as a whole ("summarise the sources")
# needs every selected source represented, not the five best-matching chunks.
_CORPUS_WIDE = re.compile(
    r"\b(summar(?:y|ies|ise|ize|ised|ized|ising|izing)|sum up|overview|"
    r"rundown|round[- ]up|wrap[- ]up)\b"
    r"|\b(?:all|every|each|the whole|the entire)\b[^.?!\n]{0,40}?"
    r"\b(?:sources?|documents?|docs?|files?|corpus|materials?)\b",
    re.IGNORECASE,
)


def is_corpus_wide(text: str) -> bool:
    """Whether a request asks about the whole selection rather than one fact."""
    return bool(_CORPUS_WIDE.search(text))


def openings(
    session: Session,
    workspace_id: int,
    document_ids: Sequence[int],
) -> list[Hit]:
    """The first chunk of each named document, in document id order.

    Chunks are inserted in reading order, so the lowest id is the opening:
    the passage that says what the source is. Score is 0 — these are here
    for coverage, not closeness.
    """
    ids = list(dict.fromkeys(document_ids))
    if not ids:
        return []
    sql = (
        "SELECT c.id, c.document_id, d.title, c.content, c.start_line, c.end_line "
        "FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.workspace_id = :ws "
        "AND c.document_id IN (SELECT value FROM json_each(:document_ids)) "
        "AND c.id IN (SELECT MIN(id) FROM chunks GROUP BY document_id) "
        "ORDER BY c.document_id"
    )
    rows = session.execute(
        text(sql), {"ws": workspace_id, "document_ids": json.dumps(ids)}
    ).all()
    return [
        Hit(
            chunk_id=row.id,
            document_id=row.document_id,
            content=row.content,
            start_line=row.start_line,
            end_line=row.end_line,
            score=0.0,
            title=row.title,
        )
        for row in rows
    ]


def retrieve_covering(
    session: Session,
    workspace_id: int,
    query: str,
    top_k: int = 5,
    document_ids: Sequence[int] | None = None,
    scope: "ResolvedScope | None" = None,
) -> list[Hit]:
    """Every selected source's opening, then the query's best passages.

    For corpus-wide requests: coverage first, so a summary can speak to all
    the sources, then the best-matching hits on top. Duplicates removed, and
    the whole capped so a large selection cannot overflow the answer window.
    """
    if scope is not None:
        document_ids = scope.ids
    if not document_ids:
        return retrieve(session, workspace_id, query, top_k=top_k, scope=scope)
    lead = openings(session, workspace_id, document_ids)
    best = retrieve(
        session, workspace_id, query, top_k=top_k, document_ids=document_ids
    )
    seen = {hit.chunk_id for hit in lead}
    hits = lead + [hit for hit in best if hit.chunk_id not in seen]
    return hits[:COVERING_MAX]
