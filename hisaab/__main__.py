"""Command line: python -m hisaab <cas.pdf|casparser.json> [password]"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .data import fund_pairs, nav_history
from .load import read_cas
from .model import Portfolio
from .report import build_report


def main(argv: list[str]) -> None:
    if not argv:
        sys.exit(__doc__)
    path = Path(argv[0])
    if path.suffix.lower() == ".pdf":
        data = read_cas(str(path), argv[1] if len(argv) > 1 else "")
    else:
        data = json.loads(path.read_text())
    report = build_report(Portfolio.from_casparser(data), fund_pairs(), nav_history())
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
