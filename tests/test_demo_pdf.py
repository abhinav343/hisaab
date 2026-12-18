"""The sample PDF must read back, through the same path as a real upload, as the Priya sample."""
import json
from pathlib import Path

import pytest

from hisaab.data import fund_pairs, nav_history
from hisaab.load import read_cas
from hisaab.model import Portfolio
from hisaab.report import build_report

ROOT = Path(__file__).resolve().parents[1]
PDF = str(ROOT / "web" / "demo-statement.pdf")
pytest.importorskip("casparser")


def report(data):
    return build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())


def test_demo_pdf_gives_the_same_report_as_the_sample():
    pdf = report(read_cas(PDF, "hisaab2026"))
    sample = report(json.loads((ROOT / "samples" / "priya.json").read_text()))
    assert pdf["warnings"] == []
    for part in ("summary", "benchmark", "leak", "tax", "actions", "as_of"):
        assert pdf[part] == sample[part], part
    assert "AAAAA0000A" not in json.dumps(pdf) and "example.com" not in json.dumps(pdf)


def test_wrong_password_and_other_pdfs_get_a_helpful_message(tmp_path):
    with pytest.raises(ValueError, match="password"):
        read_cas(PDF, "wrong")
    junk = tmp_path / "junk.pdf"
    junk.write_bytes(b"not a pdf at all")
    with pytest.raises(ValueError, match="could not be read"):
        read_cas(str(junk), "")
