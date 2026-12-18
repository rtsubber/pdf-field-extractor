#!/usr/bin/env python3
"""
Head-to-head: string-parsed JSON vs schema-validated output.

Runs the same document through both approaches and reports what each one
actually produced. The interesting column is the last one: whether the output
would survive contact with code that expects real dates and numbers.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from extractor import DEFAULT_BASE_URL, DEFAULT_MODEL, build_agent, pdf_to_text
from extractor import DocumentFields

OLLAMA_GENERATE = "http://127.0.0.1:11434/api/generate"

# The prompt the old script used: schema described in prose inside the prompt.
OLD_PROMPT = """You extract fields from financial documents. Reply with ONE JSON object and nothing else.

Use exactly these keys. Use null when the document does not state a value. Never guess.

{
  "document_type": "credit card statement | auto loan statement | mortgage statement | utility bill | tax bill | receipt | other",
  "issuer": "the company or agency that issued it",
  "account_last4": "last 4 digits of the account number, or null",
  "statement_date": "YYYY-MM-DD or null",
  "period": "billing or service period as written, or null",
  "due_date": "YYYY-MM-DD or null",
  "balance": number or null,
  "minimum_payment": number or null,
  "apr": number or null,
  "credit_limit": number or null,
  "amount_due_this_period": number or null,
  "key_numbers": ["short 'label: value' strings for anything else important"]
}

Document text:
---
"""


def old_ask(text: str, model: str) -> str:
    body = json.dumps(
        {
            "model": model,
            "prompt": OLD_PROMPT + text,
            "stream": False,
            "think": False,
            "options": {"num_predict": 700, "num_ctx": 32768, "temperature": 0},
        }
    ).encode()
    req = urllib.request.Request(
        OLLAMA_GENERATE, data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=600) as resp:
        return (json.load(resp).get("response") or "").strip()


def old_parse(reply: str) -> dict | None:
    """The fragile part: find the first '{' and the last '}' and hope."""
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


def type_report(payload: dict) -> list[str]:
    """Which fields came back as the type downstream code needs?"""
    notes = []
    for key in ("statement_date", "due_date"):
        value = payload.get(key)
        if value is None:
            notes.append(f"{key}: None")
        else:
            ok = isinstance(value, str) and len(value) == 10 and value[4] == "-"
            notes.append(f"{key}: {value!r} -> {'valid ISO date' if ok else 'NOT an ISO date'}")
    for key in ("balance", "minimum_payment", "apr", "credit_limit"):
        value = payload.get(key)
        if value is None:
            notes.append(f"{key}: None")
        else:
            notes.append(
                f"{key}: {value!r} -> {'real number' if isinstance(value, (int, float)) else 'NOT a number'}"
            )
    return notes


def main() -> int:
    fixture = Path(__file__).resolve().parent / "fixture-statement.pdf"
    text = pdf_to_text(fixture)
    model = DEFAULT_MODEL

    print(f"fixture: {fixture.name}  ({len(text)} chars of text)\n")

    # ---------------- old approach ----------------
    print("=" * 72)
    print("OLD — prompt asks for JSON, code finds the braces")
    print("=" * 72)
    started = time.time()
    reply = old_ask(text, model)
    old_seconds = time.time() - started
    parsed = old_parse(reply)

    if parsed is None:
        print("  FAILED: no JSON recoverable from the reply")
    else:
        print(f"  parsed {len(parsed)} keys in {old_seconds:.1f}s")
        for line in type_report(parsed):
            print(f"    {line}")
        print("\n  validating that output against the real schema:")
        try:
            DocumentFields.model_validate(parsed)
            print("    ...it happened to pass. This time.")
        except ValidationError as exc:
            problems = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
            print(f"    {len(problems)} field(s) would have been accepted silently before:")
            for problem in problems:
                print(f"      - {problem}")

    # ---------------- new approach ----------------
    print()
    print("=" * 72)
    print("NEW — schema handed to the decoder")
    print("=" * 72)
    agent = build_agent(model, DEFAULT_BASE_URL)
    started = time.time()
    result = agent.run_sync(text[:30_000])
    new_seconds = time.time() - started
    fields = result.output
    dumped = fields.model_dump(mode="json")

    print(f"  validated in {new_seconds:.1f}s")
    for key, value in dumped.items():
        print(f"    {key:24} {value!r}")
    print("\n  types are guaranteed by the model, not by inspection:")
    print(f"    statement_date  {type(fields.statement_date).__name__}")
    print(f"    balance         {type(fields.balance).__name__}")
    print(f"    document_type   {type(fields.document_type).__name__}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
