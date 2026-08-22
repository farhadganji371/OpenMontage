"""Boiler Academy Learning Hub — local browser-capture layer.

Creates clean, authoritative SOURCE FOOTAGE of the real Learning Hub as a
normal member sees it, using the owner's dedicated demo account through a
locally-saved Playwright/Chromium profile. It never stores credentials, never
performs state-changing actions by default, and hands finished MP4 captures to
the existing OpenMontage Hybrid production path by absolute path + SHA-256.

Modules (clear separation of concerns):

    config    — tracked defaults + gitignored local override (the real URL)
    session   — authenticated Chromium profile outside Git; owner logs in manually
    policy    — read-only policy, click guard, state-change blocking
    privacy   — PII heuristics (masked findings only), classifications
    journeys  — journey library parsing/validation
    driver    — Playwright navigation wrapper (clean window, recording)
    recorder  — WebM -> MP4 1920x1080/30fps transcode, probe, SHA-256
    manifest  — capture-run manifest + staleness
    inspector — member-perspective inspection and classification
    capture   — journey runner (evidence, screenshots, videos, resume)
    handoff   — OpenMontage Hybrid handoff record + command
    cli       — owner commands (login / session / inspect / list / capture / handoff / doctor)
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
