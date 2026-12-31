"""CLI entry point for the offline review desk."""

import argparse
from pathlib import Path
import sys

from .privacy import mask, read_inbox
from .queue import build_queue
from .render import render


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an offline HTML and JSON review desk.")
    parser.add_argument("--input", type=Path, help="inbox JSON (default: client-inbox.json)")
    parser.add_argument("--output", type=Path, default=Path("output"), help="output directory")
    args = parser.parse_args()
    source = args.input or Path("client-inbox.json")
    if args.input is None and not source.exists():
        source = Path(__file__).resolve().parents[1] / "examples" / "masked-inbox.json"
        print("No local inbox found. Using the masked example.")
    try:
        queue = build_queue(read_inbox(source))
    except OSError:
        print("Cannot read the inbox. Check --input and file permissions.", file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        # Never log input excerpts, exception text or untrusted field names.
        print("Invalid inbox. Check the JSON, IDs, timestamp offsets and export fields.", file=sys.stderr)
        return 1

    page = args.output / "index.html"
    report = args.output / "review.json"
    try:
        if source.resolve() in (page.resolve(), report.resolve()):
            print("Choose an output directory separate from the input file.", file=sys.stderr)
            return 1
        html, data = render(queue)
        args.output.mkdir(parents=True, exist_ok=True)
        page.write_text(html, encoding="utf-8", newline="\n")
        report.write_text(data, encoding="utf-8", newline="\n")
    except (OSError, UnicodeError):
        print("Could not write the desk. Check input encoding and output permissions.", file=sys.stderr)
        return 1
    cases = queue["cases"]
    drafts = sum(case["decision"] == "draft" for case in cases)
    print(
        f"{len(queue['messages'])} messages | {len(cases)} cases | "
        f"{drafts} drafts | {len(cases) - drafts} human only"
    )
    print(mask(f"Open {page} in a browser. JSON saved to {report}."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
