import json
from types import SimpleNamespace as NS

import pytest

from paperpilot.reader import Field

BILL = {"kind": "bill", "sender": "City Power", "recipient": "R. Kumar",
        "amount": 1240, "due_date": "2027-01-05", "request": "Pay the bill"}


@pytest.fixture
def paper():
    def make(**changes):
        return {**{name: Field(value, 0.97, 1) for name, value in BILL.items()}, **changes}
    return make


class FakeSarvam:
    """Stands in for the Sarvam client and records every request."""

    def __init__(self):
        self.statuses = ["pending", "completed"]
        self.second = {"amount": 1240, "due_date": "2027-01-05"}
        self.steps = ["reminder", "payment"]
        self.likely = 0.95
        self.raw = {}
        self.requests = []
        self.doc_ai = NS(extract=lambda **_: NS(job_id="job"),
                         get_status=lambda job_id: NS(status=self.statuses.pop(0)),
                         get_results=lambda job_id: NS(result=BILL, annotations={
                             name: {"confidence": 0.97, "sources": [{"page_num": 1}]}
                             for name in BILL}))
        self.chat = NS(completions_v2=self._chat)
        self.decisions = NS(create=self._decide)
        self.text = NS(translate=self._translate)

    def _chat(self, **request):
        self.requests.append(request)
        fields = request["response_format"]["json_schema"]["schema"]["properties"]
        kind = "steps" if "steps" in fields else "text" if "text" in fields else "second"
        reply = {"steps": {"steps": self.steps}, "second": self.second,
                 "text": {"text": "Dear City Power, [yes or no]"}}[kind]
        return NS(choices=[NS(message=NS(content=self.raw.get(kind, json.dumps(reply))))])

    def _decide(self, **request):
        self.requests.append(request)
        return NS(answers={name: NS(noul=self.likely) for name in request["questions"]})

    def _translate(self, **request):
        self.requests.append(request)
        return NS(translated_text=f"<{request['input']}>")


@pytest.fixture
def sarvam():
    return FakeSarvam()


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "bill.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\nphoto")
    return path
