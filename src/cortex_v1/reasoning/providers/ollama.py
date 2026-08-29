"""Ollama reasoning provider on stdlib urllib with loopback isolation (§F.12, §F.13).

TRUST: Provider outputs are untrusted raw strings read with hard byte caps and deadlines.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Mapping

from cortex_v1.core.clock import Clock
from cortex_v1.core.configuration import ModelConfig, ReasoningConfig
from cortex_v1.reasoning.contracts import (
    ModelStatus,
    ProviderProbeResult,
    ProviderRawResult,
)
from cortex_v1.reasoning.prompt import RenderedPrompt

__all__ = ["OllamaProvider"]

_LOOPBACK_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def _assert_loopback_endpoint(endpoint: str) -> None:
    """Raise ValueError if the endpoint host is not a loopback address (§F.13.5)."""
    parsed = urllib.parse.urlparse(endpoint)
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError(f"Invalid Ollama endpoint: {endpoint!r}")

    if hostname in _LOOPBACK_HOSTNAMES:
        return

    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_loopback:
            return
    except ValueError:
        pass

    raise ValueError(
        f"OllamaProvider endpoint host {hostname!r} is not a loopback address. "
        "Connecting to non-loopback hosts is forbidden in Phase 5."
    )


class OllamaProvider:
    """Standard library HTTP client for local Ollama on loopback (§F.12)."""

    provider_id: str = "ollama"
    provider_version: str = "1.0.0"

    def __init__(
        self,
        config: ModelConfig,
        reasoning_config: ReasoningConfig,
        clock: Clock,
    ) -> None:
        _assert_loopback_endpoint(config.endpoint)
        self.config = config
        self.reasoning_config = reasoning_config
        self.clock = clock

    def probe(self) -> ProviderProbeResult:
        """Probe local Ollama for availability and model matching."""
        if not self.config.name:
            return ProviderProbeResult(
                status=ModelStatus.NOT_CONFIGURED,
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                model_name=None,
                model_digest=None,
                detail="probe.ollama.not_configured",
            )

        url = f"{self.config.endpoint.rstrip('/')}/api/tags"
        req = urllib.request.Request(
            url,
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            method="GET",
        )
        timeout_s = min(5.0, float(self.reasoning_config.timeout_seconds))

        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                raw = resp.read(65536)
                data = json.loads(raw.decode("utf-8", errors="replace"))

            models = data.get("models", [])
            for m in models:
                m_name = m.get("name", "")
                if m_name == self.config.name or m_name.startswith(f"{self.config.name}:"):
                    m_digest = m.get("digest")
                    if self.config.digest and m_digest != self.config.digest:
                        return ProviderProbeResult(
                            status=ModelStatus.MODEL_MISSING,
                            provider_id=self.provider_id,
                            provider_version=self.provider_version,
                            model_name=self.config.name,
                            model_digest=m_digest,
                            detail="probe.ollama.digest_mismatch",
                        )
                    return ProviderProbeResult(
                        status=ModelStatus.AVAILABLE,
                        provider_id=self.provider_id,
                        provider_version=self.provider_version,
                        model_name=self.config.name,
                        model_digest=m_digest,
                        detail="probe.ollama.available",
                    )

            return ProviderProbeResult(
                status=ModelStatus.MODEL_MISSING,
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                model_name=self.config.name,
                model_digest=None,
                detail="probe.ollama.model_not_found",
            )

        except urllib.error.HTTPError as e:
            status = ModelStatus.MODEL_MISSING if e.code == 404 else ModelStatus.UNREACHABLE
            return ProviderProbeResult(
                status=status,
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                model_name=self.config.name,
                model_digest=None,
                detail=f"probe.ollama.http_{e.code}",
            )
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionRefusedError, OSError):
            return ProviderProbeResult(
                status=ModelStatus.UNREACHABLE,
                provider_id=self.provider_id,
                provider_version=self.provider_version,
                model_name=self.config.name,
                model_digest=None,
                detail="probe.ollama.unreachable",
            )

    def infer(
        self,
        prompt: RenderedPrompt,
        *,
        schema: Mapping[str, object],
        deadline_monotonic: float,
    ) -> ProviderRawResult:
        """Execute single inference against local Ollama with monotonic deadline and read cap."""
        start_t = self.clock.monotonic()
        remaining_timeout = deadline_monotonic - start_t
        if remaining_timeout <= 0:
            return ProviderRawResult(
                status=ModelStatus.TIMED_OUT,
                raw_text=None,
                elapsed_ms=0,
                truncated=False,
            )

        if not self.config.name:
            return ProviderRawResult(
                status=ModelStatus.NOT_CONFIGURED,
                raw_text=None,
                elapsed_ms=0,
                truncated=False,
            )

        payload_dict: dict[str, object] = {
            "model": self.config.name,
            "prompt": prompt.text,
            "stream": False,
            "options": {
                "temperature": 0,
                "seed": self.config.seed,
                "top_k": 1,
                "num_predict": self.config.num_predict,
            },
        }
        if schema:
            payload_dict["format"] = schema

        body_bytes = json.dumps(payload_dict).encode("utf-8")
        url = f"{self.config.endpoint.rstrip('/')}/api/generate"
        req = urllib.request.Request(
            url,
            data=body_bytes,
            headers={
                "Content-Type": "application/json",
                "Accept-Encoding": "identity",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=remaining_timeout) as resp:
                elapsed_ms = max(0, int((self.clock.monotonic() - start_t) * 1000))
                # Check for forbidden gzip encoding
                content_encoding = resp.headers.get("Content-Encoding", "").lower()
                if "gzip" in content_encoding or "deflate" in content_encoding:
                    return ProviderRawResult(
                        status=ModelStatus.VALIDATION_FAILED,
                        raw_text=None,
                        elapsed_ms=elapsed_ms,
                        truncated=False,
                    )

                # Bounded read
                max_bytes = self.config.max_response_bytes
                raw_bytes = resp.read(max_bytes + 1)
                truncated = len(raw_bytes) > max_bytes
                if truncated:
                    return ProviderRawResult(
                        status=ModelStatus.VALIDATION_FAILED,
                        raw_text=None,
                        elapsed_ms=elapsed_ms,
                        truncated=True,
                    )

                data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
                response_str = data.get("response")
                if response_str is None:
                    return ProviderRawResult(
                        status=ModelStatus.VALIDATION_FAILED,
                        raw_text=None,
                        elapsed_ms=elapsed_ms,
                        truncated=False,
                    )

                return ProviderRawResult(
                    status=ModelStatus.AVAILABLE,
                    raw_text=response_str,
                    elapsed_ms=elapsed_ms,
                    truncated=False,
                )

        except urllib.error.HTTPError as e:
            elapsed_ms = max(0, int((self.clock.monotonic() - start_t) * 1000))
            status = ModelStatus.MODEL_MISSING if e.code == 404 else ModelStatus.UNREACHABLE
            return ProviderRawResult(
                status=status,
                raw_text=None,
                elapsed_ms=elapsed_ms,
                truncated=False,
            )
        except (TimeoutError, socket.timeout, http.client.RemoteDisconnected):
            elapsed_ms = max(0, int((self.clock.monotonic() - start_t) * 1000))
            return ProviderRawResult(
                status=ModelStatus.TIMED_OUT,
                raw_text=None,
                elapsed_ms=elapsed_ms,
                truncated=False,
            )
        except urllib.error.URLError as e:
            elapsed_ms = max(0, int((self.clock.monotonic() - start_t) * 1000))
            if isinstance(e.reason, (TimeoutError, socket.timeout)):
                return ProviderRawResult(
                    status=ModelStatus.TIMED_OUT,
                    raw_text=None,
                    elapsed_ms=elapsed_ms,
                    truncated=False,
                )
            return ProviderRawResult(
                status=ModelStatus.UNREACHABLE,
                raw_text=None,
                elapsed_ms=elapsed_ms,
                truncated=False,
            )
        except (ConnectionRefusedError, OSError):
            elapsed_ms = max(0, int((self.clock.monotonic() - start_t) * 1000))
            return ProviderRawResult(
                status=ModelStatus.UNREACHABLE,
                raw_text=None,
                elapsed_ms=elapsed_ms,
                truncated=False,
            )
