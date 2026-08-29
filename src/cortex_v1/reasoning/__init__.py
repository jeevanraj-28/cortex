"""Reasoning package for Cortex Phase 5.

TRUST: Untrusted and model-derived inputs are parsed, grounded, and policy-capped before presentation.
"""
from __future__ import annotations

from cortex_v1.reasoning.claims import (
    FORBIDDEN_LANGUAGE_PATTERNS,
    GroundedResponse,
    check_language_violations,
    validate_claims,
)
from cortex_v1.reasoning.contracts import (
    PACKAGE_SCHEMA_VERSION,
    ClaimLevel,
    EvidenceBudgetExceeded,
    EvidenceBundle,
    EvidenceGap,
    EvidenceIndexEntry,
    EvidenceItem,
    EvidenceKind,
    EvidencePackage,
    EvidenceState,
    GapKind,
    ModelStatus,
    PackageQuality,
    ProviderProbeResult,
    ProviderRawResult,
    QuestionKind,
    RawEvidenceCandidate,
    RawGapCandidate,
    ReasoningClaim,
    ReasoningIntegrity,
    ReasoningProvider,
    ReasoningRequest,
    ReasoningResponse,
)
from cortex_v1.reasoning.evidence import build_evidence_package
from cortex_v1.reasoning.parser import (
    RETRY_FEEDBACK_TEMPLATE,
    ParsedConclusion,
    ParsedCorrelation,
    ParsedFact,
    ParsedHypothesis,
    ParsedResponse,
    ParseOutcome,
    ParseRejection,
    ParseRejectionReason,
    parse_response,
    render_retry_feedback,
)
from cortex_v1.reasoning.prompt import (
    OUTPUT_RULES,
    PROMPT_VERSION,
    SYSTEM_INSTRUCTION,
    RenderedPrompt,
    SanitizeStats,
    fence_delimiter,
    render_prompt,
    sanitize_for_prompt,
)
from cortex_v1.reasoning.providers.null import NullReasoner
from cortex_v1.reasoning.providers.ollama import OllamaProvider
from cortex_v1.reasoning.providers.recorded import RecordedProvider
from cortex_v1.reasoning.schema import (
    RESPONSE_JSON_SCHEMA,
    SCHEMA_VERSION,
    schema_fingerprint,
)
from cortex_v1.reasoning.worker import ReasoningWorker, SubmitResult

__all__ = [
    "FORBIDDEN_LANGUAGE_PATTERNS",
    "GroundedResponse",
    "OUTPUT_RULES",
    "OllamaProvider",
    "PACKAGE_SCHEMA_VERSION",
    "PROMPT_VERSION",
    "RESPONSE_JSON_SCHEMA",
    "RETRY_FEEDBACK_TEMPLATE",
    "ReasoningWorker",
    "RecordedProvider",
    "RenderedPrompt",
    "SCHEMA_VERSION",
    "SYSTEM_INSTRUCTION",
    "SanitizeStats",
    "SubmitResult",
    "check_language_violations",
    "fence_delimiter",
    "render_prompt",
    "sanitize_for_prompt",
    "validate_claims",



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
    "NullReasoner",
    "PackageQuality",
    "ParseOutcome",
    "ParseRejection",
    "ParseRejectionReason",
    "ParsedConclusion",
    "ParsedCorrelation",
    "ParsedFact",
    "ParsedHypothesis",
    "ParsedResponse",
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
    "build_evidence_package",
    "parse_response",
    "render_retry_feedback",
    "schema_fingerprint",
]


