import logging

import azure.monitor.opentelemetry
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from api import telemetry
from api.extraction_service import extract
from conftest import SAMPLES


def test_every_request_is_logged_with_latency(client, caplog):
    caplog.set_level(logging.INFO, logger="fitout")
    client.get("/health")
    (line,) = [r.getMessage() for r in caplog.records if r.name == "fitout.requests"]
    assert line.startswith("GET /health 200 duration_ms=")


def test_every_extraction_is_logged_with_its_duration(client, caplog):
    caplog.set_level(logging.INFO, logger="fitout")
    client.post("/demo/load/pack_03_missing_noc")
    lines = [r.getMessage() for r in caplog.records if r.name == "fitout.extraction"]
    assert len(lines) == 3
    assert all(line.startswith("extraction mode=saved file=") and "duration_ms=" in line for line in lines)


def test_health_reports_local_monitoring_without_a_connection_string(client):
    assert client.get("/health").json()["monitoring"] == "local"


def test_app_insights_is_configured_only_when_a_connection_string_is_set(monkeypatch):
    calls = []
    monkeypatch.setattr(azure.monitor.opentelemetry, "configure_azure_monitor", lambda **kw: calls.append(kw))
    monkeypatch.setattr(telemetry, "mode", telemetry.mode)  # restored after the test
    assert telemetry.setup_telemetry("") == "local"
    assert calls == []
    assert telemetry.setup_telemetry("InstrumentationKey=00000000-0000-0000-0000-000000000000") == "appinsights"
    assert calls == [{"connection_string": "InstrumentationKey=00000000-0000-0000-0000-000000000000", "logger_name": "fitout"}]


def test_extraction_creates_a_trace_span_with_its_duration():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)  # what configure_azure_monitor does, with an in-memory exporter
    pdf = SAMPLES / "packs/pack_01_clean/noc.pdf"
    extract(pdf.read_bytes(), pdf.name)
    (span,) = [s for s in exporter.get_finished_spans() if s.name == "extraction"]
    assert span.attributes["mode"] == "saved" and span.attributes["file_name"] == "noc.pdf"
    assert span.attributes["duration_ms"] >= 0
