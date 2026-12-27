# SPDX-License-Identifier: GPL-2.0-or-later
"""The draft of the open project: what the tabs show, change and export.

One history holds every gesture. The draft is kept in the project file, written only when the user
changes something in the window: reading, showing or exporting never touches the project.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QObject, pyqtSignal

from ..profile.build import MAIN_THEME, first_draft, framed
from ..profile.checks import style_fields
from ..profile.commands import (
    Command,
    grouped,
    put_layer,
    remove_layer,
    rename,
    show_in_theme,
)
from ..profile.draft import Draft, content
from ..profile.icons import is_ours, put_icons, sprite_of
from ..profile.paths import identifier, layer_style_path
from ..profile.session import Session, SnapshotError, from_snapshot, to_snapshot
from ..profile.spec import LayerLink, LayerSpec, Loss
from ..reader.data import DataJob, Going, estimate, prepare
from ..reader.layers import (
    Described,
    LayerMissingError,
    Place,
    describe,
    extent_of,
    is_exportable,
    read_styles,
    style_links,
    style_names,
)
from ..reader.task import Exported, ExportTask, Work, export

SCOPE, KEY = "GeoLeafStudio", "/draft"
_WORLD = (-180.0, -60.0, 180.0, 75.0)
Done = Callable[[Exported | None, Exception | None], None]


class NothingTickedError(Exception):
    """An export was asked with no layer ticked."""


class Studio(QObject):  # type: ignore[misc]
    """The session on the project, and the links between its layers and the profile."""

    changed = pyqtSignal()
    reset = pyqtSignal()

    def __init__(self, project: QgsProject) -> None:
        super().__init__()
        self.project = project
        self.unreadable = False
        self.specs: list[LayerSpec] = []
        self._weights: dict[tuple[str, LayerLink], int | None] = {}
        self._task: ExportTask | None = None
        self.session = self._opened()
        project.readProject.connect(self._reopen)
        project.cleared.connect(self._reopen)

    def release(self) -> None:
        """Stops listening to the project, and the export under way."""
        self.project.readProject.disconnect(self._reopen)
        self.project.cleared.disconnect(self._reopen)
        if self._task is not None:
            self._task.abandon()
            self._task = None

    # The draft kept with the project

    def _opened(self) -> Session:
        text, found = self.project.readEntry(SCOPE, KEY)
        self.unreadable = False
        if found and text:
            try:
                return Session.start(from_snapshot(text))
            except SnapshotError:
                self.unreadable = True
        label = self.project.title() or self.project.baseName() or self.tr("My map")
        return Session.start(first_draft(label, _WORLD, []))

    def _reopen(self, *_: Any) -> None:
        self.cancel()
        self.session = self._opened()
        self.specs = []
        self._weights.clear()
        self.reset.emit()

    def _move(self, after: Session) -> None:
        if after is self.session:
            return
        self.session = after
        self.project.writeEntry(SCOPE, KEY, to_snapshot(after.draft))
        self.changed.emit()

    def execute(self, command: Command) -> None:
        self._move(self.session.execute(command))

    def undo(self) -> None:
        self._move(self.session.undo())

    def redo(self) -> None:
        self._move(self.session.redo())

    # What is ticked

    @property
    def draft(self) -> Draft:
        return self.session.draft

    def label(self) -> str:
        """The name of the profile."""
        file = self.draft.files["profile.json"]
        return str(file.overrides.get("/label", file.base.get("label", "")))

    def set_label(self, label: str) -> None:
        if label.strip() and label.strip() != self.label():
            self.execute(rename(label.strip(), identifier(label)))

    def layers(self) -> list[QgsVectorLayer]:
        """The layers that can go out, top first."""
        return [la for la in self.project.layerTreeRoot().layerOrder() if is_exportable(la)]

    def linked(self, source: str) -> tuple[str, LayerLink] | None:
        """The identifier in the profile and the link of a QGIS layer, `None` when not ticked."""
        found = ((i, link) for i, link in self.draft.links.items() if link.source == source)
        return next(found, None)

    def missing(self) -> dict[str, LayerLink]:
        """The links whose layer has left the project."""
        here = {la.id() for la in self.layers()}
        return {i: link for i, link in self.draft.links.items() if link.source not in here}

    def _rank(self, layer: QgsVectorLayer) -> int:
        order = self.layers()
        return len(order) - order.index(layer)

    def _read(self, layer: QgsVectorLayer, layer_id: str, link: LayerLink) -> Described:
        place = Place(self._rank(layer), is_ours(self.draft))
        return describe(layer, layer_id, link, place)

    def _theme(self, sources: Mapping[str, str]) -> Command:
        """The main theme with these layers, given with their QGIS one, as QGIS stacks them."""
        place = {la.id(): rank for rank, la in enumerate(self.layers())}
        ids = sorted(sources, key=lambda i: place.get(sources[i], len(place)))
        return show_in_theme(MAIN_THEME, ids)

    def _sources(self) -> dict[str, str]:
        return {i: link.source for i, link in self.draft.links.items()}

    def tick(self, sources: Sequence[str], on: bool) -> None:
        """Takes layers in or out, as one gesture. A layer comes in with all its styles."""
        if on:
            free = [s for s in sources if self.linked(s) is None]
            self._add({s: self.project.mapLayer(s) for s in free})
            return
        held = [found[0] for found in map(self.linked, sources) if found]
        if held:
            self.execute(grouped("untick", [remove_layer(i) for i in held]))

    def _add(self, layers: Mapping[str, Any], names: Sequence[str] = ()) -> None:
        after, commands = self._sources(), []
        for source, layer in layers.items():
            if is_exportable(layer):
                new = identifier(layer.name(), after)
                after[new] = source
                link = LayerLink(source, style_links(names or style_names(layer)))
                commands.append(put_layer(self._read(layer, new, link).spec, link))
        if commands:
            self.execute(grouped("tick", [*commands, self._theme(after)]))

    def forget(self, layer_id: str) -> None:
        """Takes out a layer that has left the project."""
        self.execute(remove_layer(layer_id))

    def relink(self, source: str, link: LayerLink) -> None:
        """Changes how a ticked layer goes out."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held and layer is not None and link != held[1]:
            self.execute(put_layer(self._read(layer, held[0], link).spec, link))

    def set_styles(self, source: str, names: Sequence[str]) -> None:
        """The named styles that go out, the default one first; none takes the layer out."""
        held = self.linked(source)
        if not names:
            self.tick([source], False)
        elif held:
            self.relink(source, replace(held[1], styles=style_links(names, held[1].styles)))
        else:
            self._add({source: self.project.mapLayer(source)}, names)

    def needed(self, layer_id: str, draft: Draft | None = None) -> set[str]:
        """The attributes the styles of a layer read: without them GeoLeaf refuses the profile."""
        held = draft or self.draft
        styles = [layer_style_path(layer_id, s.id) for s in held.links[layer_id].styles]
        return {name for p in styles for name, _ in style_fields(content(held, p))}

    def _going(self, layer_id: str, draft: Draft) -> LayerLink:
        """The link of a layer, with the attributes its styles need."""
        link = draft.links[layer_id]
        if link.fields is None:
            return link
        needed = self.needed(layer_id, draft)
        return replace(link, fields=tuple(dict.fromkeys([*link.fields, *needed])))

    def weight(self, source: str) -> int | None:
        """The likely size of the data of a ticked layer, `None` when it cannot be told."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held is None or layer is None:
            return None
        link = self._going(held[0], self.draft)
        key = (source, link)
        if key not in self._weights:
            known = {f.name() for f in layer.fields()}
            added = len(self.needed(held[0]) - known)
            self._weights[key] = estimate(layer, link, self.project, added)
        return self._weights[key]

    def losses(self, source: str) -> dict[str, tuple[Loss, ...]]:
        """What each style of a ticked layer leaves behind, by its name in QGIS."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held is None or layer is None:
            return {}
        icons = is_ours(self.draft)
        return {link.name: r.lost for link, r in read_styles(layer, held[1].styles, icons)}

    def forget_weights(self) -> None:
        self._weights.clear()

    # The export

    def _read_again(self) -> tuple[Draft, list[DataJob]]:
        """The draft on what QGIS holds now, and the data to write."""
        links = self.draft.links
        if not links:
            raise NothingTickedError
        layers = {i: self.project.mapLayer(link.source) for i, link in links.items()}
        for i, layer in layers.items():
            if not is_exportable(layer):
                raise LayerMissingError(i)
        read = {i: self._read(layer, i, links[i]) for i, layer in layers.items()}
        specs = [found.spec for found in read.values()]
        theme = self._theme(self._sources())
        draft = grouped("read", [*map(put_layer, specs), put_icons(specs), theme]).apply(self.draft)
        bounds = extent_of(layers.values(), self.project)
        self.specs = specs
        jobs = [
            prepare(layer, Going(i, self._going(i, draft), read[i].computed), self.project)
            for i, layer in layers.items()
        ]
        return framed(draft, bounds) if bounds else draft, jobs

    def export(self, parent: Path, title: str, done: Done) -> ExportTask:
        """Starts the export in the background; `done` is called on the main thread."""
        held = self.draft
        draft, jobs = self._read_again()

        def finished(result: Exported | None, error: Exception | None) -> None:
            self._task = None
            if result is not None:
                self._keep(held, draft, result)
            done(result, error)

        sprite = sprite_of(self.specs)

        def work(report: Callable[[float], bool]) -> Exported:
            return export(Work(draft, jobs, sprite), parent, report)

        task = ExportTask(title, work, finished)
        self._task = task
        QgsApplication.taskManager().addTask(task)
        return task

    def _keep(self, held: Draft, read: Draft, result: Exported) -> None:
        """What the export read and measured, unless a gesture came since. Writes no project."""
        if self.draft is held:
            assets = result.profile.assets
            self.session = self.session.rebased(replace(read, assets=assets))

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
