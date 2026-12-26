import pytest

from paperpilot.desk import Desk, NotAllowed
from paperpilot.planner import Step
from paperpilot.reader import Field

PAPER = {
    "sender": Field("City Power", 0.97, 1), "recipient": Field("R. Kumar", 0.97, 1),
    "amount": Field(1240, 0.97, 1), "due_date": Field("2027-01-05", 0.97, 1),
    "request": Field("Pay the bill", 0.97, 1),
}
REMINDER, PAYMENT = Step("reminder", "Add a reminder"), Step("payment", "Pay the bill")
BLURRY = {**PAPER, "due_date": Field("2027-01-06", 0.4, 1)}


@pytest.fixture
def desk():
    return Desk(":memory:", write_reply=lambda paper: f"Dear {paper['sender'].value},")


def test_green_step_runs_and_can_be_undone(desk):
    task = desk.add(REMINDER, PAPER)
    assert (task.state, task.output["due_date"]) == ("done", "2027-01-05")
    task = desk.undo(task.id)
    assert (task.state, task.output) == ("undone", None)
    assert desk.history(task.id) == ["done", "undone"]


def test_amber_step_does_nothing_until_answered(desk):
    task = desk.add(REMINDER, BLURRY)
    assert (task.state, task.field, task.output) == ("asking", "due_date", None)
    task = desk.answer(task.id, "2027-01-05")
    assert (task.state, task.output["due_date"]) == ("done", "2027-01-05")


def test_bad_answer_asks_again(desk):
    task = desk.add(REMINDER, BLURRY)
    assert desk.answer(task.id, "soon").state == "asking"


def test_payment_waits_for_a_tap(desk):
    task = desk.add(PAYMENT, PAPER)
    assert (task.state, task.output["amount"]) == ("needs_tap", 1240)
    assert desk.approve(task.id).state == "approved"


def test_answering_cannot_approve_a_payment(desk):
    task = desk.add(PAYMENT, PAPER)
    with pytest.raises(NotAllowed):
        desk.answer(task.id, "yes")
    assert desk.tasks()[0].state == "needs_tap"


def test_declined_task_cannot_be_approved_later(desk):
    task = desk.decline(desk.add(PAYMENT, PAPER).id)
    with pytest.raises(NotAllowed):
        desk.approve(task.id)


def test_reply_is_only_a_draft(desk):
    assert desk.add(Step("reply_draft", "Reply"), PAPER).output == {"text": "Dear City Power,"}


def test_tasks_survive_a_restart(tmp_path):
    path = str(tmp_path / "desk.db")
    Desk(path, str).add(PAYMENT, PAPER)
    assert Desk(path, str).tasks()[0].state == "needs_tap"
