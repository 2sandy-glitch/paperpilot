"""Decide whether a step may run, needs a question, or must wait for a tap.

These rules are plain Python on purpose. They look only at the kind of action and at how
well its fields were read, never at text written by a model or found inside a paper.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from paperpilot.planner import Step
from paperpilot.reader import Paper

MIN_CONFIDENCE = 0.85

# Safe, undoable actions and the fields each one relies on. Anything else is red.
SAFE_ACTIONS = {
    "reminder": ("due_date",),
    "reply_draft": ("sender", "request"),
    "form_fill": ("recipient", "request"),
}


class Light(Enum):
    GREEN = "green"
    AMBER = "amber"
    RED = "red"


@dataclass(frozen=True)
class Decision:
    light: Light
    reason: str
    field: str | None = None  # the field an amber question is about


def _is_date(value: object) -> bool:
    try:
        date.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def decide(step: Step, paper: Paper) -> Decision:
    if step.action not in SAFE_ACTIONS:
        return Decision(Light.RED, "Needs your tap: this cannot be undone")
    for name in SAFE_ACTIONS[step.action]:
        field, label = paper.get(name), name.replace("_", " ")
        if field is None or field.value in (None, ""):
            return Decision(Light.AMBER, f"I could not find the {label}. What is it?", name)
        if name == "due_date" and not _is_date(field.value):
            return Decision(Light.AMBER, f"Is the {label} {field.value}?", name)
        if field.confidence < MIN_CONFIDENCE:
            return Decision(Light.AMBER, f"Is the {label} {field.value}?", name)
    return Decision(Light.GREEN, "Safe, and easy to undo")
