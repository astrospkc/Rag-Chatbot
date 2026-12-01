from typing import List, Optional

from sentence_transformers import CrossEncoder
from sqlalchemy.orm import Session
from internal.models import DocumentVector

# Reuse singleton reranker
_reranker: CrossEncoder | None = None

def get_reranker() -> CrossEncoder:
    """Load (once) the cross‑encoder used for reranking.
    Adjust ``device="cuda"`` if a GPU is available in the container.
    """
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-12-v2", device="cpu")
    return _reranker

def retrieve_and_rerank(
    query_vector: List[float],
    query_text: str,
    db: Session,
    top_k: int = 5,
    pool_size: int = 50,
    doc_id: Optional[int] = None,
) -> List[DocumentVector]:
    """Fetch a larger candidate pool, score with a cross‑encoder, and return the top_k.
    * ``pool_size`` – number of initial candidates from the vector store (default 50).
    * ``doc_id`` – optional filter to restrict the search to a specific document.
    """
    # 1️⃣ Base vector query
    base_q = db.query(DocumentVector)
    if doc_id is not None:
        base_q = base_q.filter(DocumentVector.doc_metadata["document_id"].as_integer() == doc_id)

    base_q = (
        base_q.order_by(DocumentVector.embedding.cosine_distance(query_vector))
        .limit(pool_size)
        .all()
    )

    if not base_q:
        return []

    # 2️⃣ Build (query, passage) pairs for the cross‑encoder
    pairs = [(query_text, chunk.page_content) for chunk in base_q]

    # 3️⃣ Score in a batch
    scores = get_reranker().predict(pairs)

    # 4️⃣ Sort by descending relevance and slice
    ranked = sorted(zip(scores, base_q), key=lambda x: x[0], reverse=True)
    return [chunk for _, chunk in ranked[:top_k]]
