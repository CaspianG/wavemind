"""Interactive, local example: select, review, obtain a receipt, then report."""

import argparse
import getpass
import json
import sys
import warnings

from wavemind.brain.client import ClientError, SuccessorClient


def walkthrough(client, *, ask=input, show=print):
    question = ask("Task question: ")
    found = client.discover(question)
    matches = found["matches"]
    # Render procedure/source text as data, including any terminal control bytes.
    for field in ("unknowns", "warnings"):
        if found[field]:
            show(f"{field}: {json.dumps(found[field], ensure_ascii=True)}")
    if not matches:
        show("No eligible procedure. No receipt issued.")
        return
    for index, match in enumerate(matches, start=1):
        show(f"{index}. {json.dumps(match['content'], ensure_ascii=True)}")
    choice = ask("Select a procedure number (blank to cancel): ").strip()
    if choice not in {str(n) for n in range(1, len(matches) + 1)}:
        show("No procedure selected.")
        return
    handoff = client.resume(matches[int(choice) - 1]["reference"], question)
    for field in ("procedure", "claims", "citations", "warnings", "unknowns"):
        show(f"{field}: {json.dumps(handoff[field], ensure_ascii=True, indent=2)}")
    run_id = ask(
        "Run ID to issue a receipt for this procedure (blank to cancel): "
    ).strip()
    if not run_id:
        return
    receipt = client.receipt(handoff, run_id=run_id)
    show(
        "Receipt issued. Nothing was executed. Perform only separately authorized work."
    )
    if ask("Report an observed result now? [yes/no] ").strip().lower() != "yes":
        show("No outcome recorded.")
        return
    summary = ask("Observed result: ")
    steps = []
    while len(steps) < 50:
        step = ask("Step actually performed (blank to finish): ").strip()
        if not step:
            break
        steps.append(step)
    evidence = ask("Result citation IDs, separated by spaces: ").split()
    if not evidence:
        show("No result evidence selected. No outcome recorded.")
        return
    key = ask("Stable result ID to submit this report (blank to cancel): ").strip()
    if key:
        result = client.report(
            receipt,
            idempotency_key=key,
            summary=summary,
            procedure=steps,
            evidence_citation_ids=evidence,
        )
        show("Outcome: " + json.dumps({k: result[k] for k in ("id", "status")}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--brain-id", required=True)
    parser.add_argument("--project-id")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", choices=("127.0.0.1", "::1"), default="127.0.0.1")
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        parser.error(
            "Unexpected arguments; enter credentials only at the hidden prompt."
        )
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("Use a private interactive terminal.", file=sys.stderr)
        return 2
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Successor token: ")
        client = SuccessorClient(**vars(args), token=token)
        walkthrough(client)
    except ClientError as error:
        print(str(error), file=sys.stderr)
        return 2
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        print("Stopped. No automatic retries.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
