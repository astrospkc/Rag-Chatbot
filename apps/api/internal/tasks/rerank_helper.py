from typing import List, Optional
import time

from sqlalchemy.orm import Session
from internal.models import DocumentVector
from internal.core.metrics import VECTOR_SEARCH_LATENCY, observe_stage
from .reranker import get_reranker

def retrieve_and_rerank(
    query_vector: List[float],
    query_text: str,
    db: Session,
    top_k: int = 5,
    pool_size: int = 50,
    doc_id: Optional[int] = None,
    timings: Optional[dict] = None,
) -> List[DocumentVector]:
    """Fetch a larger candidate pool, score with a cross‑encoder, and return the top_k.
    * ``pool_size`` – number of initial candidates from the vector store (default 50).
    * ``doc_id`` – optional filter to restrict the search to a specific document.
    """
    # 1️⃣ Base vector query
    with observe_stage("query", "vector_db", timings):
        t0 = time.perf_counter()
        base_q = db.query(DocumentVector)
        if doc_id is not None:
            base_q = base_q.filter(DocumentVector.doc_metadata["document_id"].as_integer() == doc_id)

        base_q = (
            base_q.order_by(DocumentVector.embedding.cosine_distance(query_vector))
            .limit(pool_size)
            .all()
        )
        VECTOR_SEARCH_LATENCY.observe(time.perf_counter() - t0)

    if not base_q:
        return []

    # 2️⃣ Build (query, passage) pairs for the cross‑encoder
    pairs = [(query_text, chunk.content) for chunk in base_q]

    # 3️⃣ Score in a batch & sort
    with observe_stage("query", "rerank", timings):
        scores = get_reranker().predict(pairs)
        ranked = sorted(zip(scores, base_q), key=lambda x: x[0], reverse=True)
        return [chunk for _, chunk in ranked[:top_k]]
