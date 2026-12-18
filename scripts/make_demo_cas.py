"""Print the Priya sample as a password-protected PDF laid out like a detailed CAS.

This gives anyone a file to try the real upload with: PDF -> S3 -> Lambda -> casparser -> report.
Every page says it is a sample. tests/test_demo_pdf.py checks that the PDF gives the same report as
samples/priya.json.

    uv run --with reportlab --with casparser==1.5.0 python scripts/make_demo_cas.py
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import casparser_isin
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "demo-statement.pdf"
PASSWORD = "hisaab2026"
W, H = A4
LEFT, RIGHT = 36, W - 36
X_DESC, X_AMT, X_UNITS, X_PRICE, X_BAL = 96, 352, 420, 488, RIGHT
NOTICE = "SAMPLE STATEMENT - made-up investor, real fund prices. For trying out Hisaab only."


def money(x: str, nd: int) -> str:
    v = float(x)
    s = f"{abs(v):,.{nd}f}"
    return f"({s})" if v < 0 else s


def day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d-%b-%Y")


class Statement:
    def __init__(self, path: Path):
        enc = StandardEncryption(PASSWORD, ownerPassword=PASSWORD, strength=128)
        self.c = canvas.Canvas(str(path), pagesize=A4, encrypt=enc, invariant=1)
        self.c.setTitle("Hisaab sample statement")
        self.page = 0
        self.new_page(columns=False)

    def new_page(self, columns: bool = True) -> None:
        if self.page:
            self.c.showPage()
        self.page += 1
        self.y = H - 34
        self.c.setFillColorRGB(.75, .07, .12)
        self.text(LEFT, NOTICE, 8, bold=True)
        self.c.setFillColorRGB(0, 0, 0)
        self.c.setFont("Helvetica", 6)
        self.c.drawRightString(RIGHT, 22, f"Layout: CAMSCASWS (sample)   Page {self.page}")
        self.y -= 22
        if columns:
            self.columns()

    def text(self, x: float, s: str, size: float = 8, bold: bool = False) -> None:
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        self.c.drawString(x, self.y, s)

    def right(self, x: float, s: str, size: float = 7.5) -> None:
        self.c.setFont("Helvetica", size)
        self.c.drawRightString(x, self.y, s)

    def columns(self) -> None:
        self.c.setFont("Helvetica-Bold", 8)
        self.c.drawString(LEFT, self.y, "Date")
        self.c.drawString(X_DESC, self.y, "Transaction")
        for x, label in ((X_AMT, "Amount"), (X_UNITS, "Units"), (X_PRICE, "Price"), (X_BAL, "Unit")):
            self.c.drawRightString(x, self.y, label)
        self.y -= 9
        for x, label in ((X_AMT, "(INR)"), (X_PRICE, "(INR)"), (X_BAL, "Balance")):
            self.c.drawRightString(x, self.y, label)
        self.c.line(LEFT, self.y - 4, RIGHT, self.y - 4)
        self.y -= 16

    def down(self, dy: float, need: float = 0) -> None:
        self.y -= dy
        if self.y < 48 + need:
            self.new_page()


def main() -> None:
    cas = json.loads((ROOT / "samples" / "priya.json").read_text())
    db = sqlite3.connect(Path(casparser_isin.__file__).parent / "isin.db")
    s = Statement(OUT)
    s.text(W / 2 - 92, "Consolidated Account Statement", 13, bold=True)
    s.down(15)
    period = cas["statement_period"]
    s.text(W / 2 - 62, f"{period['from']} To {period['to']}", 9)
    s.down(22)
    for line in ("Email Id: priya.sample@example.com", "Priya Sample", "1 Example Road", "Bengaluru - 560001",
                 "Mobile: +910000000000"):
        s.text(LEFT, line, 8.5)
        s.down(12)
    s.down(12)
    s.columns()

    for n, folio in enumerate(cas["folios"], 1):
        for sch in folio["schemes"]:
            isin, rta, code = db.execute("select isin, rta, rta_code from scheme where amfi_code = ? limit 1",
                                         (sch["amfi"],)).fetchone()
            s.down(10, need=90)
            s.text(LEFT, folio["amc"], 10, bold=True)
            s.down(14)
            s.text(LEFT, f"Folio No: {9000000 + n} / 0      PAN: AAAAA0000A      KYC: OK      PAN: OK", 8, bold=True)
            s.down(12)
            s.text(LEFT, f"{code}-{sch['scheme']} - ISIN: {isin}", 7.5)
            s.down(10)
            s.text(LEFT, f"(Advisor: {'DIRECT' if 'Direct' in sch['scheme'] else 'ARN-000000'})     "
                         f"Registrar : {'KFINTECH' if rta == 'KARVY' else rta}", 7.5)
            s.down(13)
            s.text(X_DESC, f"Opening Unit Balance: {sch['open']}", 7.5)
            for t in sch["transactions"]:
                s.down(10.5)
                s.text(LEFT, day(t["date"]), 7.5)
                s.text(X_DESC, t["description"], 7.5)
                s.right(X_AMT, money(t["amount"], 2))
                if t["units"]:
                    s.right(X_UNITS, money(t["units"], 3))
                    s.right(X_PRICE, money(t["nav"], 4))
                    s.right(X_BAL, money(t["balance"], 3))
            v = sch["valuation"]
            s.down(14, need=14)
            s.text(LEFT, f"Closing Unit Balance: {float(sch['close']):,.3f}", 7.5, bold=True)
            s.text(190, f"NAV on {day(v['date'])}: INR {float(v['nav']):,.4f}", 7.5, bold=True)
            s.text(370, f"Valuation on {day(v['date'])}: INR {float(v['value']):,.2f}", 7.5, bold=True)
            s.down(14)
    s.c.save()
    print(OUT, f"{OUT.stat().st_size / 1024:.0f} KB, {s.page} pages, password {PASSWORD}")


if __name__ == "__main__":
    main()
