# SPDX-License-Identifier: GPL-2.0-or-later
"""Claude Code PostToolUse hook: lints the Python file Claude has just written.

Exit code 2 sends the findings back to Claude, who fixes the file before going on.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BLOCKING = 2


def main() -> int:
    written = json.load(sys.stdin).get("tool_input", {}).get("file_path", "")
    path = Path(written).resolve()
    ruff = ROOT / ".venv" / "bin" / "ruff"
    if path.suffix != ".py" or not path.is_relative_to(ROOT) or not path.is_file():
        return 0
    if not ruff.exists():
        return 0
    run = subprocess.run(
        [ruff, "check", path], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if run.returncode:
        print(run.stdout + run.stderr, file=sys.stderr)
        return BLOCKING
    return 0


if __name__ == "__main__":
    sys.exit(main())
