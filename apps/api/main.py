from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
import time
import uvicorn
from internal.handlers import docs_handler
from internal.core import db
from internal.core.metrics import (
    REQUEST_COUNT,
    CACHE_HITS,
    CACHE_MISSES,
    CACHE_LATENCY,
    VECTOR_SEARCH_LATENCY,
    LLM_LATENCY,
    HTTP_REQUEST_LATENCY,
    HTTP_REQUEST_ERRORS,
)
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
from internal.middleware.ratelimit import token_bucket_check

from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Connect to DB
    print("Connecting to database...")
    try:
        app.state.db = db.get_db_connection()
        print("Database connection established.")
    except Exception as e:
        print(f"Error establishing database connection: {e}")
    
    yield
    
    # Shutdown: Close database connection
    if hasattr(app.state, "db") and app.state.db:
        app.state.db.close()
        print("Database connection closed.")


app = FastAPI(title="RAG Chatbot API", lifespan=lifespan)
# app.middleware("http")(token_bucket_check)


@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    path = request.url.path
    if path == "/metrics":
        return await call_next(request)

    start = time.perf_counter()
    status_code = "500"
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        if response.status_code >= 400:
            HTTP_REQUEST_ERRORS.labels(
                method=request.method,
                path=path,
                status_code=status_code,
            ).inc()
        return response
    except Exception as exc:
        HTTP_REQUEST_ERRORS.labels(
            method=request.method,
            path=path,
            status_code="500",
        ).inc()
        print(f"[HTTP ERROR] {request.method} {path} failed: {type(exc).__name__}: {exc}")
        raise
    finally:
        duration = time.perf_counter() - start
        HTTP_REQUEST_LATENCY.labels(
            method=request.method,
            path=path,
            status_code=status_code,
        ).observe(duration)
        print(f"[HTTP] {request.method} {path} status={status_code} duration_ms={duration * 1000:.1f}")

# CORS middleware configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust origins as needed for security in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register handler routers
app.include_router(docs_handler.router)
@app.get("/metrics")
async def metrics():
    REQUEST_COUNT.labels(user_type="system").inc()
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.get("/")
async def root():
    return {"message": "API service is running"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
