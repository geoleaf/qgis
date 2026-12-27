# SPDX-License-Identifier: GPL-2.0-or-later
"""Judges a JSON list of `{schema, value}` read on stdin: writes the list of verdicts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geoleaf_studio.profile.schema import Checker

SCHEMAS = Path(__file__).resolve().parent.parent / "geoleaf_studio" / "contract" / "schemas"

checkers = {
    p.name.removesuffix(".schema.json"): Checker(json.loads(p.read_text(encoding="utf-8")))
    for p in SCHEMAS.glob("*.schema.json")
}
cases = json.load(sys.stdin)
json.dump([not checkers[c["schema"]].check(c["value"]) for c in cases], sys.stdout)
