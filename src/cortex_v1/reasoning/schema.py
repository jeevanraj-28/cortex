"""JSON schema definitions for structured reasoning output (§F.5.1).

TRUST: Schema constants are fully trusted; defines strict boundary for model responses.
"""
from __future__ import annotations

import hashlib
from typing import Any

from cortex_v1.core.events.serialization import canonical_json

__all__ = [
    "RESPONSE_JSON_SCHEMA",
    "SCHEMA_VERSION",
    "schema_fingerprint",
]

SCHEMA_VERSION: str = "1.0.0"

RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "CortexReasoningResponse",
    "type": "object",
    "additionalProperties": False,
    "required": [
        "evidenceState",
        "observedFacts",
        "correlations",
        "hypotheses",
        "conclusion",
        "missingEvidence",
        "recommendedInvestigations",
    ],
    "properties": {
        "evidenceState": {
            "type": "string",
            "enum": ["sufficient", "partial", "insufficient"],
        },
        "observedFacts": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["statement", "evidenceIds"],
                "properties": {
                    "statement": {
                        "type": "string",
                        "maxLength": 600,
                    },
                    "evidenceIds": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 8,
                        "items": {
                            "type": "string",
                            "maxLength": 200,
                        },
                    },
                },
            },
        },
        "correlations": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["statement", "evidenceIds", "confidence"],
                "properties": {
                    "statement": {
                        "type": "string",
                        "maxLength": 600,
                    },
                    "evidenceIds": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 8,
                        "items": {
                            "type": "string",
                            "maxLength": 200,
                        },
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                    },
                },
            },
        },
        "hypotheses": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "statement",
                    "evidenceIds",
                    "confidence",
                    "discriminatingObservation",
                ],
                "properties": {
                    "statement": {
                        "type": "string",
                        "maxLength": 600,
                    },
                    "evidenceIds": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 8,
                        "items": {
                            "type": "string",
                            "maxLength": 200,
                        },
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                    },
                    "discriminatingObservation": {
                        "type": "string",
                        "maxLength": 200,
                    },
                },
            },
        },
        "conclusion": {
            "type": ["object", "null"],
            "additionalProperties": False,
            "required": ["statement", "evidenceIds", "confidence"],
            "properties": {
                "statement": {
                    "type": "string",
                    "maxLength": 600,
                },
                "evidenceIds": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 8,
                    "items": {
                        "type": "string",
                        "maxLength": 200,
                    },
                },
                "confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                },
            },
        },
        "missingEvidence": {
            "type": "array",
            "maxItems": 10,
            "items": {
                "type": "string",
                "maxLength": 200,
            },
        },
        "recommendedInvestigations": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "string",
                "maxLength": 200,
            },
        },
    },
}


def schema_fingerprint() -> str:
    """Compute sha256 hex digest of the canonical JSON representation of the schema."""
    canonical = canonical_json(RESPONSE_JSON_SCHEMA)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
