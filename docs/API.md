# Cortex Loopback HTTP API Specification (v0.4.0)

This document is the authoritative specification and contract for the Cortex read-only HTTP API (§F.9, §F.10).

## 1. Overview & Transport Guarantees
- **Transport**: `http.server.ThreadingHTTPServer` with `daemon_threads = True` and worker concurrency bound (`max_workers \le 16`).
- **Binding Policy**: Defaults strictly to `127.0.0.1`. Non-loopback binding is refused unless (1) `api.allow_non_loopback = true` in configuration, (2) token file has owner-only permissions, and (3) daemon is launched with `--i-understand-the-risk`.
- **Authentication**: 32-byte URL-safe token in `var/api_token` presented via `Authorization: Bearer <token>` and verified via `hmac.compare_digest`. `GET /v1/health` is the only unauthenticated endpoint.
- **Store Access**: Handlers borrow read connections from the storage engine reader pool with bounded timeout (default 250ms). Exhaustion yields `503` with `code = read_pool_exhausted` and `Retry-After: 1`. Zero writer thread or event loop access.
- **Limits**:
  - Request headers: $\le 8\text{ KiB}$ (431 `headers_too_large`).
  - Request body: $\le 64\text{ KiB}$ (413 `body_too_large`).
  - List endpoint limit: $\le 500$ (400 `limit_exceeded`).
  - Query time range: $\le 86400\text{s}$ (400 `range_too_large`).
  - Response size: $\le 8\text{ MiB}$ (500 `response_too_large`).

---

## 2. Response Envelope (§F.10.1)

Every 2xx response returns `Content-Type: application/json` with keys in this exact order:

```json
{
  "api_version": "1",
  "generated_at_utc": "2026-08-23T16:28:17Z",
  "coverage": {
    "earliest_retained_utc": "2026-08-16T09:14:02Z",
    "latest_retained_utc": "2026-08-23T16:28:17Z",
    "requested_from_utc": "2026-08-23T16:13:17Z",
    "requested_to_utc": "2026-08-23T16:28:17Z",
    "clamped": false,
    "partial": false
  },
  "data": {},
  "next_cursor": null,
  "warnings": []
}
```

---

## 3. Error Responses (§F.10.4)

Errors return `Content-Type: application/problem+json` matching RFC 7807:

```json
{
  "type": "about:blank",
  "title": "range_too_large",
  "status": 400,
  "code": "range_too_large",
  "template_id": "E_RANGE_TOO_LARGE",
  "slots": {"max_seconds": "86400"},
  "instance": "/v1/timeline"
}
```

---

## 4. Route Table (13 Read-Only Endpoints)

| Method | Path | Auth | Parameters / Limits | Description |
|---|---|---|---|---|
| `GET` | `/v1/health` | No | None | Server health, API version, and daemon uptime. |
| `GET` | `/v1/capabilities` | Yes | None | Probed host telemetry capabilities. |
| `GET` | `/v1/observers` | Yes | None | Observer engine health and retry metrics. |
| `GET` | `/v1/system/summary` | Yes | `window_seconds` $\le 3600$ | System-wide CPU, Memory, Disk, and Network telemetry. |
| `GET` | `/v1/processes/top` | Yes | `limit` $\le 50$, `sort \in {cpu, rss}` | Top resource-consuming processes. |
| `GET` | `/v1/timeline` | Yes | `from`, `to`, `types`, `limit` $\le 500$, `cursor` | Keyset-paginated timeline events. |
| `GET` | `/v1/events/{event_id}` | Yes | Path `event_id` | Single event envelope and resolved evidence references. |
| `GET` | `/v1/detections` | Yes | `from`, `to`, `limit` $\le 500$, `cursor` | Keyset-paginated anomaly detections. |
| `GET` | `/v1/episodes` | Yes | `from`, `to`, `limit` $\le 500$, `cursor` | Keyset-paginated causal episodes. |
| `GET` | `/v1/episodes/{episode_id}` | Yes | Path `episode_id` | Episode detail, timeline events, and missing evidence. |
| `GET` | `/v1/evidence/{reference_id}` | Yes | Path `reference_id` | Evidence resolution (`resolved`, `pruned`, or `unknown`). |
| `GET` | `/v1/self` | Yes | None | Self-monitoring metrics, queue depth, and drop counts. |
| `POST` | `/v1/explain` | Yes | Body $\le 64\text{ KiB}$ | Deterministic causal explanation for range or episode. |
| `POST` | `/v1/reason` | Yes | Body $\le 64\text{ KiB}$ | Structured reasoning over evidence packages. |
| `GET` | `/v1/reason/{request_id}` | Yes | Path `request_id` | Retrieve stored reasoning request and outcome. |
| `GET` | `/v1/model/status` | Yes | None | Probe status of local reasoning model and provider. |

