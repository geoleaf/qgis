# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared by the scenarios played in the open QGIS: never touches the project of the user."""

import hashlib
import json
import tempfile
import time
from pathlib import Path

from qgis.core import QgsMapRendererParallelJob, QgsMapSettings, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QCoreApplication, QSize, Qt
from qgis.PyQt.QtXml import QDomDocument

from geoleaf_studio.output.memory import Memory
from geoleaf_studio.output.servers import Servers
from geoleaf_studio.reader.layers import is_exportable
from geoleaf_studio.ui.dock import StudioDock

BASE = Path(tempfile.gettempdir()) / "gl_recette"
DEMO = BASE / "demo" / "guyane.qgz"
SHOTS = BASE / "captures"
SHOTS.mkdir(exist_ok=True)
INTACT = []
"""Whether the project was the same after each export."""


def pump(seconds, stop=lambda: False):
    end = time.time() + seconds
    while time.time() < end and not stop():
        QCoreApplication.processEvents()
        time.sleep(0.005)
    return stop()


def window(project, name, height=900):
    """The real window, off screen, with settings of its own."""
    dock = StudioDock(project)
    dock.studio.memory = Memory(BASE / "reglages" / name / "memoire")
    dock.export_tab.servers.servers = Servers(BASE / "reglages" / name / "serveurs")
    dock.export_tab.servers.fill()
    dock.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dock.resize(430, height)
    dock.show()
    pump(0.5)
    return dock


def close(dock, project):
    dock.release()
    dock.close()
    dock.deleteLater()
    project.clear()
    pump(0.2)


def tick_all(dock):
    layers = [x.id() for x in dock.studio.layers() if is_exportable(x)]
    dock.studio.tick(layers, True)
    pump(1)
    return len(layers)


def shot(widget, name):
    pump(0.6)
    widget.grab().save(str(SHOTS / f"{name}.png"))


def tab(dock, title):
    """Shows the tab of this title."""
    names = [dock.tabs.tabText(i) for i in range(dock.tabs.count())]
    dock.tabs.setCurrentIndex(names.index(title))
    pump(0.5)
    return dock.tabs.currentWidget()


def export(dock, folder, patience=140, agree=None):
    """Writes the profile as the user does: the folder, then the button."""
    folder.mkdir(parents=True, exist_ok=True)
    out = dock.export_tab
    if agree is not None:
        out.agrees = agree
    out.form.setCurrentIndex(0)
    out.folder.setFilePath(str(folder))
    dock.tabs.setCurrentWidget(out)
    pump(0.3)
    project = dock.studio.project
    before = state(project)
    out.button.click()
    pump(patience, lambda: out.button.isEnabled())
    after = state(project)
    INTACT.append(after == before)
    return out.report.text()


def draw(project, layers, extent, crs, name, size=(1280, 860)):
    """The map as QGIS draws it."""
    settings = QgsMapSettings()
    settings.setLayers(layers)
    settings.setDestinationCrs(crs)
    settings.setExtent(extent)
    settings.setOutputSize(QSize(*size))
    settings.setTransformContext(project.transformContext())
    job = QgsMapRendererParallelJob(settings)
    job.start()
    pump(60, lambda: not job.isActive())
    job.renderedImage().save(str(SHOTS / f"{name}.png"))


def state(project):
    """What an export must leave alone."""
    out = {"dirty": project.isDirty()}
    for key, layer in sorted(project.mapLayers().items()):
        one = {
            "style": layer.styleManager().currentStyle(),
            "styles": layer.styleManager().styles(),
        }
        if isinstance(layer, QgsVectorLayer):
            one["credit"] = layer.serverProperties().attribution()
            one["filtre"] = layer.subsetString()
            one["selection"] = sorted(layer.selectedFeatureIds())
        document = QDomDocument()
        layer.exportNamedStyle(document)
        one["qml"] = hashlib.sha256(document.toString().encode()).hexdigest()
        out[key] = one
    return out


def digest(folder):
    """Every file of a folder and its digest."""
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def say(name, **facts):
    """Keeps the proof on the disk."""
    path = BASE / "preuves.json"
    kept = json.loads(path.read_text("utf-8")) if path.exists() else {}
    kept[name] = facts = {**facts, "projet_intact": list(INTACT)}
    INTACT.clear()
    path.write_text(json.dumps(kept, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(name, json.dumps(facts, ensure_ascii=False, default=str)[:3000])
