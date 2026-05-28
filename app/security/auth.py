from __future__ import annotations

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import Settings


class APIKeyMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: Settings):
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next):
        public_paths = {"/health", "/ready", "/metrics", "/docs", "/openapi.json", "/ui"}
        if (
            request.url.path in public_paths
            or request.url.path.startswith("/ui/")
            or request.url.path.startswith("/react")
        ):
            return await call_next(request)
        supplied = request.headers.get("x-api-key") or request.query_params.get("api_key")
        if supplied != self.settings.api_key:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
        return await call_next(request)