---

## 5. Route Details

### `GET /v1/health`
- **Auth**: None
- **Response `data`**:
  - `status`: `"ok"` (string)
  - `api_version`: `"1"` (string)
  - `uptime_seconds`: integer count of seconds since API start.

### `GET /v1/capabilities`
- **Auth**: Bearer token
- **Response `data`**:
  - `capabilities`: Array of `{name, status, requires_elevation, last_probed_utc}`.

### `GET /v1/observers`
- **Auth**: Bearer token
- **Response `data`**:
  - `observers`: Array of `{id, mechanism, state, last_success_utc, last_error_code, next_retry_utc, consecutive_failures}`.

### `GET /v1/system/summary`
- **Auth**: Bearer token
- **Query Parameters**:
  - `window_seconds`: integer, default 900, maximum 3600.
- **Response `data`**:
  - `cpu`: `{value, unit: "percent", status}`
  - `memory`: `{value, unit: "percent", status}`
  - `disk`: `{value, unit: "percent", status}`
  - `network`: `{value, unit: "bytes_per_sec", status}`
  - `series`: array of integer percentage points.

### `GET /v1/processes/top`
- **Auth**: Bearer token
- **Query Parameters**:
  - `limit`: integer $\le 50$, default 10.
  - `sort`: string $\in \{\text{"cpu"}, \text{"rss"}\}$, default `"cpu"`.
- **Response `data`**:
  - `processes`: Array of `{pid, name, cpu_percent, rss_bytes, created_utc}`.

### `GET /v1/timeline`
- **Auth**: Bearer token
- **Query Parameters**:
  - `from`: ISO 8601 UTC timestamp.
  - `to`: ISO 8601 UTC timestamp.
  - `types`: comma-separated event types.
  - `limit`: integer $\le 500$, default 50.
  - `cursor`: opaque string token for keyset pagination.
- **Response `data`**:
  - `items`: Array of `{event_id, event_type, occurred_at_utc, payload}`.

### `GET /v1/events/{event_id}`
- **Auth**: Bearer token
- **Response `data`**:
  - Event envelope `{event_id, event_type, occurred_at_utc, payload, evidence_refs}`.

### `GET /v1/detections`
- **Auth**: Bearer token
- **Query Parameters**:
  - `from`, `to`, `limit` $\le 500$, `cursor`.
- **Response `data`**:
  - `detections`: Array of `{detection_id, rule_id, detected_at_utc, confidence}`.

### `GET /v1/episodes`
- **Auth**: Bearer token
- **Query Parameters**:
  - `from`, `to`, `limit` $\le 500$, `cursor`.
- **Response `data`**:
  - `episodes`: Array of `{episode_id, state, started_at_utc, closed_at_utc, title}`.

### `GET /v1/episodes/{episode_id}`
- **Auth**: Bearer token
- **Response `data`**:
  - `{episode_id, state, started_at_utc, closed_at_utc, title, events, missing_evidence}`.

### `GET /v1/evidence/{reference_id}`
- **Auth**: Bearer token
- **Response `data`**:
  - `{reference_id, kind, resolution, unresolved_reason, record}`.
  - Resolution is `"resolved"`, `"unresolved"` with `"pruned_by_retention"`, or `"unresolved"` with `"reference_not_found"`.

