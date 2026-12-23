"""Per-turn, request-scoped metrics. Never collect model reasoning or provider bodies."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from time import monotonic


@dataclass
class Run:
    unresolved: int
    started: float = field(default_factory=monotonic)
    calls: list[dict] = field(default_factory=list)
    outcome: dict = field(default_factory=dict)

    @property
    def effort(self):
        return "max" if self.unresolved >= 2 else "default"

    def record(self):
        return {
            **self.outcome,
            "unresolved": self.unresolved,
            "effort": self.effort if self.calls else None,
            "calls": self.calls,
            "elapsed_ms": round((monotonic() - self.started) * 1000),
        }


current: ContextVar[Run | None] = ContextVar("teaching_run", default=None)


def update(**fields):
    run = current.get()
    if run is not None:
        run.outcome.update(fields)


def usage(data):
    if not isinstance(data, dict):
        return {}
    result = {}
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        if type(data.get(k)) is int:
            result[k] = data[k]
    details = data.get("completion_tokens_details")
    if isinstance(details, dict) and type(details.get("reasoning_tokens")) is int:
        result["reasoning_tokens"] = details["reasoning_tokens"]
    return result
