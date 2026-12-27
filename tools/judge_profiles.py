# SPDX-License-Identifier: GPL-2.0-or-later
"""Judges whole profiles read on stdin, for `tools/parity_profiles.mjs`.

Each case is `{id, files, assets}`; each answer gives the findings and the bundle, as the plugin
would write it.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from geoleaf_studio.profile.compile import bundle_of, validate_draft, write_out
from geoleaf_studio.profile.descriptor import load_descriptor
from geoleaf_studio.profile.draft import DataAsset
from geoleaf_studio.profile.json_text import parse, source_text
from geoleaf_studio.profile.open_draft import draft_from_files


def judge(case: dict[str, Any]) -> dict[str, Any]:
    assets = [DataAsset(a["path"], a["size"], "", a.get("summary")) for a in case["assets"]]
    draft = draft_from_files(case["id"], case["files"], assets)
    documents = write_out(draft, load_descriptor())
    name, text = bundle_of(draft.id, documents)
    issues = validate_draft(draft, load_descriptor()).issues
    return {
        "sources": {p: source_text(d) for p, d in documents.items()},
        "bundle": [name, text],
        "refused": any(i.severity.value == "error" for i in issues),
        "checks": sorted(
            [i.severity.value, i.key, i.path, i.pointer, i.detail]
            for i in issues
            if not i.key.startswith("schema-")
        ),
    }


if __name__ == "__main__":
    cases = parse(sys.stdin.buffer.read())
    with ProcessPoolExecutor(max_workers=4) as pool:
        json.dump(list(pool.map(judge, cases, chunksize=8)), sys.stdout)
