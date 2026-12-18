#!/usr/bin/env python3
"""
pdf-field-extractor — turn a PDF into validated, typed fields using a local LLM.

The point of this repo is one idea: **don't parse JSON out of a model's prose.**
Declare a schema, hand it to the model, and let the decoder produce something
that is valid by construction. If the model returns nonsense, it fails loudly
instead of silently writing a half-parsed dict.

Runs entirely against a local Ollama instance, so every call is free and no
document text ever leaves the machine.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_ai import Agent
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider

# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"
MAX_CHARS = 30_000  # statements put the summary block near the top


# --------------------------------------------------------------------------
# The schema. This is the whole point of the repo.
# --------------------------------------------------------------------------

DocumentType = Literal[
    "credit card statement",
    "auto loan statement",
    "mortgage statement",
    "utility bill",
    "tax bill",
    "receipt",
    "other",
]


def _clean_money(value: object) -> object:
    """Models return '$1,234.56', '1234.56', or '1.234,56'. Normalise to Decimal."""
    if value is None or isinstance(value, (Decimal, int, float)):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"null", "none", "n/a", "-"}:
            return None
        negative = text.startswith("-")
        text = re.sub(r"[^0-9.]", "", text)
        # a lone '.' or empty string is not a number
        if not text or text == ".":
            return None
        try:
            amount = Decimal(text)
        except InvalidOperation:
            return None
        return -amount if negative else amount
    return value


class DocumentFields(BaseModel):
    """Fields we pull out of a financial document. Anything unstated stays None."""

    document_type: DocumentType = Field(
        description="Best-fitting category. Use 'other' when nothing else matches."
    )
    issuer: str | None = Field(
        default=None, description="Company or agency that issued the document."
    )
    account_last4: str | None = Field(
        default=None, description="Last 4 digits of the account number."
    )
    statement_date: date | None = Field(
        default=None, description="Statement date as YYYY-MM-DD."
    )
    due_date: date | None = Field(default=None, description="Payment due date.")
    period: str | None = Field(
        default=None, description="Billing or service period, as written."
    )
    balance: Decimal | None = Field(default=None, description="Current balance.")
    minimum_payment: Decimal | None = Field(
        default=None, description="Minimum payment due."
    )
    amount_due_this_period: Decimal | None = Field(
        default=None, description="Amount due for this billing period."
    )
    apr: Decimal | None = Field(default=None, description="Annual percentage rate, percent.")
    credit_limit: Decimal | None = Field(default=None, description="Credit limit.")

    @field_validator(
        "balance",
        "minimum_payment",
        "amount_due_this_period",
        "apr",
        "credit_limit",
        mode="before",
    )
    @classmethod
    def _money(cls, value: object) -> object:
        return _clean_money(value)

    @field_validator("account_last4", mode="before")
    @classmethod
    def _last4(cls, value: object) -> object:
        if value is None:
            return None
        digits = re.sub(r"\D", "", str(value))
        if not digits:
            return None
        # anything that isn't plausibly a 4-digit tail is discarded, not guessed at
        return digits[-4:] if len(digits) >= 4 else None

    @field_validator("issuer", "period", mode="before")
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


# --------------------------------------------------------------------------
# Model wiring
# --------------------------------------------------------------------------


def build_agent(model_name: str = DEFAULT_MODEL, base_url: str = DEFAULT_BASE_URL) -> Agent:
    """Construct the extraction agent against a local Ollama server."""
    provider = OllamaProvider(base_url=base_url)
    model = OllamaModel(model_name=model_name, provider=provider)
    return Agent(
        model,
        output_type=DocumentFields,
        instructions=(
            "You extract structured fields from financial documents.\n\n"
            "Rules:\n"
            "- Record only what the document states. Never guess, infer, or compute.\n"
            "- If a value is absent, leave it null.\n"
            "- Dates as YYYY-MM-DD.\n"
            "- Amounts as plain numbers without currency symbols or thousands separators."
        ),
        retries=2,
    )


# --------------------------------------------------------------------------
# Text extraction
# --------------------------------------------------------------------------


def pdf_to_text(path: Path) -> str:
    """pdftotext -layout when available (best on tables), pypdf as a fallback."""
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if result.stdout.strip():
            return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception:
        return ""


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def extract(path: Path, agent: Agent, model_name: str) -> dict:
    text = pdf_to_text(path)
    if len(text) < 40:
        raise ValueError("no extractable text (scanned image? needs OCR)")

    result = agent.run_sync(text[:MAX_CHARS])
    fields = result.output

    return {
        "source": path.name,
        "model": model_name,
        "fields": fields.model_dump(mode="json"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract validated fields from a PDF using a local Ollama model."
    )
    parser.add_argument("pdf", type=Path, help="Path to a PDF file.")
    parser.add_argument(
        "--model", default=DEFAULT_MODEL, help=f"Ollama model (default: {DEFAULT_MODEL})"
    )
    parser.add_argument(
        "--base-url", default=DEFAULT_BASE_URL, help="Ollama OpenAI-compatible base URL."
    )
    parser.add_argument("--json", action="store_true", help="Print JSON only.")
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"error: no such file: {args.pdf}", file=sys.stderr)
        return 2

    agent = build_agent(args.model, args.base_url)

    try:
        payload = extract(args.pdf, agent, args.model)
    except ValueError as exc:
        print(f"error: {args.pdf.name}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    fields = payload["fields"]
    print(f"source:  {payload['source']}")
    print(f"model:   {payload['model']}")
    for key, value in fields.items():
        print(f"  {key:24} {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
