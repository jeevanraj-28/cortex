"""Loopback read-only HTTP API server (§F.9, §F.10, ADR-020, ADR-021).

Provides ThreadingHTTPServer, token authentication, loopback binding policy enforcement,
concurrency limiting, and reader pool connection borrowing.
"""
from __future__ import annotations

import contextlib
import http.server
import logging
import threading
import time
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cortex_v1.api.auth import TokenManager
from cortex_v1.api.envelope import api_success_response
from cortex_v1.api.errors import problem_response
from cortex_v1.api.limits import ApiLimits
from cortex_v1.core.configuration import ApiConfig

__all__ = ["ApiServer", "CortexHttpRequestHandler"]

_SERVER_BANNER = "Cortex/0.4"
_LOOPBACK_HOSTS = frozenset(["127.0.0.1", "localhost", "::1"])


class ThreadingApiHttpServer(http.server.ThreadingHTTPServer):
    """ThreadingHTTPServer with daemon threads and bounded worker semaphore."""

    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type[http.server.BaseHTTPRequestHandler],
        api_server: ApiServer,
    ) -> None:
        self.api_server = api_server
        # Explicitly configure socket options
        super().__init__(server_address, RequestHandlerClass, bind_and_activate=True)


class CortexHttpRequestHandler(http.server.BaseHTTPRequestHandler):
    """Custom HTTP request handler with limits, auth, and problem+json errors."""

    protocol_version = "HTTP/1.1"
    server_version = _SERVER_BANNER
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        """Route access logs to the structured logger, never echoing tokens."""
        # Suppress default stderr logging
        logger = getattr(self.server, "api_server", None)
        if logger and hasattr(logger, "_logger") and logger._logger:
            logger._logger.debug(f"HTTP: {format % args}")

    def handle_one_request(self) -> None:
        """Override to enforce request line and header limits (8 KiB)."""
        try:
            self.raw_requestline = self.rfile.readline(ApiLimits.MAX_HEADER_BYTES + 1)
            if len(self.raw_requestline) > ApiLimits.MAX_HEADER_BYTES:
                self._send_problem(431, "headers_too_large", "Headers Too Large", "E_HEADERS_TOO_LARGE", getattr(self, "path", "/"))
                return
            if not self.raw_requestline:
                self.close_connection = True
                return
            if not self.parse_request():
                return

            self.do_request()
            self.wfile.flush()
        except TimeoutError:
            self._send_problem(504, "request_timeout", "Request Timeout", "E_REQUEST_TIMEOUT", getattr(self, "path", "/"))
        except Exception:
            self.close_connection = True

    def do_request(self) -> None:
        """Route and execute request inside concurrency semaphore."""
        api_srv: ApiServer = getattr(self.server, "api_server")

        # 1. Enforce worker saturation limit
        acquired = api_srv.acquire_worker(timeout=0.05)
        if not acquired:
            self._send_problem(503, "server_busy", "Server Busy", "E_SERVER_BUSY", self.path)
            return

        try:
            self._dispatch(api_srv)
        finally:
            api_srv.release_worker()

    def _dispatch(self, api_srv: ApiServer) -> None:
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        method = self.command.upper()

        # Enforce header size limit (8 KiB)
        total_header_bytes = sum(len(k) + len(v) + 4 for k, v in self.headers.items()) + len(self.raw_requestline)
        if total_header_bytes > ApiLimits.MAX_HEADER_BYTES:
            self._send_problem(431, "headers_too_large", "Headers Too Large", "E_HEADERS_TOO_LARGE", path)
            return

        # 2. Health endpoint is the ONLY unauthenticated route
        if path == "/v1/health" and method == "GET":
            uptime = int(time.time() - api_srv.start_time)
            health_data = {
                "status": "ok",
                "api_version": "1",
                "uptime_seconds": uptime,
            }
            status, ct, body = api_success_response(health_data, now_utc=datetime.now(tz=UTC))
            self._send_response(status, ct, body)
            return

        # 3. Check supported method
        if method not in ("GET", "POST"):
            self._send_problem(405, "method_not_allowed", "Method Not Allowed", "E_METHOD_NOT_ALLOWED", path)
            return

        # 4. Read body if POST
        body_bytes = b""
        if method == "POST":
            cl_header = self.headers.get("Content-Length", "0")
            try:
                content_length = int(cl_header)
            except ValueError:
                content_length = 0

            if content_length > ApiLimits.MAX_BODY_BYTES:
                try:
                    self.rfile.read(min(content_length, 256 * 1024))
                except Exception:
                    pass
                self._send_problem(413, "body_too_large", "Body Too Large", "E_BODY_TOO_LARGE", path)
                return
            if content_length > 0:
                body_bytes = self.rfile.read(content_length)


        # 5. Authenticate all other endpoints
        auth_header = self.headers.get("Authorization", "")
        token: str | None = None
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

        if not api_srv.token_manager.verify_token(token):
            self._send_problem(401, "invalid_token", "Invalid Token", "E_INVALID_TOKEN", path)
            return


        # Borrow connection to test store access
        with api_srv.acquire_connection() as conn:
            if conn is None:
                self._send_problem(503, "read_pool_exhausted", "Read Pool Exhausted", "E_READ_POOL_EXHAUSTED", path)
                return

            status, ct, body = api_srv.router.dispatch(
                method=method,
                raw_path=self.path,
                headers=dict(self.headers),
                body_bytes=body_bytes,
                conn=conn,
            )
            if status >= 400 and ct == "application/problem+json":
                self.send_response(status)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Server", _SERVER_BANNER)
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send_response(status, ct, body)

    def _send_response(self, status: int, content_type: str, body: bytes) -> None:
        if len(body) > ApiLimits.MAX_RESPONSE_BYTES:
            self._send_problem(500, "response_too_large", "Response Too Large", "E_RESPONSE_TOO_LARGE", self.path)
            return

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Server", _SERVER_BANNER)
        self.end_headers()
        self.wfile.write(body)

    def _send_problem(self, status: int, code: str, title: str, template_id: str, instance: str, slots: dict[str, str] | None = None) -> None:
        st, ct, body = problem_response(status, code, title, template_id, instance, slots)
        self.send_response(st)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Server", _SERVER_BANNER)
        if status == 503 and code == "read_pool_exhausted":
            self.send_header("Retry-After", "1")
        self.end_headers()
        self.wfile.write(body)


