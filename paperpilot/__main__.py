"""Show the plan for one paper: python -m paperpilot bill.pdf"""

import argparse
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from paperpilot.chat import BadReply
from paperpilot.gate import decide
from paperpilot.pipeline import make_plan
from paperpilot.reader import ReadError


def printable(value: object) -> str:
    """Drop control characters, so text from a paper cannot rewrite the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(value))


def main() -> int:
    parser = argparse.ArgumentParser(prog="paperpilot", description="Plan the steps for one paper.")
    parser.add_argument("paper", type=Path, help="PDF, PNG or JPEG of a bill, letter or form")
    parser.add_argument("--language", help="language of the paper, such as en-IN, ta-IN or hi-IN")
    args = parser.parse_args()

    load_dotenv()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        print("Set SARVAM_API_KEY in .env first.", file=sys.stderr)
        return 2
    if not args.paper.is_file():
        print(f"No such file: {args.paper}", file=sys.stderr)
        return 2

    client = SarvamAI(api_subscription_key=key)
    try:
        plan = make_plan(client, args.paper, args.language)
    except (ReadError, BadReply) as error:
        print(printable(error), file=sys.stderr)
        return 1
    except ApiError as error:
        print(f"Sarvam API error {error.status_code}", file=sys.stderr)
        return 1

    for name, field in plan.paper.items():
        if field.value is not None:
            print(f"{name:10} {printable(field.value)}  ({field.confidence:.0%} sure)")
    print()
    if not plan.checked:
        print("PDF: the amount and date were read once, not twice.\n")
    for step in plan.steps:
        decision = decide(step, plan.paper, plan.likely[step.action])
        print(f"[{decision.light.value:5}] {step.title}: {printable(decision.reason)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
