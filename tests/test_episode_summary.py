"""Tests for P3.6 — Episode summary generation.

Summary must be: deterministic, within 200 chars, and free of forbidden vocabulary.
"""
from __future__ import annotations

from cortex_v1.core.episodes.summary import generate_summary

FORBIDDEN_WORDS = [
    "caused", "causing", "because", "due to", "root cause",
    "responsible for", "led to", "resulted in",
    "malware", "malicious", "virus", "trojan",
    "attack", "attacker", "hacker", "intrusion", "breach", "exfiltrat",
    "definitely", "certainly", "proves", "proven", "guaranteed",
    "obviously", "clearly indicates",
]


def test_summary_is_deterministic_and_within_200_chars() -> None:
    """Same inputs always produce the same summary string, never longer than 200 chars."""
    s1 = generate_summary(
        primary_display="app.exe",
        event_count=14,
        duration_seconds=200.0,
        detection_count=2,
        observed_effects=("cpu activity", "network activity"),
    )
    s2 = generate_summary(
        primary_display="app.exe",
        event_count=14,
        duration_seconds=200.0,
        detection_count=2,
        observed_effects=("cpu activity", "network activity"),
    )
    assert s1 == s2
    assert len(s1) <= 200
    assert len(s1) > 0


def test_summary_and_observed_effects_contain_no_forbidden_vocabulary() -> None:
    """Generated summary must not contain any §H forbidden causal/security vocabulary."""
    summary = generate_summary(
        primary_display="chrome.exe",
        event_count=14,
        duration_seconds=200.0,
        detection_count=2,
        observed_effects=("cpu activity", "network activity"),
    )
    lower = summary.lower()
    for word in FORBIDDEN_WORDS:
        assert word.lower() not in lower, f"Forbidden word '{word}' found in summary: {summary!r}"


def test_summary_with_no_detections_and_single_effect() -> None:
    """Summary still renders correctly with minimal observed effects."""
    s = generate_summary(
        primary_display="svchost.exe",
        event_count=3,
        duration_seconds=10.0,
        detection_count=0,
        observed_effects=("disk activity",),
    )
    assert len(s) <= 200
    assert "svchost.exe" in s


def test_summary_with_no_effects_renders_gracefully() -> None:
    """Summary with empty observed_effects must not crash or produce empty string."""
    s = generate_summary(
        primary_display="unknown",
        event_count=1,
        duration_seconds=0.0,
        detection_count=0,
        observed_effects=(),
    )
    assert isinstance(s, str)
    assert len(s) > 0
    assert len(s) <= 200


def test_summary_truncates_long_display_name_gracefully() -> None:
    """Very long display names must not push summary over 200 chars."""
    long_name = "a" * 100
    s = generate_summary(
        primary_display=long_name,
        event_count=5,
        duration_seconds=30.0,
        detection_count=1,
        observed_effects=("cpu activity",),
    )
    assert len(s) <= 200
