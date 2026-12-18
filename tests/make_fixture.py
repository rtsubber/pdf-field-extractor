#!/usr/bin/env python3
"""
Build a synthetic PDF to test the extractor against.

Every value here is invented. This exists so the repo can be run and tested by
anyone without any real financial document — no account numbers, no balances,
no personal data of any kind.
"""

from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent / "fixture-statement.pdf"


def build(dest: Path = OUT) -> Path:
    c = canvas.Canvas(str(dest), pagesize=LETTER)
    width, height = LETTER
    y = height - 70

    lines = [
        ("EXAMPLE BANK, N.A.", 14),
        ("P.O. Box 0000, Anytown, ST 00000", 9),
        ("", 9),
        ("MONTHLY ACCOUNT STATEMENT", 12),
        ("", 9),
        ("Account Number:          XXXX XXXX XXXX 0000", 10),
        ("Statement Date:          March 14, 2026", 10),
        ("Billing Period:          Feb 15 - Mar 13, 2026", 10),
        ("Payment Due Date:        April 09, 2026", 10),
        ("", 9),
        ("SUMMARY OF ACCOUNT ACTIVITY", 12),
        ("", 9),
        ("Previous Balance                        $1,100.00", 10),
        ("Payments and Credits                      -$75.23", 10),
        ("Purchases                                 $201.45", 10),
        ("Fees and Interest                           $8.34", 10),
        ("New Balance                             $1,234.56", 10),
        ("Minimum Payment Due                        $35.00", 10),
        ("Amount Due This Period                  $1,234.56", 10),
        ("Annual Percentage Rate                     19.24%", 10),
        ("Credit Limit                            $4,500.00", 10),
        ("", 12),
        ("This document is a synthetic test fixture. It contains no real data.", 8),
    ]

    for text, size in lines:
        if text:
            c.setFont("Helvetica", size)
            c.drawString(72, y, text)
        y -= size + 8

    c.showPage()
    c.save()
    return dest


if __name__ == "__main__":
    path = build()
    print(f"wrote {path}")
