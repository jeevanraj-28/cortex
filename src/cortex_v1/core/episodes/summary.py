"""Episode summary generation — pure string templating, zero causal vocabulary.

All summaries describe what was observed, never why or who is to blame.
See §H for the forbidden vocabulary list and §F.11.5 for the shape contract.

Forbidden words (enforced by test, not by this module):
  caused, causing, because, due to, root cause, responsible for, led to,
  resulted in, malware, malicious, virus, trojan, attack, attacker, hacker,
  intrusion, breach, exfiltrat, definitely, certainly, proves, proven,
  guaranteed, obviously, clearly indicates
"""
from __future__ import annotations

__all__ = ["generate_summary", "format_duration"]


def format_duration(total_seconds: float) -> str:
    """Format a duration as a human-readable string.

    Examples: '0s', '45s', '3m20s', '1h2m', '25h10m'.
    Unit: seconds (input). Range: [0.0, ∞).
    """
    secs = int(total_seconds)
    if secs < 60:
        return f"{secs}s"
    minutes, secs = divmod(secs, 60)
    if minutes < 60:
        return f"{minutes}m{secs}s" if secs else f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes}m" if minutes else f"{hours}h"


def generate_summary(
    *,
    primary_display: str,
    event_count: int,
    duration_seconds: float,
    detection_count: int,
    observed_effects: tuple[str, ...],
) -> str:
    """Generate a deterministic, template-based episode summary.

    The summary describes only co-occurrence relationships — never causation.
    Maximum length: 200 characters. Inputs are clamped/truncated to fit.

    Args:
        primary_display: Display name of the primary actor (e.g. 'chrome.exe').
            None-safe: 'unknown' is substituted when the value is empty.
        event_count: Total number of events in the episode. Unit: count. Range: [0, ∞).
        duration_seconds: Wall time from open to last activity. Unit: seconds. Range: [0.0, ∞).
        detection_count: Number of detections co-occurring with this episode. Unit: count. Range: [0, ∞).
        observed_effects: Short descriptive tags, e.g. ('cpu activity', 'network activity').
            Values must not contain forbidden §H vocabulary — enforced by caller/test.

    Returns:
        A non-empty string no longer than 200 characters.
    """
    display = (primary_display or "unknown").strip()
    # Truncate display name to 40 chars to leave room for the rest
    if len(display) > 40:
        display = display[:37] + "..."

    duration_str = format_duration(duration_seconds)

    event_word = "event" if event_count == 1 else "events"
    detection_part = f"; {detection_count} detection{'s' if detection_count != 1 else ''}" if detection_count > 0 else ""

    if observed_effects:
        effects_str = " and ".join(observed_effects[:3])  # cap at 3 to stay short
        effects_part = f"; {effects_str} co-occurred"
    else:
        effects_part = ""

    summary = (
        f"{display}: {event_count} {event_word} over {duration_str}{detection_part}{effects_part}"
    )

    # Hard truncate to 200 if still too long (defensive)
    if len(summary) > 200:
        summary = summary[:197] + "..."

    return summary
