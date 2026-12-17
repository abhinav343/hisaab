"""Command line: python -m hisaab <cas.pdf|casparser.json> [password]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .data import fund_pairs, nav_history
from .model import Portfolio
from .report import build_report


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit(__doc__)
    path = Path(argv[0])
    if path.suffix.lower() == ".pdf":
        import casparser
        data = casparser.read_cas_pdf(str(path), argv[1] if len(argv) > 1 else "", output="dict")
        data = json.loads(json.dumps(data, default=str))
    else:
        data = json.loads(path.read_text())
    report = build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
