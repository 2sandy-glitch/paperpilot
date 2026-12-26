"""Decide whether a step may run, needs a question, or must wait for a tap.

These rules are plain Python on purpose. Models only supply numbers: how well a field was read,
and how likely it is that a step is needed. No number and no text can turn a red step green.
"""

from dataclasses import dataclass
from datetime import date
from enum import Enum

from paperpilot.planner import Step
from paperpilot.reader import Field, Paper

MIN_CONFIDENCE = 0.85
MIN_LIKELY = 0.8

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
    field: str | None = None  # the field an amber question is about, if it is about one


def _is_date(value: object) -> bool:
    try:
        date.fromisoformat(str(value))
    except ValueError:
        return False
    return True


def _doubt(name: str, field: Field | None) -> str | None:
    """What is wrong with a field, or None when it can be trusted."""
    label = name.replace("_", " ")
    if field is not None and field.other is not None:
        first = "nothing" if field.value in (None, "") else field.value
        return f"Two checks read the {label} differently: {first} and {field.other}."
    if field is None or field.value in (None, ""):
        return f"I could not find the {label}."
    if name == "due_date" and not _is_date(field.value):
        return f"I read the {label} as {field.value}, which is not a full date."
    if field.confidence < MIN_CONFIDENCE:
        return f"I read the {label} as {field.value}, but I am not sure."
    return None


def decide(step: Step, paper: Paper, likely: float) -> Decision:
    if step.action not in SAFE_ACTIONS:
        doubts = [doubt for name in ("amount", "due_date") if (doubt := _doubt(name, paper.get(name)))]
        return Decision(Light.RED, " ".join([*doubts, "Check it on the paper before you approve."]))
    for name in SAFE_ACTIONS[step.action]:
        if doubt := _doubt(name, paper.get(name)):
            return Decision(Light.AMBER, f"{doubt} What is it?", name)
    if likely < MIN_LIKELY:
        return Decision(Light.AMBER, "I am not sure this paper needs this. Should I do it?")
    return Decision(Light.GREEN, "Safe, and easy to undo")
