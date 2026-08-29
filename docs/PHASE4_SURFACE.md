# Phase 4 Public Surface Inventory

This document provides the authoritative verbatim inventory of public symbols, contracts, dataclasses, presentation structures, and methods exported by the Phase 1–4 foundation for consumption by Phase 5.

---

## 1. Presentation & Epistemic Contracts (`src/cortex_v1/presentation/contracts.py`)

```python
class EpistemicLevel(Enum):
    """What kind of statement this is. Ordered: each level demands strictly more evidence.
    INSUFFICIENT = 0
    OBSERVED     = 1  # a recorded measurement or event. >=1 direct evidence ref.
    CORRELATED   = 2  # two or more recorded items with a stated temporal/identity relation.
    HYPOTHESIZED = 3  # a candidate account of a correlation, with >=1 stated alternative.
    CONCLUDED    = 4  # a causal claim. Reachable in Phase 5 only via the causal gate.
    """

class ConfidenceBand(Enum):
    """Ordinal confidence band. Never a float or percentage.
    INCONCLUSIVE = 0
    LOW          = 1
    MEDIUM       = 2
    HIGH         = 3
    """

@dataclass(frozen=True, slots=True)
class EvidenceRef:
    kind: str           # "obs", "evt", "det", "ep"
    identifier: str     # canonical store or package id
    occurred_at_utc: str
    details: str

@dataclass(frozen=True, slots=True)
class MissingEvidenceItem:
    reason: str
    impact: str

@dataclass(frozen=True, slots=True)
class ExplanationClaim:
    statement: str
    level: EpistemicLevel
    confidence: ConfidenceBand
    evidence: tuple[EvidenceRef, ...]
    alternatives: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class Explanation:
    explanation_id: str
    outcome_level: EpistemicLevel
    confidence_band: ConfidenceBand
    claims: tuple[ExplanationClaim, ...]
    evidence_chips: tuple[EvidenceRef, ...]
    missing_evidence: tuple[MissingEvidenceItem, ...]
    applied_caps: tuple[str, ...]
```

---

## 2. Epistemic Policy Engine (`src/cortex_v1/presentation/epistemics.py`)

```python
@dataclass(frozen=True, slots=True)
class PolicyContext:
    coverage: RetentionCoverage
    has_correlation: bool
    has_recurrence: bool
    unresolved_evidence_count: int
    unobserved_capability_count: int

def apply_policy(candidate: Explanation, context: PolicyContext) -> Explanation:
    """Apply downgrade-only policy capping epistemic levels and confidence bands."""
```

---

## 3. Timeline & Correlation Contracts (`src/cortex_v1/core/timeline/contracts.py`, `src/cortex_v1/core/episodes/correlation.py`)

```python
@dataclass(frozen=True, slots=True)
class RetentionCoverage:
    earliest_retained_utc: datetime | None
    latest_retained_utc: datetime | None
    requested_from_utc: datetime
    requested_to_utc: datetime
    fully_covered: bool
    uncovered_reason: str | None

@dataclass(frozen=True, slots=True)
class RecurrenceAnswer:
    answer: Literal['yes', 'no_within_retention', 'unknown_insufficient_coverage']
    occurrence_count: int
    first_seen_utc: datetime | None
    last_seen_utc: datetime | None
    coverage: RetentionCoverage
```

---

## 4. Storage Contracts & Writer (`src/cortex_v1/core/storage/`)

```python
@dataclass(frozen=True, slots=True)
class ResolvedReference:
    kind: str
    identifier: str
    resolved: bool
    reason: ResolutionReason
    occurred_at_utc: datetime | None

class WriteUnit:
    """Atomic write transaction unit."""

class StorageWriter:
    def submit(self, unit: WriteUnit) -> SubmitOutcome: ...
```

---

## 5. Serialization, Sanitization & Time Formatting

```python
# src/cortex_v1/core/events/serialization.py
def canonical_json(value: object) -> str: ...

# src/cortex_v1/core/storage/timeformat.py
def format_utc(dt: datetime) -> str: ...  # Fixed 27-char "%Y-%m-%dT%H:%M:%S.%fZ"
def parse_utc(s: str) -> datetime: ...

# src/cortex_v1/presentation/sanitize.py
def sanitize_display(raw: str, *, max_cells: int = 240) -> str: ...
def quoted_data(raw: str) -> str: ...
```

---

## 6. Clock, Scheduling & Id Generators (`src/cortex_v1/core/clock.py`, `src/cortex_v1/core/events/ids.py`)

```python
class Clock(Protocol):
    def now_utc(self) -> datetime: ...
    def monotonic(self) -> float: ...

class SystemClock(Clock): ...
class FrozenClock(Clock): ...

def generate_id(prefix: str) -> str: ...
```

---

## 7. Self-Monitoring & Recursion Guard (`src/cortex_v1/core/selfmon/`)

```python
class RecursionGuard:
    """Thread-local recursion guard ensuring reasoning does not observe itself."""
    def enter_reasoning(self) -> None: ...
    def exit_reasoning(self) -> None: ...
    def is_in_reasoning(self) -> bool: ...
```

---

## 8. Loopback HTTP API & Client (`src/cortex_v1/api/`, `src/cortex_v1/client/`)

```python
# API Server & Router
class ApiServer:
    def start(self) -> None: ...
    def stop(self) -> None: ...

class ApiRouter:
    def dispatch(self, method: str, raw_path: str, headers: dict[str, str], body_bytes: bytes, conn: Any, now_utc: datetime | None = None) -> tuple[int, str, bytes]: ...

# API Client
class CortexClient:
    def health(self) -> dict[str, Any]: ...
    def system_summary(self, window_seconds: int = 300) -> dict[str, Any]: ...
    def timeline(self, from_utc: datetime | None = None, to_utc: datetime | None = None, limit: int = 50) -> dict[str, Any]: ...
```

---

## 9. TUI Components & View Models (`src/cortex_v1/tui/`)

```python
# App & Panels
class CortexApp(App[None]): ...
class AssessmentPanel(BasePanel): ...
class InsightsPanel(BasePanel): ...
class CommandPrompt(Widget): ...
class EvidenceModal(ModalScreen[None]): ...

# Grammar parser
def parse_palette_command(raw_text: str) -> ParsedCommand: ...
```
