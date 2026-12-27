# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests that need QGIS, run without a window: `make test-qgis`. Exits 1 if any fails.

Takes the names of the test files to run, all of them by default.
"""

from __future__ import annotations

import ctypes
import importlib
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HOME = Path(tempfile.gettempdir()) / "geoleaf_studio_tests"
os.environ["QGIS_CUSTOM_CONFIG_PATH"] = str(HOME)  # the profile of the user is left alone

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QSettings


def main(names: list[str]) -> int:
    failed = 0
    for name in names or sorted(p.stem for p in HERE.glob("test_*.py")):
        module = importlib.import_module(f"tests_qgis.{name}")
        for title, test in list(vars(module).items()):
            if not title.startswith("test_"):
                continue
            start = time.monotonic()
            try:
                test()
                print("ok", title, f"{time.monotonic() - start:.1f} s", flush=True)
            except Exception as error:
                traceback.print_exc(file=sys.stdout)
                print("ÉCHEC", title, repr(error), flush=True)
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    # The settings of the user are neither read nor written.
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    for scope in (QSettings.Scope.UserScope, QSettings.Scope.SystemScope):
        QSettings.setPath(QSettings.Format.IniFormat, scope, str(HOME))
    app = QgsApplication([], True)
    app.initQgis()
    code = main(sys.argv[1:])
    sys.stdout.flush()
    if sys.platform == "win32":  # `_exit` still unloads the libraries, and may wait for ever
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), code)
    os._exit(code)  # QGIS may crash while it tears down what the tests left
