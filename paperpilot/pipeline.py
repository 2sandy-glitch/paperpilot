"""From a photo to judged steps."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from paperpilot.checker import IMAGE_TYPES, compare, second_look
from paperpilot.judge import how_likely
from paperpilot.planner import Step, plan_steps
from paperpilot.reader import Paper, read_paper


@dataclass(frozen=True)
class Plan:
    paper: Paper
    steps: list[Step]
    likely: dict[str, float]
    checked: bool  # False for a PDF: the second model reads photos only


def make_plan(client: Any, path: Path, language: str | None = None) -> Plan:
    paper = read_paper(client, path, language)
    checked = path.suffix.lower() in IMAGE_TYPES
    if checked:
        paper = compare(paper, second_look(client, path))
    steps = plan_steps(client, paper)
    return Plan(paper, steps, how_likely(client, paper, steps), checked)
