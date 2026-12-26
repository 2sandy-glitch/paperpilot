"""Read a bill, letter or form into fields with Sarvam Document AI."""

import json
import mimetypes
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DONE = {"completed", "partially_completed"}
FAILED = {"failed", "rejected"}

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "description": "What the paper is: bill, letter or form"},
        "sender": {"type": "string", "description": "Company, office or person who sent the paper"},
        "recipient": {"type": "string", "description": "Person the paper is addressed to"},
        "amount": {"type": "number", "description": "Total amount to pay, in INR"},
        "due_date": {"type": "string", "description": "Last date to pay or reply, as YYYY-MM-DD"},
        "request": {"type": "string", "description": "What the paper asks the recipient to do"},
    },
}


class ReadError(RuntimeError):
    """The paper could not be read."""


@dataclass(frozen=True)
class Field:
    value: Any
    confidence: float
    page: int | None = None
    other: Any = None  # a different value read by the second check


Paper = dict[str, Field]


def _plain(value: Any) -> Any:
    """Turn SDK models into plain dicts, so the rest of the code sees one shape."""
    return value.model_dump() if hasattr(value, "model_dump") else value


def to_paper(result: Any, annotations: Any) -> Paper:
    result, annotations = _plain(result) or {}, _plain(annotations) or {}
    paper = {}
    for name in SCHEMA["properties"]:
        note = _plain(annotations.get(name)) or {}
        sources = note.get("sources") or []
        page = _plain(sources[0]).get("page_num") if sources else None
        paper[name] = Field(result.get(name), float(note.get("confidence") or 0), page)
    return paper


def read_paper(client: Any, path: Path, language: str | None = None,
               poll_seconds: float = 3, timeout_seconds: float = 180) -> Paper:
    options = {"language": language} if language else {}
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    with path.open("rb") as file:
        job = client.doc_ai.extract(
            file=[(path.name, file, mime)], schema=json.dumps(SCHEMA), **options)

    deadline = time.monotonic() + timeout_seconds
    while True:
        status = client.doc_ai.get_status(job_id=job.job_id).status
        if status in DONE:
            break
        if status in FAILED:
            raise ReadError(f"Document AI could not read {path.name}: {status}")
        if time.monotonic() > deadline:
            raise ReadError(f"Document AI took too long to read {path.name}")
        time.sleep(poll_seconds)

    output = client.doc_ai.get_results(job_id=job.job_id)
    return to_paper(output.result, output.annotations)
