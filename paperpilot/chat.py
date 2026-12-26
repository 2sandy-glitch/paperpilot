"""Ask a Sarvam chat model for JSON that follows a schema."""

import json
from typing import Any


class BadReply(RuntimeError):
    """The model did not return what was asked for."""


def ask_json(client: Any, model: str, instructions: str, content: Any, schema: dict) -> dict:
    response = client.chat.completions_v2(
        model=model,
        messages=[{"role": "system", "content": instructions}, {"role": "user", "content": content}],
        response_format={"type": "json_schema",
                         "json_schema": {"name": "reply", "strict": True, "schema": schema}},
        max_tokens=2048,
    )
    try:
        reply = json.loads(response.choices[0].message.content or "")
    except ValueError as error:
        raise BadReply(f"{model} did not return JSON") from error
    if not isinstance(reply, dict):
        raise BadReply(f"{model} did not return an object")
    return reply
