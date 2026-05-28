from __future__ import annotations

import uuid

from starlette.middleware.base import BaseHTTPMiddleware


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request.state.request_id = request.headers.get("x-request-id", f"req_{uuid.uuid4().hex}")
        response = await call_next(request)
        response.headers["x-request-id"] = request.state.request_id
        return response
