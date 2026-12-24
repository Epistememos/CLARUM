"""What a rulebook must pass before it can be deployed."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..rulebook import analysis, compiler
from ..rulebook.ir import Workflow


@dataclass(frozen=True)
class Checks:
    """The checks, kept apart so that callers never have to read a sentence to know which one failed."""

    error: str = ""  # nothing to deploy, or code that does not compile: the other checks did not run
    blocking: list[dict] = field(default_factory=list)  # open items of the checklist
    tests: int = 0  # approved regression tests
    failing: list[str] = field(default_factory=list)  # those whose result is no longer the approved one

    @property
    def failing_text(self) -> str:
        if not self.failing:
            return ""
        return f"{len(self.failing)} of {self.tests} regression tests fail: " + ", ".join(self.failing[:3])

    @property
    def problems(self) -> list[str]:
        """What stops the deploy, in words (empty: it can go live)."""
        if self.error:
            return [self.error]
        out = []
        if self.blocking:
            out.append(f"{len(self.blocking)} blocking item{'s' if len(self.blocking) > 1 else ''} in the checklist")
        if not self.tests:
            out.append("no approved regression tests: run and approve a test round first")
        elif self.failing:
            out.append(self.failing_text)
        return out


def failing_tests(wf: Workflow, module) -> list[str]:
    """Run the approved regression tests; describe those that fail."""
    failed = []
    for t in wf.tests:
        result = compiler.run_case(module, t.record, t.judgment_values)
        got = f"error: {result['reason']}" if result["status"] == "error" else result["outcome"]
        if got != t.expected_outcome:
            failed.append(f"{t.name} (expected {t.expected_outcome}, got {got})")
    return failed


def run_checks(wf: Workflow) -> Checks:
    """Everything is run again here, with today's checks: the checklist saved with a workflow can predate one."""
    blocking = [i.to_dict() for i in analysis.blocking(analysis.analyze(wf)[0])]
    if not wf.decisions:
        return Checks(error="the rulebook has no decision yet", blocking=blocking, tests=len(wf.tests))
    try:
        module = compiler.load(compiler.compile_workflow(wf))
    except Exception as e:
        return Checks(error=f"the code does not compile: {e}", blocking=blocking, tests=len(wf.tests))
    return Checks(blocking=blocking, tests=len(wf.tests), failing=failing_tests(wf, module))
