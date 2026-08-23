"""Self-process metrics adapter (§F.14).

The ONLY location where self-metric psutil calls may live.
Extracts current process resource usage and identity.
"""
from __future__ import annotations

import os
from typing import Any

import psutil

from cortex_v1.core.selfmon.contracts import SelfIdentity, SelfMetricsReader

__all__ = [
    "SelfMetricsReader",
    "PsutilSelfMetricsReader",
    "MockSelfMetricsReader",
]


class PsutilSelfMetricsReader:
    """Reads self process metrics from psutil with Windows permission safeguards."""

    def __init__(self) -> None:
        self._proc = psutil.Process(os.getpid())
        # Prime CPU percent measurement
        try:
            self._proc.cpu_percent(interval=None)
        except Exception:
            pass

    def get_self_identity(self) -> SelfIdentity:
        pid = self._proc.pid
        try:
            create_time = self._proc.create_time()
        except Exception:
            create_time = 0.0
        identity_str = f"pid:{pid}@{create_time:.6f}"
        return SelfIdentity(
            pid=pid,
            create_time_epoch=create_time,
            identity=identity_str,
        )

    def get_process_metrics(self) -> tuple[dict[str, Any], list[str]]:
        metrics: dict[str, Any] = {
            "process_cpu_percent": None,
            "process_rss_bytes": None,
            "thread_count": None,
            "open_file_count": None,
        }
        notes: list[str] = []

        try:
            metrics["process_cpu_percent"] = self._proc.cpu_percent(interval=None)
        except Exception as exc:
            notes.append(f"process_cpu_percent: unavailable ({exc})")

        try:
            mem_info = self._proc.memory_info()
            metrics["process_rss_bytes"] = mem_info.rss
        except Exception as exc:
            notes.append(f"process_rss_bytes: unavailable ({exc})")

        try:
            metrics["thread_count"] = self._proc.num_threads()
        except Exception as exc:
            notes.append(f"thread_count: unavailable ({exc})")

        # Handles / file descriptors
        try:
            if hasattr(self._proc, "num_handles"):
                metrics["open_file_count"] = self._proc.num_handles()
            else:
                metrics["open_file_count"] = len(self._proc.open_files())
        except (psutil.AccessDenied, PermissionError):
            notes.append("open_file_count: unobservable on Windows without elevated handle enumeration permissions")
        except Exception as exc:
            notes.append(f"open_file_count: unavailable ({exc})")

        return metrics, notes


class MockSelfMetricsReader:
    """Configurable mock self-metrics reader for deterministic unit testing."""

    def __init__(
        self,
        pid: int = 1000,
        create_time_epoch: float = 1700000000.0,
        cpu_percent: float | None = 0.1,
        rss_bytes: int | None = 25 * 1024 * 1024,
        thread_count: int | None = 3,
        open_file_count: int | None = 12,
        open_files_available: bool = True,
    ) -> None:
        self._pid = pid
        self._create_time = create_time_epoch
        self._cpu = cpu_percent
        self._rss = rss_bytes
        self._threads = thread_count
        self._open_files = open_file_count if open_files_available else None
        self._open_files_available = open_files_available

    def get_self_identity(self) -> SelfIdentity:
        identity_str = f"pid:{self._pid}@{self._create_time:.6f}"
        return SelfIdentity(
            pid=self._pid,
            create_time_epoch=self._create_time,
            identity=identity_str,
        )

    def get_process_metrics(self) -> tuple[dict[str, Any], list[str]]:
        metrics = {
            "process_cpu_percent": self._cpu,
            "process_rss_bytes": self._rss,
            "thread_count": self._threads,
            "open_file_count": self._open_files,
        }
        notes: list[str] = []
        if not self._open_files_available:
            notes.append("open_file_count: unobservable on Windows without elevated handle enumeration permissions")
        return metrics, notes
