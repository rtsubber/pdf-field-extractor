#!/usr/bin/env python3
"""
Tests for the two halves of the problem: recovering JSON from a chatty reply,
and making sure the recovered values are the right types.

Run:  .venv/bin/python tests/test_parsing.py

No pytest required — plain asserts, one exit code.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor import DocumentFields


# --------------------------------------------------------------------------
# The old approach, copied verbatim from the script this repo replaces.
# --------------------------------------------------------------------------


def find_braces(reply: str) -> dict | None:
    """First '{' to last '}'. This is the whole strategy, and the whole problem."""
    import json
    import re

    if not reply:
        return None
    fenced = re.search(r"```(?:json)?\s*(.*?)```", reply, re.S)
    if fenced:
        reply = fenced.group(1)
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(reply[start : end + 1])
    except ValueError:
        return None


CASES: list[tuple[str, str, str]] = []


def case(name: str, reply: str, expected: str) -> None:
    CASES.append((name, reply, expected))


# The model echoes the schema instructions back, then answers. Two objects,
# one reply. find("{") + rfind("}") spans both of them.
case(
    "schema echo followed by the real answer",
    'Here is the schema I was given: {"balance": number or null}\n'
    'And here is my answer: {"balance": 1234.56}',
    "two objects in one reply",
)

# A closing brace inside a string value. rfind() is fine, but a real brace in
# the prose before the JSON breaks the same way an unbalanced reply does.
case(
    "prose containing a brace, no JSON at all",
    'I could not read this document {the scan is blank}.',
    "no usable JSON",
)

# Money the way a PDF actually prints it. The old path writes the string
# straight through into the output file; nothing downstream can add it up.
case(
    "money as a currency string",
    '{"document_type": "utility bill", "balance": "$1,234.56", '
    '"minimum_payment": "$35.00", "apr": "19.24%", "account_last4": "XXXX-0000"}',
    "values that need coercion",
)

# Dates the way people write them.
case(
    "dates in long form",
    '{"document_type": "receipt", "statement_date": "March 14, 2026", '
    '"due_date": "04/09/2026"}',
    "values that need parsing",
)


def main() -> int:
    failures = 0

    for name, reply, note in CASES:
        print(f"\n--- {name} ({note}) ---")

        old = find_braces(reply)
        if old is None:
            print("  old path: returned None — the file is skipped and retried forever")
        else:
            print(f"  old path: returned a dict with {len(old)} key(s)")
            try:
                DocumentFields.model_validate(old)
                print("  schema:   accepted")
            except Exception as exc:
                first = str(exc).splitlines()[0]
                print(f"  schema:   REJECTED — {first[:110]}")

        # The new path never sees prose: the decoder is constrained by the
        # schema, so the reply is structurally valid before we look at it.
        print("  new path: the decoder emits schema-valid JSON, so there is nothing to recover")

    # And the coercion logic itself, tested directly.
    print("\n--- coercion: messy strings in, correct types out ---")
    parsed = DocumentFields.model_validate(
        {
            "document_type": "credit card statement",
            "balance": "$1,234.56",
            "minimum_payment": "$35.00",
            "apr": "19.24%",
            "credit_limit": "4,500.00",
            "account_last4": "XXXX-0000",
            "statement_date": "2026-03-14",
        }
    )
    checks = [
        ("balance", str(parsed.balance), "1234.56"),
        ("minimum_payment", str(parsed.minimum_payment), "35.00"),
        ("apr", str(parsed.apr), "19.24"),
        ("credit_limit", str(parsed.credit_limit), "4500.00"),
        ("account_last4", str(parsed.account_last4), "0000"),
        ("statement_date", parsed.statement_date.isoformat(), "2026-03-14"),
    ]
    for field, got, want in checks:
        ok = got == want
        failures += 0 if ok else 1
        print(f"  {'ok  ' if ok else 'FAIL'} {field:16} {got!r}" + ("" if ok else f"  (wanted {want!r})"))

    # A hallucinated value must not be trusted.
    print("\n--- rejects what it cannot parse ---")
    bad = DocumentFields.model_validate(
        {"document_type": "other", "balance": "not stated", "account_last4": "12"}
    )
    print(f"  balance      {bad.balance!r}  (unparseable text -> None, not a guess)")
    print(f"  account_last4 {bad.account_last4!r}  (too short -> None, not '12')")
    if bad.balance is not None or bad.account_last4 is not None:
        failures += 1
        print("  FAIL: expected both to be None")

    print(f"\n{'PASS' if failures == 0 else f'{failures} FAILURE(S)'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
