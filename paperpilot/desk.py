"""Carry out steps, keep what is waiting for the user, and log everything.

Green steps run at once and can be undone. Amber steps wait for an answer. Red steps wait for a
tap, and even then no money moves: the payment details are only shown to the user.
"""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from paperpilot.gate import Light, decide
from paperpilot.planner import Step
from paperpilot.reader import Field, Paper

DONE, ASKING, NEEDS_TAP = "done", "asking", "needs_tap"
APPROVED, DECLINED, UNDONE = "approved", "declined", "undone"

TABLES = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, action TEXT NOT NULL, title TEXT NOT NULL, state TEXT NOT NULL,
    reason TEXT NOT NULL, field TEXT, output TEXT, paper TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS log (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
    at TEXT NOT NULL, event TEXT NOT NULL, reason TEXT NOT NULL
);
"""


class NotAllowed(RuntimeError):
    """The task is not in a state that allows this."""


@dataclass(frozen=True)
class Task:
    id: int
    action: str
    title: str
    state: str
    reason: str
    field: str | None
    output: dict[str, Any] | None


class Desk:
    def __init__(self, path: str, write_reply: Callable[[Paper], str]):
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(TABLES)
        self._write_reply = write_reply

    def add(self, step: Step, paper: Paper) -> Task:
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO tasks (action, title, state, reason, paper) VALUES (?, ?, '', '', '')",
                (step.action, step.title))
            return self._settle(cursor.lastrowid, step, paper)

    def answer(self, task_id: int, value: Any) -> Task:
        """Use the user's answer to an amber question, then apply the rules again."""
        with self._db:
            row = self._expect(task_id, ASKING)
            paper = {name: Field(**field) for name, field in json.loads(row["paper"]).items()}
            paper[row["field"]] = Field(value, 1.0)
            self._note(task_id, "answered", f"You gave the {row['field'].replace('_', ' ')}")
            return self._settle(task_id, Step(row["action"], row["title"]), paper)

    def approve(self, task_id: int) -> Task:
        with self._db:
            self._expect(task_id, NEEDS_TAP)
            return self._move(task_id, APPROVED, "You tapped to approve")

    def decline(self, task_id: int) -> Task:
        with self._db:
            self._expect(task_id, ASKING, NEEDS_TAP)
            return self._move(task_id, DECLINED, "You said no")

    def undo(self, task_id: int) -> Task:
        with self._db:
            self._expect(task_id, DONE)
            self._db.execute("UPDATE tasks SET output = NULL WHERE id = ?", (task_id,))
            return self._move(task_id, UNDONE, "You undid this")

    def tasks(self) -> list[Task]:
        return [self._task(row) for row in self._db.execute("SELECT * FROM tasks ORDER BY id")]

    def history(self, task_id: int) -> list[str]:
        rows = self._db.execute("SELECT event FROM log WHERE task_id = ? ORDER BY id", (task_id,))
        return [row["event"] for row in rows]

    def _settle(self, task_id: int, step: Step, paper: Paper) -> Task:
        decision = decide(step, paper)
        state = {Light.GREEN: DONE, Light.AMBER: ASKING, Light.RED: NEEDS_TAP}[decision.light]
        output = self._prepare(step.action, paper) if state != ASKING else None
        saved = json.dumps({name: asdict(field) for name, field in paper.items()})
        self._db.execute(
            "UPDATE tasks SET field = ?, output = ?, paper = ? WHERE id = ?",
            (decision.field, json.dumps(output), saved, task_id))
        return self._move(task_id, state, decision.reason)

    def _prepare(self, action: str, paper: Paper) -> dict[str, Any]:
        def pick(*names: str) -> dict[str, Any]:
            return {name: paper[name].value for name in names if name in paper}

        if action == "reminder":
            return pick("due_date", "sender", "amount")
        if action == "reply_draft":
            return {"text": self._write_reply(paper)}
        if action == "form_fill":
            return pick(*(name for name in paper if paper[name].value is not None))
        return pick("sender", "amount", "due_date")

    def _expect(self, task_id: int, *states: str) -> sqlite3.Row:
        row = self._db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise NotAllowed(f"There is no task {task_id}")
        if row["state"] not in states:
            raise NotAllowed(f"Task {task_id} is {row['state']}")
        return row

    def _move(self, task_id: int, state: str, reason: str) -> Task:
        self._db.execute(
            "UPDATE tasks SET state = ?, reason = ? WHERE id = ?", (state, reason, task_id))
        self._note(task_id, state, reason)
        return self._task(self._expect(task_id, state))

    def _note(self, task_id: int, event: str, reason: str) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._db.execute("INSERT INTO log (task_id, at, event, reason) VALUES (?, ?, ?, ?)",
                         (task_id, now, event, reason))

    @staticmethod
    def _task(row: sqlite3.Row) -> Task:
        return Task(row["id"], row["action"], row["title"], row["state"], row["reason"],
                    row["field"], json.loads(row["output"] or "null"))
