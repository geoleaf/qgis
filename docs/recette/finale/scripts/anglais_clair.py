# SPDX-License-Identifier: GPL-2.0-or-later
"""In a second QGIS, on a profile of its own: English, light theme. GL_NOM names the captures."""

import os
import traceback
from pathlib import Path

from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QGuiApplication

NAME = os.environ["GL_NOM"]
HERE = Path(os.environ["GL_ICI"])


def play():
    from qgis.core import QgsProject
    from qgis.utils import iface

    scheme = Qt.ColorScheme.Light if "clair" in NAME else Qt.ColorScheme.Dark
    QGuiApplication.styleHints().setColorScheme(scheme)
    scope = {"__name__": "recette"}
    exec(compile((HERE / "commun.py").read_text("utf-8"), "commun.py", "exec"), scope)  # noqa: S102
    project = QgsProject.instance()
    project.read(str(scope["DEMO"]))
    dock = scope["window"](project, NAME)
    scope["tick_all"](dock)
    for rank in range(dock.tabs.count()):
        dock.tabs.setCurrentIndex(rank)
        if rank == 1:
            dock.layers_tab.select(
                next(x.id() for x in dock.studio.layers() if x.name() == "Communes")
            )
        if rank == 4:
            dock.validation_tab.check()
            scope["pump"](8, lambda: not dock.studio.is_busy())
        scope["shot"](dock, f"{NAME}_{rank}")
    texts = [dock.tabs.tabText(i) for i in range(dock.tabs.count())]
    scope["say"](NAME, onglets=texts, fond=iface.mainWindow().palette().window().color().name())
    dock.release()
    dock.close()
    dock.deleteLater()
    iface.newProject(False)
    project.setDirty(False)


def go():
    from qgis.utils import iface

    try:
        play()
    except Exception:
        (HERE / f"{NAME}.err").write_text(traceback.format_exc(), "utf-8")
    QTimer.singleShot(500, iface.actionExit().trigger)


QTimer.singleShot(4000, go)
