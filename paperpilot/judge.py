"""Ask Sarvam Prism how likely it is that the paper really needs each step."""

from typing import Any

from paperpilot.planner import Step, as_text
from paperpilot.reader import Paper

MODEL = "sarvam-prism"

QUESTIONS = {
    "reminder": "Does this paper give a last date that the recipient must act by?",
    "reply_draft": "Does this paper ask the recipient to write back?",
    "form_fill": "Is this paper a form that the recipient must fill in?",
    "payment": "Does this paper ask the recipient to pay money?",
}


def how_likely(client: Any, paper: Paper, steps: list[Step]) -> dict[str, float]:
    """The probability, from 0 to 1, that each step is needed."""
    if not steps:
        return {}
    response = client.decisions.create(
        model=MODEL, state=as_text(paper),
        questions={step.action: {"type": "noul", "instructions": QUESTIONS[step.action]}
                   for step in steps})
    return {step.action: float(response.answers[step.action].noul) for step in steps}
