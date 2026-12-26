import pytest

from paperpilot.desk import Desk, NotAllowed
from paperpilot.planner import Step
from paperpilot.reader import Field

REMINDER, PAYMENT = Step("reminder"), Step("payment")
BLURRY = Field("2027-01-06", 0.4, 1)


def open_desk(path, owner="me"):
    return Desk(str(path), owner, write_reply=lambda paper: f"Dear {paper['sender'].value},")


@pytest.fixture
def desk():
    return open_desk(":memory:")


def test_green_step_runs_and_can_be_undone(desk, paper):
    task = desk.add(REMINDER, paper(), 0.9)
    assert (task.state, task.output["due_date"]) == ("done", "2027-01-05")
    task = desk.undo(task.id)
    assert (task.state, task.output) == ("undone", None)
    assert [entry["event"] for entry in desk.history(task.id)] == ["done", "undone"]


def test_amber_step_does_nothing_until_answered(desk, paper):
    task = desk.add(REMINDER, paper(due_date=BLURRY), 0.9)
    assert (task.state, task.field, task.output) == ("asking", "due_date", None)
    task = desk.answer(task.id, "2027-01-05")
    assert (task.state, task.output["due_date"]) == ("done", "2027-01-05")


def test_bad_answer_asks_again(desk, paper):
    task = desk.add(REMINDER, paper(due_date=BLURRY), 0.9)
    assert desk.answer(task.id, "soon").state == "asking"


def test_unlikely_step_needs_a_yes(desk, paper):
    task = desk.add(REMINDER, paper(), 0.3)
    with pytest.raises(NotAllowed):
        desk.answer(task.id, "yes")
    assert desk.confirm(task.id).state == "done"


def test_payment_waits_for_a_tap(desk, paper):
    task = desk.add(PAYMENT, paper(), 1.0)
    assert (task.state, task.output["amount"]) == ("needs_tap", 1240)
    assert desk.approve(task.id).state == "approved"


def test_only_a_tap_approves_a_payment(desk, paper):
    task = desk.add(PAYMENT, paper(), 1.0)
    for attempt in (lambda: desk.answer(task.id, "yes"), lambda: desk.confirm(task.id)):
        with pytest.raises(NotAllowed):
            attempt()
    assert desk.tasks()[0].state == "needs_tap"


def test_declined_task_cannot_be_approved_later(desk, paper):
    task = desk.decline(desk.add(PAYMENT, paper(), 1.0).id)
    with pytest.raises(NotAllowed):
        desk.approve(task.id)


def test_reply_is_only_a_draft(desk, paper):
    task = desk.add(Step("reply_draft"), paper(), 0.9)
    assert task.output == {"text": "Dear City Power,"}


def test_users_cannot_see_or_change_each_other(tmp_path, paper):
    mine, theirs = open_desk(tmp_path / "desk.db"), open_desk(tmp_path / "desk.db", "them")
    task = mine.add(PAYMENT, paper(), 1.0)
    assert theirs.tasks() == []
    for attempt in (theirs.approve, theirs.decline, theirs.history):
        with pytest.raises(NotAllowed):
            attempt(task.id)
    assert mine.tasks()[0].state == "needs_tap"
