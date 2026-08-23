# ADR-025: Untrusted String Rendering and Display Sanitization

## Status
Accepted

## Context
Cortex ingests strings from untrusted external sources: process image names, process command lines, window titles, network endpoints, file paths, and environment variables. If rendered directly in a terminal or TUI without sanitization, malicious or malformed strings can corrupt the terminal state, inject ANSI escape sequences, exploit Rich/Textual markup tags, cause bi-directional text inversion, or execute formula injection in exported CSVs.

## Decision
All strings originating outside Cortex must pass through `sanitize_display(text: str, max_cells: int = 80) -> str` before being presented in CLI, TUI, or API payloads:

### Sanitization Pipeline:
1. **Type Assertion**: Reject non-string inputs with `TypeError`.
2. **Unicode Normalization**: Apply NFC normalization (`unicodedata.normalize("NFC", text)`).
3. **Control Character Stripping**: Strip all C0/C1 control characters except None (no tabs, no newlines survive).
4. **ANSI Sequence Stripping**: Remove all ANSI CSI and OSC escape sequences.
5. **Markup Escaping**: Escape Rich/Textual markup brackets (`[` -> `\[`).
6. **Bi-directional & Private-Use Stripping**: Remove unassigned, private-use, and bidi override characters (U+202A..U+202E, U+2066..U+2069).
7. **Whitespace Collapse**: Collapse consecutive whitespace characters into a single space.
8. **Display-Width Truncation**: Truncate based on terminal cell display width (East Asian wide characters count as 2 cells), appending an ellipsis (`…`) if truncated.
9. **Unprintable Fallback**: If the sanitized output is empty, return the placeholder from template `P_UNPRINTABLE`.
10. **CSV Formula Escaping**: In export routines, prefix strings starting with `=`, `+`, `-`, `@`, `\t`, `\r` with a single quote (`'`).

## Rejected Alternatives & Reasons for Rejection
1. **Raw String Pass-Through**:
   - Rejected: A process named `[red]evil[/]` would corrupt terminal markup, and ANSI cursor reset sequences (`\x1b[2J`) would clear the operator's screen.
2. **Simple Length-Based Truncation (`text[:80]`)**:
   - Rejected: Fails to account for wide CJK characters (2 cells) and combining characters, leading to misaligned tables and border clipping.

## Consequences
- **Positive**: Terminal layout stability, protection against terminal escape injection and spreadsheet formula execution.
- **Negative**: String processing overhead on rendering paths (mitigated by bounded table page sizes $\le 500$).
