"""Tests for P5.7 OllamaProvider and RecordedProvider (§F.12, §F.13).

All tests run against local in-process HTTP servers bound to port 0 (loopback) —
NEVER contacting a real external model server or non-loopback address.
"""
from __future__ import annotations

import gzip
import http.server
import json
import threading
from typing import Any, Generator

import pytest

from cortex_v1.core.clock import SystemClock
from cortex_v1.core.configuration import ModelConfig, ReasoningConfig
from cortex_v1.reasoning.contracts import ModelStatus, ProviderRawResult
from cortex_v1.reasoning.prompt import RenderedPrompt, SanitizeStats
from cortex_v1.reasoning.providers.ollama import OllamaProvider
from cortex_v1.reasoning.providers.recorded import RecordedProvider

# ---------------------------------------------------------------------------
# Test HTTP Server Fixtures
# ---------------------------------------------------------------------------


class _CustomHttpHandler(http.server.BaseHTTPRequestHandler):
    """Configurable loopback HTTP handler for testing."""

    response_status: int = 200
    response_headers: dict[str, str] = {"Content-Type": "application/json"}
    response_body: bytes = b'{"response": "{\\"evidenceState\\": \\"sufficient\\"}", "done": true}'
    delay_seconds: float = 0.0

    def do_GET(self) -> None:
        self._handle()

    def do_POST(self) -> None:
        self._handle()

    def _handle(self) -> None:
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length > 0:
            self.rfile.read(content_length)
        if self.delay_seconds > 0:
            import time
            time.sleep(self.delay_seconds)
        self.send_response(self.response_status)
        self.send_header("Content-Length", str(len(self.response_body)))
        for k, v in self.response_headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(self.response_body)


    def log_message(self, format: str, *args: Any) -> None:
        # Suppress standard HTTP server console logging during tests
        pass


@pytest.fixture
def mock_server() -> Generator[tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]], None, None]:
    class Handler(_CustomHttpHandler):
        pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = f"http://127.0.0.1:{port}"
    try:
        yield server, endpoint, Handler
    finally:
        server.shutdown()
        server.server_close()


def _dummy_prompt(text: str = "test prompt", fingerprint: str = "abc123456789") -> RenderedPrompt:
    return RenderedPrompt(
        prompt_version="1.0.0",
        package_fingerprint=fingerprint,
        delimiter=fingerprint[:12],
        text=text,
        serialized_chars=len(text),
        sanitize_stats_total=SanitizeStats(),
    )


# ---------------------------------------------------------------------------
# Non-Loopback Rejection Tests
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_ollama_provider_rejects_non_loopback_endpoint_at_construction() -> None:
    """Catches provider configured with external IP or non-loopback hostname (§F.13.5)."""
    r_cfg = ReasoningConfig()
    clock = SystemClock()

    with pytest.raises(ValueError, match="loopback"):
        OllamaProvider(ModelConfig(endpoint="http://192.168.1.50:11434"), r_cfg, clock)

    with pytest.raises(ValueError, match="loopback"):
        OllamaProvider(ModelConfig(endpoint="http://api.openai.com:11434"), r_cfg, clock)


@pytest.mark.reasoning
def test_ollama_provider_accepts_loopback_endpoints() -> None:
    """Loopback addresses 127.0.0.1, localhost, and [::1] are accepted."""
    r_cfg = ReasoningConfig()
    clock = SystemClock()

    p1 = OllamaProvider(ModelConfig(endpoint="http://127.0.0.1:11434"), r_cfg, clock)
    assert p1.provider_id == "ollama"

    p2 = OllamaProvider(ModelConfig(endpoint="http://localhost:11434"), r_cfg, clock)
    assert p2.provider_id == "ollama"

    p3 = OllamaProvider(ModelConfig(endpoint="http://[::1]:11434"), r_cfg, clock)
    assert p3.provider_id == "ollama"


# ---------------------------------------------------------------------------
# Probe Status Mapping Tests
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_ollama_provider_probe_not_configured_when_model_name_empty() -> None:
    """When model.name is empty, probe returns ModelStatus.NOT_CONFIGURED (§F.13.2)."""
    p = OllamaProvider(
        ModelConfig(endpoint="http://127.0.0.1:11434", name=""),
        ReasoningConfig(),
        SystemClock(),
    )
    res = p.probe()
    assert res.status == ModelStatus.NOT_CONFIGURED
    assert res.model_name is None


@pytest.mark.reasoning
def test_ollama_provider_probe_unreachable_on_connection_refused() -> None:
    """When endpoint is unreachable, probe returns ModelStatus.UNREACHABLE."""
    # Port 65431 is unused on loopback
    p = OllamaProvider(
        ModelConfig(endpoint="http://127.0.0.1:65431", name="llama3"),
        ReasoningConfig(),
        SystemClock(),
    )
    res = p.probe()
    assert res.status == ModelStatus.UNREACHABLE


