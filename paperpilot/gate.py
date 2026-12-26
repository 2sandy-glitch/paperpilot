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


def _question(name: str, field: Field | None) -> str | None:
    """What to ask about a field, or None when it can be trusted."""
    label = name.replace("_", " ")
    if field is not None and field.other is not None:
        first = "nothing" if field.value in (None, "") else field.value
        return f"Two checks read the {label} differently: {first} and {field.other}. What is it?"
    if field is None or field.value in (None, ""):
        return f"I could not find the {label}. What is it?"
    if name == "due_date" and not _is_date(field.value):
        return f"I read the {label} as {field.value}. What is the full date?"
    if field.confidence < MIN_CONFIDENCE:
        return f"I read the {label} as {field.value}, but I am not sure. What is it?"
    return None


def decide(step: Step, paper: Paper, likely: float) -> Decision:
    if step.action not in SAFE_ACTIONS:
        doubts = [name.replace("_", " ") for name in ("amount", "due_date")
                  if _question(name, paper.get(name))]
        check = f". Check the {' and '.join(doubts)} on the paper first" if doubts else ""
        return Decision(Light.RED, f"Needs your tap{check}")
    for name in SAFE_ACTIONS[step.action]:
        if question := _question(name, paper.get(name)):
            return Decision(Light.AMBER, question, name)
    if likely < MIN_LIKELY:
        return Decision(Light.AMBER, "I am not sure this paper needs this. Should I do it?")
    return Decision(Light.GREEN, "Safe, and easy to undo")
