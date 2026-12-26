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
STATES = {Light.GREEN: DONE, Light.AMBER: ASKING, Light.RED: NEEDS_TAP}

TABLES = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY, owner TEXT NOT NULL, action TEXT NOT NULL, likely REAL NOT NULL,
    paper TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL, field TEXT, output TEXT
);
CREATE INDEX IF NOT EXISTS tasks_owner ON tasks (owner);
CREATE TABLE IF NOT EXISTS log (
    id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES tasks(id),
    at TEXT NOT NULL, event TEXT NOT NULL, reason TEXT NOT NULL
);
"""


class NotAllowed(RuntimeError):
    """The task does not exist for this owner, or is not in a state that allows this."""


@dataclass(frozen=True)
class Task:
    id: int
    title: str
    action: str
    state: str
    reason: str
    field: str | None
    output: dict[str, Any] | None
    sender: str | None


class Desk:
    """One user's tasks. Every query is limited to the owner."""

    def __init__(self, path: str, owner: str, write_reply: Callable[[Paper], str]):
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(TABLES)
        self._owner = owner
        self._write_reply = write_reply

    def close(self) -> None:
        self._db.close()

    def add(self, step: Step, paper: Paper, likely: float) -> Task:
        settled = self._settle(step, paper, likely)
        with self._db:
            task_id = self._db.execute(
                "INSERT INTO tasks (owner, action, likely, paper, state, reason, field, output)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (self._owner, step.action, *settled)).lastrowid
            self._note(task_id, settled[2], settled[3])
        return self._task(self._row(task_id))

    def answer(self, task_id: int, value: str) -> Task:
        """Use the user's answer to a question about a field, then apply the rules again."""
        row = self._expect(task_id, ASKING)
        if row["field"] is None:
            raise NotAllowed(f"Task {task_id} needs a yes or no")
        paper = {**self._paper(row), row["field"]: Field(value, 1.0)}
        return self._resettle(row, paper, row["likely"], "answered")

    def confirm(self, task_id: int) -> Task:
        """The user said yes to "Should I do it?"."""
        row = self._expect(task_id, ASKING)
        if row["field"] is not None:
            raise NotAllowed(f"Task {task_id} needs an answer")
        return self._resettle(row, self._paper(row), 1.0, "confirmed")

    def approve(self, task_id: int) -> Task:
        self._expect(task_id, NEEDS_TAP)
        return self._move(task_id, NEEDS_TAP, APPROVED, "You tapped to approve")

    def decline(self, task_id: int) -> Task:
        row = self._expect(task_id, ASKING, NEEDS_TAP)
        return self._move(task_id, row["state"], DECLINED, "You said no")

    def undo(self, task_id: int) -> Task:
        self._expect(task_id, DONE)
        return self._move(task_id, DONE, UNDONE, "You undid this", clear=True)

    def tasks(self) -> list[Task]:
        rows = self._db.execute(
            "SELECT * FROM tasks WHERE owner = ? ORDER BY id DESC", (self._owner,))
        return [self._task(row) for row in rows]

    def get(self, task_id: int) -> Task:
        return self._task(self._row(task_id))

    def history(self, task_id: int) -> list[dict[str, str]]:
        self._row(task_id)
        rows = self._db.execute(
            "SELECT at, event, reason FROM log WHERE task_id = ? ORDER BY id", (task_id,))
        return [dict(row) for row in rows]

    def _settle(self, step: Step, paper: Paper, likely: float) -> tuple:
        """Apply the rules. Returns the likely, paper, state, reason, field and output columns."""
        decision = decide(step, paper, likely)
        state = STATES[decision.light]
        output = None if state == ASKING else self._prepare(step.action, paper)
        saved = json.dumps({name: asdict(field) for name, field in paper.items()})
        return likely, saved, state, decision.reason, decision.field, json.dumps(output)

    def _resettle(self, row: sqlite3.Row, paper: Paper, likely: float, event: str) -> Task:
        settled = self._settle(Step(row["action"]), paper, likely)
        with self._db:
            changed = self._db.execute(
                "UPDATE tasks SET likely = ?, paper = ?, state = ?, reason = ?, field = ?,"
                " output = ? WHERE id = ? AND state = ?", (*settled, row["id"], ASKING)).rowcount
            self._changed(row["id"], changed)
            self._note(row["id"], event, "You answered")
            self._note(row["id"], settled[2], settled[3])
        return self._task(self._row(row["id"]))

    def _move(self, task_id: int, old: str, new: str, reason: str, clear: bool = False) -> Task:
        output = ", output = NULL" if clear else ""
        with self._db:
            changed = self._db.execute(
                f"UPDATE tasks SET state = ?, reason = ?{output} WHERE id = ? AND state = ?",
                (new, reason, task_id, old)).rowcount
            self._changed(task_id, changed)
            self._note(task_id, new, reason)
        return self._task(self._row(task_id))

    def _prepare(self, action: str, paper: Paper) -> dict[str, Any]:
        def pick(*names: str) -> dict[str, Any]:
            return {name: paper[name].value for name in names
                    if name in paper and paper[name].value is not None}

        if action == "reminder":
            return pick("due_date", "amount")
        if action == "reply_draft":
            return {"text": self._write_reply(paper)}
        if action == "form_fill":
            return pick("recipient", "sender", "request", "due_date")
        return pick("sender", "amount", "due_date")

    def _row(self, task_id: int) -> sqlite3.Row:
        row = self._db.execute("SELECT * FROM tasks WHERE id = ? AND owner = ?",
                               (task_id, self._owner)).fetchone()
        if row is None:
            raise NotAllowed(f"There is no task {task_id}")
        return row

    def _expect(self, task_id: int, *states: str) -> sqlite3.Row:
        row = self._row(task_id)
        if row["state"] not in states:
            raise NotAllowed(f"Task {task_id} is {row['state']}")
        return row

    @staticmethod
    def _changed(task_id: int, rows: int) -> None:
        if rows != 1:
            raise NotAllowed(f"Task {task_id} has just changed")

    def _note(self, task_id: int, event: str, reason: str) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._db.execute("INSERT INTO log (task_id, at, event, reason) VALUES (?, ?, ?, ?)",
                         (task_id, now, event, reason))

    @staticmethod
    def _paper(row: sqlite3.Row) -> Paper:
        return {name: Field(**field) for name, field in json.loads(row["paper"]).items()}

    @classmethod
    def _task(cls, row: sqlite3.Row) -> Task:
        sender = cls._paper(row).get("sender")
        return Task(row["id"], Step(row["action"]).title, row["action"], row["state"],
                    row["reason"], row["field"], json.loads(row["output"] or "null"),
                    sender.value if sender else None)
