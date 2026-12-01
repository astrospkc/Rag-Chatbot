# apps/api/internal/middleware/ratelimit.py
import time
from fastapi import Request, HTTPException, Depends
from redis import Redis
from prometheus_client import Counter

# Prometheus counter for blocked calls
LLM_RATE_LIMIT_EXCEEDED = Counter(
    "llm_rate_limit_exceeded_total",
    "Number of LLM requests rejected by rate‑limit",
    ["limit_type", "user_id", "ip"]
)

# Settings (could be moved to config)
USER_LIMIT = 30          # tokens per minute per user
IP_LIMIT   = 60          # tokens per minute per IP
GLOBAL_LIMIT = 200       # tokens per minute globally (optional)
REFILL_SECONDS = 60

# Get a Redis client (singleton)
def get_redis() -> Redis:
    from internal.core.db import get_redis_connection   # implement a simple wrapper
    return get_redis_connection()

def token_bucket_check(
    request: Request,
    redis: Redis = Depends(get_redis),
) -> None:
    # ------------------------------------------------------------------
    # 1️⃣ Identify the principals
    # ------------------------------------------------------------------
    # – user_id (from auth middleware / JWT). Fallback to "anonymous"
    user_id = getattr(request.state, "user_id", "anonymous")
    # – client IP (respect X‑Forwarded‑For if behind a proxy)
    ip = request.client.host

    # ------------------------------------------------------------------
    # 2️⃣ Helper to atomically pop a token
    # ------------------------------------------------------------------
    def consume(key: str, limit: int) -> bool:
        """Return True if a token was successfully consumed."""
        pipe = redis.pipeline()
        pipe.get(key)
        pipe.ttl(key)
        current, ttl = pipe.execute()

        if current is None:            # first hit → create bucket full
            pipe.set(key, limit - 1, ex=REFILL_SECONDS)
            pipe.execute()
            return True

        # bucket exists
        remaining = int(current)
        if remaining <= 0:
            return False

        pipe.decr(key)
        pipe.execute()
        return True

    # ------------------------------------------------------------------
    # 3️⃣ Enforce limits (order matters – global first gives a quick reject)
    # ------------------------------------------------------------------
    # optional global limit
    if GLOBAL_LIMIT:
        ok = consume("rate_limit:global", GLOBAL_LIMIT)
        if not ok:
            LLM_RATE_LIMIT_EXCEEDED.labels("global", user_id, ip).inc()
            raise HTTPException(status_code=429, detail="Global LLM rate limit exceeded")

    # per‑IP limit
    if not consume(f"rate_limit:ip:{ip}", IP_LIMIT):
        LLM_RATE_LIMIT_EXCEEDED.labels("ip", user_id, ip).inc()
        raise HTTPException(status_code=429, detail="Too many requests from this IP")

    # per‑user limit
    if not consume(f"rate_limit:user:{user_id}", USER_LIMIT):
        LLM_RATE_LIMIT_EXCEEDED.labels("user", user_id, ip).inc()
        raise HTTPException(status_code=429, detail="User rate limit exceeded")