### `GET /v1/self`
- **Auth**: Bearer token
- **Response `data`**:
  - `metrics`: `{scheduler_drift_ms, queue_depth, drop_counts, database_bytes, uptime_seconds}`.

### `POST /v1/explain`
- **Auth**: Bearer token
- **Body Schema**:
  ```json
  {"scope": {"kind": "range", "from_utc": "2026-08-23T16:00:00Z", "to_utc": "2026-08-23T16:15:00Z"}}
  ```
  or
  ```json
  {"scope": {"kind": "episode", "episode_id": "ep-1234"}}
  ```
- **Response `data`**:
  - Serialized `Explanation` JSON matching §F.1 schema and CLI output bytes.

### `POST /v1/reason`
- **Auth**: Bearer token
- **Body Schema**:
  ```json
  {"question_kind": "why_slow_now", "from": "2026-08-28T11:45:00Z", "to": "2026-08-28T12:00:00Z"}
  ```
- **Response `data`**:
  - `{request_id, provider_id, provider_version, model_status, evidence_state, claims, conclusion, missing_evidence, recommended_investigations, integrity}`.

### `GET /v1/reason/{request_id}`
- **Auth**: Bearer token
- **Response `data`**:
  - Stored reasoning request details and outcome integrity record.

### `GET /v1/model/status`
- **Auth**: Bearer token
- **Response `data`**:
  - `{provider_id, provider_version, model_status, model_name, model_digest, detail}`.

### `GET /v1/recommendations`
- **Auth**: Bearer token
- **Query Params**: `risk_tier` (`investigate`, `safe_diagnostic`), `fresh_only` (`true`, `false`), `limit` (int, default 50), `cursor` (str)
- **Response `data`**:
  - `items`: Array of `{recommendation_row_id, recommendation_id, request_id, created_at_utc, package_fingerprint, risk_tier, reversibility, template_id, slots, evidence_ids, confidence_band, stale_after_utc}`.
  - `next_cursor`: Opaque pagination cursor or `null`.

### `GET /v1/recommendations/{id}`
- **Auth**: Bearer token
- **Response `data`**:
  - Single recommendation record matching the row schema above.

### `POST /v1/actions/preview`

- **Auth**: Bearer token
- **Body Schema**:
  ```json
  {"action_type": "notify.v1", "risk_tier": "investigate", "target": {"kind": "notification", "key": "k1"}, "payload": {"message": "..."}, "evidence_ids": ["ev-001"], "evidence_band": "high"}
  ```
- **Response `data`**:
  - `proposal`: Proposal payload record.
  - `decision`: `{allowed, reason, detail, evaluated_at_utc}`. Works even when `actions.enabled = false`.

### `POST /v1/actions/{proposal_id}/approve`
- **Auth**: Bearer token + local confirmation (ADR-033).
- **Headers**: `X-Cortex-Approval-Confirm` (`hmac_sha256(local_secret, proposal_fingerprint)`).
- **Requirements**: `actions.allow_api_approval = true` and valid local confirmation signature; otherwise `403 approval_requires_local_confirmation`.
- **Response `data`**:
  - `{approval_id, proposal_id, token, issued_at_utc, expires_at_utc}`.

### `POST /v1/actions/{proposal_id}/execute`
- **Auth**: Bearer token + approval token.
- **Headers**: `X-Cortex-Approval-Token: <token>`.
- **Requirements**: Runs 5-check pre-execution validation (§F.12.2). Returns 409 if approval missing/expired/consumed or live state void.
- **Response `data`**:
  - `{execution_id, proposal_id, outcome, detail, output_path}`.

### `GET /v1/actions`
- **Auth**: Bearer token
- **Query Params**: `limit` (int, default 50)
- **Response `data`**:
  - `items`: Array of action proposals and execution summaries.

### `GET /v1/actions/{id}`
- **Auth**: Bearer token
- **Response `data`**:
  - `proposal`: Proposal record.
  - `audit_trail`: Tamper-evident hash chain records.
  - `audit_chain_verified`: `true` if hash chain is cryptographically intact.
  - `tampered_sequence`: `null` if intact, sequence integer if broken.



