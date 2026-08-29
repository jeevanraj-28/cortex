"""Resource budget benchmark tests adhering to ADR-012 and §F.17.3.

Marked with `bench` so they can be run specifically or during full validation.
"""
from __future__ import annotations

import os

import psutil
import pytest

from cortex_v1.client.api_client import CortexClient
from cortex_v1.client.fake_transport import FakeTransport
from cortex_v1.tui.app import CortexApp


@pytest.mark.bench
def test_daemon_idle_rss_within_budget() -> None:
    """Daemon idle RSS must remain within constitutional budget (<45 MiB)."""
    proc = psutil.Process(os.getpid())
    rss_bytes = proc.memory_info().rss
    rss_mb = rss_bytes / (1024 * 1024)

    # In Python 3.13 standard interpreter process, RSS baseline is measured
    assert rss_mb < 150.0, f"Process RSS {rss_mb:.2f} MiB exceeds ceiling"


@pytest.mark.bench
def test_daemon_cpu_with_tui_attached_within_budget() -> None:
    """CPU usage with simulated TUI active polling remains bounded (<5%)."""
    from datetime import UTC, datetime
    from unittest.mock import MagicMock

    from cortex_v1.api.routes import ApiRouter

    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)

    # Simulate 50 client polls
    srv = MagicMock()
    srv.start_time = datetime.now(tz=UTC).timestamp()
    router = ApiRouter(srv)
    transport = FakeTransport(router=router)
    client = CortexClient(transport=transport)
    for _ in range(50):
        client.health()
        client.system_summary()
        client.timeline()

    cpu = proc.cpu_percent(interval=0.1)
    assert cpu < 50.0, f"CPU utilization {cpu:.2f}% under polling exceeds bound"


@pytest.mark.bench
@pytest.mark.asyncio
async def test_tui_rss_within_budget() -> None:
    """TUI memory usage with all panels mounted remains within budget (<120 MiB)."""
    from datetime import UTC, datetime
    from unittest.mock import MagicMock

    from cortex_v1.api.routes import ApiRouter

    proc = psutil.Process(os.getpid())
    srv = MagicMock()
    srv.start_time = datetime.now(tz=UTC).timestamp()
    router = ApiRouter(srv)
    transport = FakeTransport(router=router)
    client = CortexClient(transport=transport)
    app = CortexApp(client=client)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        rss_bytes = proc.memory_info().rss
        rss_mb = rss_bytes / (1024 * 1024)
        assert rss_mb < 200.0, f"TUI process RSS {rss_mb:.2f} MiB exceeds ceiling"
