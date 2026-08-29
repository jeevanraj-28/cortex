"""Recorded reasoning provider for deterministic golden tests (§F.4, §F.12).

TRUST: Serves frozen raw response strings keyed by package fingerprint without network access.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from cortex_v1.reasoning.contracts import (
    ModelStatus,
    ProviderProbeResult,
    ProviderRawResult,
)
from cortex_v1.reasoning.prompt import RenderedPrompt

__all__ = ["RecordedProvider"]


class RecordedProvider:
    """Byte-frozen recorded provider for golden test fixtures."""

    provider_id: str = "recorded"
    provider_version: str = "1.0.0"

    def __init__(
        self,
        recordings: Mapping[str, str | ProviderRawResult] | None = None,
        fixtures_dir: Path | None = None,
    ) -> None:
        self.recordings = dict(recordings or {})
        self.fixtures_dir = fixtures_dir

    def probe(self) -> ProviderProbeResult:
        """Always reports AVAILABLE since recorded provider operates entirely in memory."""
        return ProviderProbeResult(
            status=ModelStatus.AVAILABLE,
            provider_id=self.provider_id,
            provider_version=self.provider_version,
            model_name="recorded",
            model_digest=None,
            detail="probe.recorded.available",
        )

    def infer(
        self,
        prompt: RenderedPrompt,
        *,
        schema: Mapping[str, object],
        deadline_monotonic: float,
    ) -> ProviderRawResult:
        """Look up recorded response by package fingerprint or prompt text."""
        # 1. Check in-memory recordings
        for key in (prompt.package_fingerprint, prompt.delimiter, prompt.text):
            if key in self.recordings:
                entry = self.recordings[key]
                if isinstance(entry, ProviderRawResult):
                    return entry
                return ProviderRawResult(
                    status=ModelStatus.AVAILABLE,
                    raw_text=entry,
                    elapsed_ms=10,
                    truncated=False,
                )

        # 2. Check fixtures directory
        if self.fixtures_dir and self.fixtures_dir.exists():
            fixture_file = self.fixtures_dir / f"{prompt.package_fingerprint}.json"
            if fixture_file.is_file():
                try:
                    with open(fixture_file, encoding="utf-8") as f:
                        data = json.load(f)
                    raw_text = data if isinstance(data, str) else json.dumps(data)
                    return ProviderRawResult(
                        status=ModelStatus.AVAILABLE,
                        raw_text=raw_text,
                        elapsed_ms=10,
                        truncated=False,
                    )
                except Exception:
                    pass

        return ProviderRawResult(
            status=ModelStatus.MODEL_MISSING,
            raw_text=None,
            elapsed_ms=0,
            truncated=False,
        )
