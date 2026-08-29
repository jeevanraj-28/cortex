"""Reasoning domain contracts, evidence package structures, and quality metrics (§F.1, §F.2, §F.3, §F.4).

TRUST: Inputs handled here represent frozen contracts between evidence collection and reasoning providers.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    pass

__all__ = [
    "PACKAGE_SCHEMA_VERSION",
    "ClaimLevel",
    "EvidenceBudgetExceeded",
    "EvidenceBundle",
    "EvidenceGap",
    "EvidenceIndexEntry",
    "EvidenceItem",
    "EvidenceKind",
    "EvidencePackage",
    "EvidenceState",
    "GapKind",
    "ModelStatus",
    "PackageQuality",
    "ProviderProbeResult",
    "ProviderRawResult",
    "QuestionKind",
    "RawEvidenceCandidate",
    "RawGapCandidate",
    "ReasoningClaim",
    "ReasoningIntegrity",
    "ReasoningProvider",
    "ReasoningRequest",
    "ReasoningResponse",
]

PACKAGE_SCHEMA_VERSION = "1.0.0"

_EV_ID_PATTERN = re.compile(r"^ev-\d{4}$")
_GAP_ID_PATTERN = re.compile(r"^gap-\d{4}$")


class EvidenceKind(str, Enum):
    OBSERVED_METRIC = "observed_metric"
    OBSERVED_PROCESS = "observed_process"
    EVENT = "event"
    DETECTION = "detection"
    EPISODE = "episode"
    CORRELATION = "correlation"
    RECURRENCE = "recurrence"
    CONTEXT = "context"
    CONTRARY = "contrary"


class GapKind(str, Enum):
    NOT_RETAINED = "not_retained"
    CAPABILITY_UNAVAILABLE = "capability_unavailable"
    CAPABILITY_NOT_SUPPORTED = "capability_not_supported"
    OBSERVATION_DEGRADED = "observation_degraded"
    OBSERVATION_TIMEOUT = "observation_timeout"
    WINDOW_TRUNCATED = "window_truncated"
    ITEM_BUDGET_TRUNCATED = "item_budget_truncated"
    NO_CONTRARY_EVIDENCE_FOUND = "no_contrary_evidence_found"
    UNRESOLVED_REFERENCE = "unresolved_reference"
    RECURRENCE_UNANSWERABLE = "recurrence_unanswerable"


class QuestionKind(str, Enum):
    WHY_SLOW_NOW = "why_slow_now"
    WHAT_CHANGED = "what_changed"
    WHAT_HAPPENED_AT = "what_happened_at"
    IS_THIS_RECURRING = "is_this_recurring"
    WHAT_IS_UNUSUAL = "what_is_unusual"
    WHAT_SHOULD_I_CHECK = "what_should_i_check"


class EvidenceState(str, Enum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"


class ClaimLevel(str, Enum):
    OBSERVED = "observed"
    CORRELATED = "correlated"
    HYPOTHESIS = "hypothesis"
    CONCLUSION = "conclusion"


class ModelStatus(str, Enum):
    AVAILABLE = "available"
    NOT_CONFIGURED = "not_configured"
    DISABLED = "disabled"
    UNREACHABLE = "unreachable"
    MODEL_MISSING = "model_missing"
    TIMED_OUT = "timed_out"
    VALIDATION_FAILED = "validation_failed"


class EvidenceBudgetExceeded(ValueError):
    """Raised when an evidence package exceeds the maximum character budget."""


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    evidence_id: str
    kind: EvidenceKind
    template_id: str
    slots: Mapping[str, str]
    occurred_at_utc: str | None
    source_refs: tuple[str, ...]
    resolution_ok: bool
    capability_status: str

    def __post_init__(self) -> None:
        if not _EV_ID_PATTERN.match(self.evidence_id):
            raise ValueError(f"evidence_id must match ^ev-\\d{{4}}$, got '{self.evidence_id}'")
        if len(self.source_refs) < 1:
            raise ValueError(f"EvidenceItem {self.evidence_id} must have >= 1 source reference")
        if self.occurred_at_utc is not None and len(self.occurred_at_utc) != 27:
            raise ValueError(f"occurred_at_utc must be 27 chars, got '{self.occurred_at_utc}'")


@dataclass(frozen=True, slots=True)
class EvidenceGap:
    gap_id: str
    gap_kind: GapKind
    subject: str
    template_id: str
    slots: Mapping[str, str]

    def __post_init__(self) -> None:
        if not _GAP_ID_PATTERN.match(self.gap_id):
            raise ValueError(f"gap_id must match ^gap-\\d{{4}}$, got '{self.gap_id}'")


@dataclass(frozen=True, slots=True)
class EvidenceIndexEntry:
    evidence_id: str
    store_kind: str
    store_id: str
    resolved: bool


@dataclass(frozen=True, slots=True)
class PackageQuality:
    item_count: int
    kind_count: int
    distinct_source_count: int
    max_correlation_score: int
    recurrence_seen_count: int | None
    unresolved_reference_count: int
    gap_count: int
    coverage_permille: int

    def __post_init__(self) -> None:
        if not (0 <= self.coverage_permille <= 1000):
            raise ValueError(f"coverage_permille must be 0..1000, got {self.coverage_permille}")
        if not (0 <= self.max_correlation_score <= 12):
            raise ValueError(f"max_correlation_score must be 0..12, got {self.max_correlation_score}")


@dataclass(frozen=True, slots=True)
class EvidencePackage:
    package_id: str
    package_schema_version: str
    question_kind: QuestionKind
    window_start_utc: str
    window_end_utc: str
    built_from_now_utc: str
    items: tuple[EvidenceItem, ...]
    contrary_items: tuple[EvidenceItem, ...]
    gaps: tuple[EvidenceGap, ...]
    index: tuple[EvidenceIndexEntry, ...]
    quality: PackageQuality
    allowed_vocabulary: tuple[str, ...]
    response_schema_fingerprint: str
    serialized_chars: int
    truncated_item_count: int
    truncated_char_count: int
    fingerprint: str

    def __post_init__(self) -> None:
        if len(self.gaps) < 1:
            raise ValueError("EvidencePackage must contain at least 1 gap (len(gaps) >= 1)")
        if len(self.window_start_utc) != 27:
            raise ValueError(f"window_start_utc must be 27 chars, got '{self.window_start_utc}'")
        if len(self.window_end_utc) != 27:
            raise ValueError(f"window_end_utc must be 27 chars, got '{self.window_end_utc}'")
        if len(self.built_from_now_utc) != 27:
            raise ValueError(f"built_from_now_utc must be 27 chars, got '{self.built_from_now_utc}'")
        if self.truncated_item_count < 0:
            raise ValueError(f"truncated_item_count must be >= 0, got {self.truncated_item_count}")

        # Check unique evidence IDs
        item_ids = [it.evidence_id for it in self.items] + [it.evidence_id for it in self.contrary_items]
        if len(item_ids) != len(set(item_ids)):
            raise ValueError(f"Duplicate evidence_id detected in items: {item_ids}")

        gap_ids = [g.gap_id for g in self.gaps]
        if len(gap_ids) != len(set(gap_ids)):
            raise ValueError(f"Duplicate gap_id detected in gaps: {gap_ids}")

        # Check index 1-to-1 mapping
        index_ids = {entry.evidence_id for entry in self.index}
        if len(index_ids) != len(self.index):
            raise ValueError("Duplicate evidence_id in index")

        item_id_set = set(item_ids)
        if index_ids != item_id_set:
            diff1 = item_id_set - index_ids
            diff2 = index_ids - item_id_set
            raise ValueError(
                f"Index mismatch: items without index {diff1}, index without items {diff2}"
            )


@dataclass(frozen=True, slots=True)
class RawEvidenceCandidate:
    kind: EvidenceKind
    template_id: str
    slots: Mapping[str, str]
    occurred_at_utc: str | None
    source_refs: tuple[str, ...]
    resolution_ok: bool
    capability_status: str
    store_kind: str
    store_id: str


@dataclass(frozen=True, slots=True)
class RawGapCandidate:
    gap_kind: GapKind
    subject: str
    template_id: str
    slots: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class EvidenceBundle:
    window_start_utc: str
    window_end_utc: str
    items: tuple[RawEvidenceCandidate, ...] = ()
    contrary_items: tuple[RawEvidenceCandidate, ...] = ()
    gaps: tuple[RawGapCandidate, ...] = ()
    max_correlation_score: int = 0
    recurrence_seen_count: int | None = None
    coverage_permille: int = 1000
    allowed_vocabulary: tuple[str, ...] = ()
    response_schema_fingerprint: str = ""


# ---------------------------------------------------------------------------
# §F.4 Reasoning contracts — provider protocol, request/response types
# ---------------------------------------------------------------------------

# Allowed ordinal confidence strings for claims. Float values are forbidden.
_ALLOWED_CONFIDENCE = frozenset({"none", "low", "medium", "high"})


@dataclass(frozen=True, slots=True)
class ReasoningClaim:
    """One claim made by the reasoning layer (model or NullReasoner).

    TRUST: `statement` is model-derived text — sanitized, length-capped, and language-linted
    before reaching this type. `evidence_ids` are package-local ordinals (ev-0001 …), never
    raw store ids. An adversarial `statement` cannot modify system state; it is rendered as
    quoted prose only.

    Fields:
        level: the ClaimLevel of this claim (never CONCLUSION in NullReasoner output).
        confidence: ordinal string — "none" | "low" | "medium" | "high". Never a float.
        statement: model-authored prose, sanitized and length-capped (max 600 chars).
        evidence_ids: package-local ordinal ids (ev-NNNN); length >= 1.
    """

    level: ClaimLevel
    confidence: str                   # "none" | "low" | "medium" | "high" — never a float
    statement: str
    evidence_ids: tuple[str, ...]     # package-local ordinals, len >= 1

    def __post_init__(self) -> None:
        if not isinstance(self.confidence, str) or self.confidence not in _ALLOWED_CONFIDENCE:
            raise ValueError(
                f"confidence must be one of {sorted(_ALLOWED_CONFIDENCE)}, "
                f"got {self.confidence!r}. Float confidence values are forbidden."
            )
        if len(self.evidence_ids) < 1:
            raise ValueError(
                "evidence_ids must contain at least one package-local ordinal id (ev-NNNN)."
            )


@dataclass(frozen=True, slots=True)
class ReasoningIntegrity:
    """Counts of every drop, downgrade, and cap applied by the four-layer grounding pipeline.

    Every field is a non-negative integer (or bool for retry_used). A value of 0 means
    'nothing of this kind was applied', not 'this was not checked'.
    """

    dropped_unknown_evidence_id: int     # claims citing ids absent from package index
    dropped_no_surviving_reference: int  # claims with zero real refs after unknown-id drops
    dropped_language_violation: int      # claims failing the §H language lint
    downgraded_no_reference: int         # conclusions downgraded to hypothesis: no refs
    downgraded_causal_unsupported: int   # conclusions failing the §F.7 causal gate
    downgraded_by_policy: int            # claims downgraded by apply_policy
    truncated_strings: int               # strings capped by the length limit
    retry_used: bool                     # True if the provider retry was consumed
    cap_ids: tuple[str, ...]             # e.g. ("CAP_CAUSAL_UNSUPPORTED",)


@dataclass(frozen=True, slots=True)
class ReasoningResponse:
    """The final, grounded, policy-capped output of a reasoning request.

    TRUST: `claims` are Cortex-internal frozen dataclasses built after full grounding.
    `package_index` is Cortex-internal and was never exposed to the model.
    All model-derived strings (claim statements) have been sanitized and length-capped
    before construction. An adversarial statement cannot reference a store id (those
    are hidden behind package-local ordinals) and cannot trigger code execution.

    Fields with non-obvious bounds/invariants:
        provider_id, provider_version, prompt_version, schema_version: must be non-empty.
        claims: all cited evidence_ids must be keys in package_index.
        conclusion: if present, its evidence_ids must also be in package_index.
        integrity: the exact counts of every grounding operation performed.
        package_index: maps ev-NNNN ordinals → real store ids. NOT shown to users.
    """

    request_id: str
    package_fingerprint: str
    provider_id: str
    provider_version: str
    prompt_version: str
    schema_version: str
    model_status: ModelStatus
    model_name: str | None
    model_digest: str | None
    evidence_state: EvidenceState
    claims: tuple[ReasoningClaim, ...]
    conclusion: ReasoningClaim | None
    missing_evidence: tuple[str, ...]           # template ids from package gaps
    recommended_investigations: tuple[str, ...]
    integrity: ReasoningIntegrity
    elapsed_ms: int
    package_index: Mapping[str, str]            # ev-NNNN → store_id; internal only

    def __post_init__(self) -> None:
        if not self.provider_id:
            raise ValueError("provider_id must be a non-empty string.")
        if not self.provider_version:
            raise ValueError("provider_version must be a non-empty string.")
        if not self.prompt_version:
            raise ValueError("prompt_version must be a non-empty string.")
        if not self.schema_version:
            raise ValueError("schema_version must be a non-empty string.")

        # Validate all cited evidence ids exist in the package index
        for claim in self.claims:
            for ev_id in claim.evidence_ids:
                if ev_id not in self.package_index:
                    raise ValueError(
                        f"Claim cites evidence id {ev_id!r} which is not in package_index. "
                        "This indicates a hallucinated citation — drop the claim before building "
                        "ReasoningResponse."
                    )
        if self.conclusion is not None:
            for ev_id in self.conclusion.evidence_ids:
                if ev_id not in self.package_index:
                    raise ValueError(
                        f"Conclusion cites evidence id {ev_id!r} which is not in package_index. "
                        "This indicates a hallucinated citation."
                    )


@dataclass(frozen=True, slots=True)
class ReasoningRequest:
    """A single, bounded reasoning request carrying the evidence package.

    TRUST: All fields are Cortex-internal. The package was built from the evidence store
    by Cortex itself; no user-supplied or model-supplied data enters here.

    Fields:
        request_id: a unique id for this request (ev.g. sequential or uuid5).
        question_kind: one of the six closed QuestionKind values.
        package: the evidence package built by build_evidence_package().
    """

    request_id: str
    question_kind: QuestionKind
    package: EvidencePackage


@dataclass(frozen=True, slots=True)
class ProviderProbeResult:
    """Result of probing a provider for availability and model identity.

    TRUST: `detail` must be a template id (Cortex-internal), never a raw server string.
    An adversarial server could return arbitrary strings in its JSON response;
    the provider implementation must map those to a known template id before
    constructing this object.

    Fields:
        status: the availability status of the provider.
        provider_id: non-empty string identifying the provider implementation.
        provider_version: non-empty string identifying the provider software version.
        model_name: the model name as reported by the server, or None if unavailable.
        model_digest: the model digest as reported by the server, or None if unavailable.
        detail: a Cortex-internal template id describing the probe outcome.
    """

    status: ModelStatus
    provider_id: str
    provider_version: str
    model_name: str | None
    model_digest: str | None
    detail: str                       # a template id, never a raw server string


@dataclass(frozen=True, slots=True)
class ProviderRawResult:
    """Raw result of a single inference call before any parsing or grounding.

    TRUST: `raw_text` is completely untrusted — it originated from a separate process
    running a language model. It must be passed through the strict parser (§F.5) before
    any field is read. An adversarial server could return arbitrary bytes here.
    The adversary's worst achievable outcome is a parse rejection (typed, named, counted)
    or a fully-grounded response citing only real evidence ids.

    Fields:
        status: the outcome status. `raw_text` is None unless status is AVAILABLE.
        raw_text: the raw bytes from the model server, as a str. None if status != AVAILABLE.
        elapsed_ms: wall-clock duration of the inference call in milliseconds.
        truncated: True if the 256 KiB read cap was hit.
    """

    status: ModelStatus
    raw_text: str | None              # None unless status is AVAILABLE
    elapsed_ms: int
    truncated: bool

    def __post_init__(self) -> None:
        if self.status != ModelStatus.AVAILABLE and self.raw_text is not None:
            raise ValueError(
                f"raw_text must be None when status is {self.status.value!r}, "
                f"but got a non-None string. A non-AVAILABLE status means the model "
                "did not produce usable output and no raw text should be stored."
            )


class ReasoningProvider(Protocol):
    """Protocol for all reasoning providers (NullReasoner, OllamaProvider, RecordedProvider).

    TRUST: Implementations of this protocol receive model output as untrusted bytes.
    The `infer()` method must return a ProviderRawResult; parsing happens outside this protocol.

    All implementations must:
    - Be constructable without I/O (construction is not a probe).
    - Return a typed ProviderRawResult from `infer()`, never raise.
    - Map every possible failure mode to a named ModelStatus.
    """

    provider_id: str
    provider_version: str

    def probe(self) -> ProviderProbeResult:
        """Probe the provider for availability and model identity."""
        ...

    def infer(
        self,
        prompt: Any,
        *,
        schema: Mapping[str, object],
        deadline_monotonic: float,
    ) -> ProviderRawResult:
        """Execute single inference with monotonic deadline."""
        ...

    def reason(
        self,
        request: ReasoningRequest,
        *,
        clock: object,  # Clock protocol — avoid circular import
    ) -> ReasoningResponse:
        """Perform reasoning and return a fully grounded ReasoningResponse."""
        ...

