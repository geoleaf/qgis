# SPDX-License-Identifier: GPL-2.0-or-later
"""The draft of the open project: what the tabs show, change and export.

One history holds every gesture. The draft is kept in the project file, written only when the user
changes something in the window: reading, showing or exporting never touches the project.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsProject,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QObject, pyqtSignal

from ..profile.advice import PRIVATE, judged
from ..profile.build import ProjectSpec, first_draft, order_layers, put_project
from ..profile.checks import style_fields
from ..profile.commands import (
    Command,
    grouped,
    put_basemap_link,
    put_data,
    put_layer,
    remove_layer,
    rename,
)
from ..profile.descriptor import load_descriptor
from ..profile.draft import DataAsset, Draft, content
from ..profile.findings import Issue
from ..profile.icons import is_ours, put_icons, sprite_of
from ..profile.json_text import Json, as_object
from ..profile.paths import PROFILE_FILE, identifier, layer_style_path
from ..profile.session import Session, SnapshotError, from_snapshot, to_snapshot
from ..profile.spec import (
    BASEMAP,
    FLATGEOBUF,
    GEOJSON,
    IMAGE,
    SERVED,
    LayerLink,
    LayerSpec,
    Loss,
)
from ..profile.validate import Validation
from ..reader.data import DataJob, Going, estimate, kept_fields, prepare
from ..reader.form import attributes_of
from ..reader.layers import (
    Described,
    LayerMissingError,
    Place,
    data_file,
    describe,
    extent_of,
    is_exportable,
    read_link,
    style_links,
    style_names,
    styles_gone,
    styles_held,
)
from ..reader.probe import Probe
from ..reader.project import project_of, sections_of
from ..reader.services import basemap_entry, image_config, role_of_image
from ..reader.task import Destination, Exported, ExportTask, Work, export
from .readme_words import ReadmeText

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
        self.lost: tuple[Loss, ...] = ()
        self.probe = Probe(project)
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
        self.probe.forget()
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

    def _stacked(self, links: Mapping[str, LayerLink]) -> dict[str, LayerLink]:
        """These links, top layer first as in QGIS."""
        place = {la.id(): rank for rank, la in enumerate(self.layers())}
        return dict(sorted(links.items(), key=lambda li: place.get(li[1].source, len(place))))

    def _read(self, links: Mapping[str, LayerLink], only: Iterable[str]) -> dict[str, Described]:
        """Some of the layers as QGIS has them, `links` being all those of the profile."""
        sections = sections_of(self.project, links, self.tr("Other layers"))
        icons, out = is_ours(self.draft), {}
        for i in only:
            if links[i].format == BASEMAP:  # it comes with the project
                continue
            layer = self.project.mapLayer(links[i].source)
            place = Place(self._rank(layer), icons, sections[i].id)
            out[i] = describe(layer, i, links[i], place)
        return out

    def _around(self, links: Mapping[str, LayerLink]) -> tuple[ProjectSpec, Command]:
        """What the project says around these layers, and the change that takes it."""
        held = self._stacked(links)
        for i, link in held.items():
            layer = self.project.mapLayer(link.source)
            if layer is not None and link.styles:  # a theme can only name a style that goes out
                held[i] = replace(link, styles=tuple(styles_held(layer, link.styles)))
        spec = project_of(self.project, held, self.label(), self.tr("Other layers"))
        return spec, grouped("project", [order_layers(list(held)), put_project(spec)])

    def _put(self, links: Mapping[str, LayerLink], only: Iterable[str]) -> list[Command]:
        """The changes that take some of the layers from QGIS."""
        out = [put_basemap_link(i, links[i]) for i in only if links[i].format == BASEMAP]
        return out + [put_layer(d.spec, d.link) for d in self._read(links, only).values()]

    def tick(self, sources: Sequence[str], on: bool) -> None:
        """Takes layers in or out, as one gesture. A layer comes in with all its styles."""
        if on:
            free = [s for s in sources if self.linked(s) is None]
            self._add({s: self.project.mapLayer(s) for s in free})
            return
        held = [found[0] for found in map(self.linked, sources) if found]
        if held:
            left = {i: link for i, link in self.draft.links.items() if i not in held}
            around = self._around(left)[1]
            self.execute(grouped("untick", [*map(remove_layer, held), around]))

    def _add(self, layers: Mapping[str, Any], names: Sequence[str] = ()) -> None:
        fresh: dict[str, LayerLink] = {}
        for source, layer in layers.items():
            if is_exportable(layer):
                new = identifier(layer.name(), [*self.draft.links, *fresh])
                fresh[new] = self._link(source, layer, names)
        if fresh:
            after = {**self.draft.links, **fresh}
            self.execute(grouped("tick", [*self._put(after, fresh), self._around(after)[1]]))

    def _link(self, source: str, layer: Any, names: Sequence[str]) -> LayerLink:
        """How a layer first goes out: at its address when GeoLeaf will read it there."""
        if isinstance(layer, QgsRasterLayer):
            return LayerLink(source, (), format=role_of_image(layer))
        served = self.probe.copied_because(layer) == ""
        styles = style_links(names or style_names(layer))
        return LayerLink(source, styles, format=SERVED if served else GEOJSON)

    def copied_because(self, source: str) -> str | None:
        """Why the features of a ticked layer cannot be read at their service: `""` when they can,
        `None` when they have none."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        why = self.probe.copied_because(layer)
        if why == "" and held:
            served = read_link(layer, replace(held[1], format=SERVED), icons=False)[0]
            return "" if served.format == SERVED else "style"
        return why

    def forget(self, layer_id: str) -> None:
        """Takes out a layer that has left the project."""
        self.execute(remove_layer(layer_id))

    def relink(self, source: str, link: LayerLink) -> None:
        """Changes how a ticked layer goes out."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held and layer is not None and link != held[1]:
            after = {**self.draft.links, held[0]: link}
            moved = link.format != held[1].format and BASEMAP in (link.format, held[1].format)
            leave = [remove_layer(held[0])] if moved else []
            changes = [*leave, *self._put(after, [held[0]]), self._around(after)[1]]
            self.execute(grouped("put-layer", changes))

    def rename_style(self, source: str, before: str, after: str) -> None:
        """Follows a style renamed in QGIS: it is the same one, and no gesture to undo."""
        held = self.linked(source)
        if held is None or before not in {s.name for s in held[1].styles}:
            return
        styles = tuple(replace(s, name=after) if s.name == before else s for s in held[1].styles)
        links = {**self.draft.links, held[0]: replace(held[1], styles=styles)}
        self._move(self.session.rebased(replace(self.draft, links=links)))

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

    def attributes(self, path: str) -> tuple[str, ...]:
        """The attributes that go out with the layer a file belongs to."""
        parts = path.split("/")
        link = self.draft.links.get(parts[1]) if parts[0] == "layers" and len(parts) > 1 else None
        layer = self.project.mapLayer(link.source) if link else None
        if link is None or layer is None:
            return ()
        return tuple(layer.fields().at(i).name() for i in kept_fields(layer, link))

    def weight(self, source: str) -> int | None:
        """The likely size of the data of a ticked layer, `None` when it cannot be told."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held is None or layer is None or held[1].format not in (GEOJSON, FLATGEOBUF):
            return None
        link = self._going(held[0], self.draft)
        key = (source, link)
        if key not in self._weights:
            known = {f.name() for f in layer.fields()}
            added = len(self.needed(held[0]) - known)
            self._weights[key] = estimate(layer, link, self.project, added)
        return self._weights[key]

    def losses(self, source: str) -> dict[str, tuple[Loss, ...]]:
        """What a ticked layer leaves behind: under no name what is its own, then by style."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held is None or layer is None:
            return {}
        if held[1].format == IMAGE:
            return {"": image_config(layer)[1]}
        if held[1].format == BASEMAP:
            return {"": basemap_entry(held[0], layer)[1]}
        icons = is_ours(self.draft)
        gone = styles_gone(layer, held[1].styles)
        own = (*gone, *attributes_of(layer, held[1].fields)[1])
        read = read_link(layer, held[1], icons)[1]
        return {"": own, **{link.name: r.lost for link, r in read}}

    def forget_weights(self) -> None:
        self._weights.clear()

    # The export

    def sources_in(self, folder: Path) -> list[str]:
        """The ticked layers whose data QGIS reads from a folder: it cannot be replaced."""
        found, root = [], folder.resolve()
        for link in self.draft.links.values():
            layer = self.project.mapLayer(link.source)
            if layer is None:
                continue
            parts = QgsProviderRegistry.instance().decodeUri(layer.providerType(), layer.source())
            path = parts.get("path")
            if path and Path(path).resolve().is_relative_to(root):
                found.append(layer.name())
        return found

    def _read_again(self) -> tuple[Draft, list[DataJob], list[LayerSpec], tuple[Loss, ...]]:
        """The draft on what QGIS holds now, the data to write, and what is read or lost."""
        links = self.draft.links
        if not links:
            raise NothingTickedError
        layers = {i: self.project.mapLayer(link.source) for i, link in links.items()}
        for i, layer in layers.items():
            if not is_exportable(layer):
                raise LayerMissingError(i)
        read = self._read(links, self._stacked(links))
        specs = [found.spec for found in read.values()]
        around, change = self._around(links)
        steps = [*(put_layer(d.spec, d.link) for d in read.values()), put_icons(specs), change]
        if around.bounds is None:
            drawn = [la for la in layers.values() if isinstance(la, QgsVectorLayer)]
            whole = ProjectSpec(bounds=extent_of(drawn or layers.values(), self.project))
            steps.append(put_project(whole))
        draft = grouped("read", steps).apply(self.draft)
        jobs = [
            prepare(layer, Going(i, self._going(i, draft), read[i].computed), self.project)
            for i, layer in layers.items()
            if i in read and read[i].link.format in (GEOJSON, FLATGEOBUF)
        ]
        return draft, jobs, specs, around.lost

    def services(self, draft: Draft) -> tuple[Issue, ...]:
        """What is wrong with the services of the images, where the map opens."""
        view = as_object(content(draft, PROFILE_FILE).get("map")).get("bounds")
        (south, west), (north, east) = view or ((0, 0), (0, 0))
        return tuple(self.probe.look(draft.links, ((west + east) / 2, (south + north) / 2)))

    def check(self) -> Validation:
        """Every finding on what an export would write now. The data is not written for that: what
        QGIS says of it stands in, with what the last export found."""
        draft, jobs, specs, lost = self._read_again()
        if self._task is None:  # an export under way reports on what it read itself
            self.specs, self.lost = specs, lost
        for job in jobs:
            draft = put_data(job.layer_id, self._foreseen(job, draft)).apply(draft)
        found = judged(draft, load_descriptor())
        return Validation((*found.issues, *self.services(draft)))

    def _foreseen(self, job: DataJob, draft: Draft) -> DataAsset:
        path = data_file(job.layer_id, job.link)
        measured = draft.assets.get(path)
        names = [*(job.fields.at(i).name() for i in job.kept), *(c.name for c in job.computed)]
        summary: Json = {
            **((measured.summary if measured else None) or {}),
            "count": job.count,
            "fields": [{"name": name, "values": []} for name in names],
            "fieldsOmitted": 0,
        }
        private = as_object(summary.get(PRIVATE))
        summary[PRIVATE] = {name: count for name, count in private.items() if name in names}
        size = measured.size if measured else self.weight(job.link.source) or 0
        return DataAsset(path, size, summary=summary)

    def export(self, to: Destination, title: str, done: Done) -> ExportTask:
        """Starts the export in the background; `done` is called on the main thread."""
        held = self.draft
        draft, jobs, self.specs, self.lost = self._read_again()

        def finished(result: Exported | None, error: Exception | None) -> None:
            self._task = None
            if result is not None:
                self._keep(held, draft, result)
            done(result, error)

        words, sprite = ReadmeText().words(), sprite_of(self.specs)
        held_work = Work(draft, jobs, words, sprite, self.services(draft))

        def work(report: Callable[[float], bool]) -> Exported:
            return export(held_work, to, report)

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
