"""Cortex Phase 2 — Detection engine package.

Contains detection contracts, event window, deterministic detection engine,
detection rules, and alert-storm suppression.

Package structure (populated in P2.4–P2.6):
  contracts.py   — Severity, Confidence, EvidenceRef, Detection dataclasses
  window.py      — EventWindow bounded by age and count
  engine.py      — DetectionEngine running detectors in registered order
  suppression.py — Alert-storm suppression preserving recurrence counts
  rules/         — The six deterministic detection rules
"""
from __future__ import annotations

__all__: list[str] = []
