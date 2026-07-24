"""Validators: deterministic hard gates run before export. No LLM."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Finding:
    validator: str        # "fact-safe" | "brand-safe" | "technical"
    ok: bool
    reason: str = ""


@dataclass
class Report:
    findings: list[Finding]

    @property
    def passed(self) -> bool:
        return all(f.ok for f in self.findings)

    def failures(self) -> list[Finding]:
        return [f for f in self.findings if not f.ok]