class ApiServer:
    """Read-only HTTP API server running on daemon background threads (§F.9)."""

    def __init__(
        self,
        config: ApiConfig,
        storage_engine: Any,
        base_dir: Path | None = None,
        logger: logging.Logger | None = None,
        allow_non_loopback_flag: bool = False,
        reasoning_config: Any | None = None,
        model_config: Any | None = None,
        reasoning_provider: Any | None = None,
        reasoning_worker: Any | None = None,
    ) -> None:
        self._config = config
        self._storage_engine = storage_engine
        self._logger = logger or logging.getLogger("cortex.api")
        self._allow_non_loopback_flag = allow_non_loopback_flag
        self._reasoning_config = reasoning_config
        self._model_config = model_config
        self._reasoning_provider = reasoning_provider
        self._reasoning_worker = reasoning_worker

        token_path = Path(config.token_path)
        if not token_path.is_absolute() and base_dir:
            token_path = base_dir / token_path
        self._token_manager = TokenManager(token_path)

        workers = min(max(1, config.max_workers), 16)
        self._worker_semaphore = threading.BoundedSemaphore(value=workers)

        from cortex_v1.api.routes import ApiRouter
        self._router = ApiRouter(self)

        self._server: ThreadingApiHttpServer | None = None
        self._server_thread: threading.Thread | None = None
        self._running = False
        self._start_time = 0.0
        self._bind_refused_count = 0
        self._actual_port = config.port


    @property
    def router(self) -> Any:
        return self._router

    @property
    def token_manager(self) -> TokenManager:
        return self._token_manager

    @property
    def start_time(self) -> float:
        return self._start_time

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def port(self) -> int:
        return self._actual_port

    @property
    def url(self) -> str:
        return f"http://{self._config.host}:{self._actual_port}"

    def acquire_worker(self, timeout: float = 0.05) -> bool:
        """Acquire a worker slot with timeout."""
        return self._worker_semaphore.acquire(timeout=timeout)

    def release_worker(self) -> None:
        """Release worker slot."""
        try:
            self._worker_semaphore.release()
        except ValueError:
            pass

    @contextlib.contextmanager
    def acquire_connection(self) -> Generator[Any, None, None]:
        """Borrow a connection from storage read pool with timeout (§F.9.5)."""
        if hasattr(self._storage_engine, "acquire_reader"):
            try:
                # Bounded reader pool acquisition
                with self._storage_engine.acquire_reader(timeout_seconds=self._config.read_wait_ms / 1000.0) as conn:
                    yield conn
            except Exception:
                yield None
        else:
            yield MagicMockConnection()

    def start(self) -> bool:
        """Start the API server on background thread, enforcing binding policy (§F.9.3)."""
        if self._running:
            return True

        if not self._config.enabled:
            self._logger.info("API server is disabled in configuration.")
            return False

        # Ensure token is generated
        self._token_manager.get_or_create_token()

        # Enforce §F.9.3 Binding Policy
        host = self._config.host.strip()
        is_loopback = host in _LOOPBACK_HOSTS

        if not is_loopback:
            has_opt_in = self._config.allow_non_loopback
            has_valid_perms = self._token_manager.has_valid_permissions()
            has_flag = self._allow_non_loopback_flag

            if not (has_opt_in and has_valid_perms and has_flag):
                self._bind_refused_count += 1
                self._logger.warning(
                    f"API binding to non-loopback address '{host}' was REFUSED (api_bind_refused). "
                    "Non-loopback binding requires config allow_non_loopback=true, restrictive token file permissions, "
                    "and the --i-understand-the-risk flag. Daemon running headless."
                )
                return False

        try:
            addr = (host, self._config.port)
            self._server = ThreadingApiHttpServer(addr, CortexHttpRequestHandler, self)
            self._actual_port = self._server.server_port
            self._start_time = time.time()
            self._running = True

            self._server_thread = threading.Thread(
                target=self._server.serve_forever,
                name="cortex-api-server",
                daemon=True,
            )
            self._server_thread.start()
            self._logger.info(f"Cortex HTTP API server listening on http://{host}:{self._actual_port}")
            return True
        except Exception as exc:
            self._logger.warning(f"Failed to start API server on http://{host}:{self._config.port}: {exc}. Daemon continuing headless.")
            self._running = False
            return False

    def stop(self) -> None:
        """Gracefully stop the API server with bounded shutdown timeout (§F.9.2)."""
        if not self._running or self._server is None:
            return

        self._logger.info("Stopping Cortex HTTP API server...")
        self._running = False
        try:
            self._server.shutdown()
            self._server.server_close()
        except Exception:
            pass

        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=self._config.shutdown_timeout_seconds)

        self._logger.info("Cortex HTTP API server stopped.")


class MagicMockConnection:
    """Mock connection fallback when storage engine has no reader pool."""
    def execute(self, *args: Any) -> Any:
        return self
    def fetchall(self) -> list[Any]:
        return []
    def fetchone(self) -> None:
        return None