@pytest.mark.reasoning
def test_ollama_provider_probe_model_missing_on_404(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """When Ollama returns 404 for model, probe returns ModelStatus.MODEL_MISSING."""
    _, endpoint, handler = mock_server
    handler.response_status = 404
    handler.response_body = b'{"error": "model \'missing-model\' not found"}'

    p = OllamaProvider(
        ModelConfig(endpoint=endpoint, name="missing-model"),
        ReasoningConfig(),
        SystemClock(),
    )
    res = p.probe()
    assert res.status == ModelStatus.MODEL_MISSING


@pytest.mark.reasoning
def test_ollama_provider_probe_digest_mismatch_returns_model_missing(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """When configured digest differs from server digest, probe returns MODEL_MISSING."""
    _, endpoint, handler = mock_server
    handler.response_status = 200
    handler.response_body = b'{"models": [{"name": "qwen2.5:7b", "digest": "sha256:serverdigest123"}]}'

    p = OllamaProvider(
        ModelConfig(
            endpoint=endpoint,
            name="qwen2.5:7b",
            digest="sha256:differentdigest456",
        ),
        ReasoningConfig(),
        SystemClock(),
    )
    res = p.probe()
    assert res.status == ModelStatus.MODEL_MISSING


@pytest.mark.reasoning
def test_ollama_provider_probe_available_on_matching_model(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """When model name and digest match, probe returns ModelStatus.AVAILABLE."""
    _, endpoint, handler = mock_server
    handler.response_status = 200
    handler.response_body = b'{"models": [{"name": "qwen2.5:7b", "digest": "sha256:matchingdigest123"}]}'

    p = OllamaProvider(
        ModelConfig(
            endpoint=endpoint,
            name="qwen2.5:7b",
            digest="sha256:matchingdigest123",
        ),
        ReasoningConfig(),
        SystemClock(),
    )
    res = p.probe()
    assert res.status == ModelStatus.AVAILABLE
    assert res.model_name == "qwen2.5:7b"
    assert res.model_digest == "sha256:matchingdigest123"


# ---------------------------------------------------------------------------
# Infer Functionality & Limits
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_ollama_provider_infer_valid_response(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """Valid server response extracts raw_text and returns AVAILABLE status."""
    _, endpoint, handler = mock_server
    handler.response_status = 200
    raw_model_json = '{"evidenceState": "sufficient", "observedFacts": []}'
    handler.response_body = json.dumps({"response": raw_model_json, "done": True}).encode("utf-8")

    clock = SystemClock()
    p = OllamaProvider(
        ModelConfig(endpoint=endpoint, name="qwen2.5:7b"),
        ReasoningConfig(),
        clock,
    )
    result: ProviderRawResult = p.infer(
        _dummy_prompt(),
        schema={},
        deadline_monotonic=clock.monotonic() + 10.0,
    )
    assert result.status == ModelStatus.AVAILABLE
    assert result.raw_text == raw_model_json
    assert result.elapsed_ms >= 0
    assert result.truncated is False


@pytest.mark.reasoning
def test_ollama_provider_infer_timeout(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """When inference takes longer than deadline, returns ModelStatus.TIMED_OUT with raw_text=None."""
    _, endpoint, handler = mock_server
    handler.delay_seconds = 0.5

    clock = SystemClock()
    p = OllamaProvider(
        ModelConfig(endpoint=endpoint, name="qwen2.5:7b"),
        ReasoningConfig(),
        clock,
    )
    # Set deadline 50ms in the future
    result = p.infer(
        _dummy_prompt(),
        schema={},
        deadline_monotonic=clock.monotonic() + 0.05,
    )
    assert result.status == ModelStatus.TIMED_OUT
    assert result.raw_text is None


@pytest.mark.reasoning
def test_ollama_provider_infer_bounded_read_cap_256k(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """A huge payload (> 256 KiB) is cut off at the cap and marked truncated (§F.13.2)."""
    _, endpoint, handler = mock_server
    handler.response_status = 200
    huge_data = b"x" * 300_000
    handler.response_body = huge_data

    clock = SystemClock()
    p = OllamaProvider(
        ModelConfig(endpoint=endpoint, name="qwen2.5:7b", max_response_bytes=262144),
        ReasoningConfig(),
        clock,
    )
    result = p.infer(
        _dummy_prompt(),
        schema={},
        deadline_monotonic=clock.monotonic() + 10.0,
    )
    assert result.truncated is True


@pytest.mark.reasoning
def test_ollama_provider_infer_refuses_gzip_encoding(
    mock_server: tuple[http.server.HTTPServer, str, type[_CustomHttpHandler]],
) -> None:
    """When server sends Content-Encoding: gzip, provider refuses decompressed payload."""
    _, endpoint, handler = mock_server
    handler.response_status = 200
    handler.response_headers = {"Content-Type": "application/json", "Content-Encoding": "gzip"}
    handler.response_body = gzip.compress(b'{"response": "compressed text"}')

    clock = SystemClock()
    p = OllamaProvider(
        ModelConfig(endpoint=endpoint, name="qwen2.5:7b"),
        ReasoningConfig(),
        clock,
    )
    result = p.infer(
        _dummy_prompt(),
        schema={},
        deadline_monotonic=clock.monotonic() + 10.0,
    )
    assert result.status in (ModelStatus.VALIDATION_FAILED, ModelStatus.UNREACHABLE)
    assert result.raw_text is None


# ---------------------------------------------------------------------------
# RecordedProvider Tests
# ---------------------------------------------------------------------------


@pytest.mark.reasoning
def test_recorded_provider_serves_recorded_responses() -> None:
    """RecordedProvider returns recorded ProviderRawResult for known fingerprint."""
    recordings = {
        "fingerprint123": '{"evidenceState": "sufficient"}',
    }
    p = RecordedProvider(recordings=recordings)
    probe = p.probe()
    assert probe.status == ModelStatus.AVAILABLE

    prompt = _dummy_prompt(fingerprint="fingerprint123")
    res = p.infer(prompt, schema={}, deadline_monotonic=1000.0)
    assert res.status == ModelStatus.AVAILABLE
    assert res.raw_text == '{"evidenceState": "sufficient"}'

    unknown_prompt = _dummy_prompt(fingerprint="unknown999")
    unknown_res = p.infer(unknown_prompt, schema={}, deadline_monotonic=1000.0)
    assert unknown_res.status == ModelStatus.MODEL_MISSING
