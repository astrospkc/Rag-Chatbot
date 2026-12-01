from sentence_transformers import CrossEncoder

# Global singleton – lazy loaded on first use
_reranker: CrossEncoder | None = None

def get_reranker() -> CrossEncoder:
    """Return a CrossEncoder instance for reranking.
    The model is loaded once per process. Adjust `device` to "cuda" if a GPU is available.
    """
    global _reranker
    if _reranker is None:
        # Lightweight cross‑encoder for MS MARCO reranking
        _reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-12-v2", device="cpu")
    return _reranker
