from __future__ import annotations

from contextlib import nullcontext

from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import Settings


def configure_tracing(app, settings: Settings) -> None:
    provider = TracerProvider(resource=Resource.create({"service.name": "agent-replay-lab"}))
    if settings.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
        )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)


def span(name: str):
    tracer = trace.get_tracer("agent-replay-lab")
    try:
        return tracer.start_as_current_span(name)
    except Exception:
        return nullcontext()


class LangfuseClient:
    def __init__(self, settings: Settings):
        self.enabled = bool(settings.langfuse_public_key and settings.langfuse_secret_key)

    async def trace_event(self, *_args, **_kwargs) -> None:
        return None
