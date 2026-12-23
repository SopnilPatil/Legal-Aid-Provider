import os
import sys
import time
from collections import defaultdict, deque
from threading import Lock
from dotenv import load_dotenv

# Ensure backend directory is in sys.path regardless of where uvicorn is executed
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

load_dotenv(os.path.join(BACKEND_DIR, '.env'))
APP_HOST = os.getenv('APP_HOST', '127.0.0.1')
APP_PORT = int(os.getenv('APP_PORT', '8000'))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from starlette.requests import Request
from database import engine, Base
import models.user
import models.conversation
import models.dispute
import models.email_otp
from routes.chat    import router as chat_router
from routes.auth    import router as auth_router
from routes.history import router as history_router
from routes.disputes import router as disputes_router

Base.metadata.create_all(bind=engine)

app = FastAPI(title='Legal Aid Provider API')

# Process-local limits protect the local development service from accidental
# request loops and browser-origin abuse. For multi-worker/public deployments,
# replace this with a shared gateway or Redis-backed limiter.
_request_windows = defaultdict(deque)
_request_windows_lock = Lock()
_request_counter = 0


def _rate_limit_for_path(path: str):
    if path in ('/api/chat', '/api/chat/stream'):
        return 30, 60
    if path.startswith('/api/auth/'):
        return 10, 300
    if path.startswith('/api/'):
        return 90, 60
    return None


@app.middleware('http')
async def local_api_rate_limit(request: Request, call_next):
    global _request_counter
    rule = _rate_limit_for_path(request.url.path)
    if rule is not None:
        limit, window = rule
        client_host = request.client.host if request.client else 'unknown'
        key = (client_host, request.url.path if request.url.path.startswith('/api/auth/') else request.url.path.split('/')[2])
        now = time.monotonic()
        with _request_windows_lock:
            bucket = _request_windows[key]
            while bucket and now - bucket[0] >= window:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    content={'detail': 'Too many requests. Please wait and try again.'},
                    headers={'Retry-After': str(retry_after)},
                )
            bucket.append(now)
            _request_counter += 1
            if _request_counter % 1024 == 0:
                cutoff = now - max(window, 300)
                for stale_key in [k for k, values in _request_windows.items() if not values or values[-1] < cutoff]:
                    _request_windows.pop(stale_key, None)
    return await call_next(request)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        f'http://127.0.0.1:{APP_PORT}',
        f'http://localhost:{APP_PORT}',
        *[
            origin.strip()
            for origin in os.getenv(
                'FRONTEND_DEV_ORIGINS',
                'http://127.0.0.1:3000,http://localhost:3000,http://127.0.0.1:3002,http://localhost:3002',
            ).split(',')
            if origin.strip()
        ],
    ],
    allow_credentials=False,  # must be False when using allow_origins=["*"]
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def startup_warmup():
    """Preload embedding model and search index so first query has zero cold-start delay."""
    try:
        from rag.embedding_service import preload_embedding_model
        from rag.search import search_legal_provisions
        preload_embedding_model()
        search_legal_provisions("warmup", top_k=1)
        print("Legal RAG embedding model and FAISS index warmed up successfully.")
    except Exception as exc:
        print(f"Startup warmup notice: {exc}")

app.include_router(auth_router,    prefix='/api/auth')
app.include_router(chat_router,    prefix='/api')
app.include_router(history_router, prefix='/api/history')
app.include_router(disputes_router, prefix='/api/disputes', tags=['disputes'])
app.mount(
    '/site',
    StaticFiles(directory=os.path.join(BACKEND_DIR, '..', 'Frontend'), html=True),
    name='frontend',
)

@app.get('/')
def root():
    return {'status': 'Legal Aid Provider backend is running'}


if __name__ == '__main__':
    import uvicorn
    uvicorn.run("main:app", host=APP_HOST, port=APP_PORT, reload=True)
