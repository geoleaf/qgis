# SPDX-License-Identifier: GPL-2.0-or-later
"""The draft of the open project: what the tabs show, change and export.

One history holds every gesture. The draft is kept in the project file, written only when the user
changes something in the window: reading, showing or exporting never touches the project.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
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

from ..output.source import documents_at, mark_of, read_profile
from ..profile.advice import PRIVATE, judged
from ..profile.build import ProjectSpec, first_draft, order_layers, put_project
from ..profile.changes import Change, classes_differ, compare
from ..profile.checks import style_fields
from ..profile.commands import (
    Command,
    grouped,
    put_back,
    put_data,
    put_layer,
    put_link,
    remove_layer,
    rename,
)
from ..profile.compile import write_out
from ..profile.descriptor import load_descriptor
from ..profile.draft import DataAsset, Draft, content
from ..profile.findings import Issue, warning
from ..profile.icons import is_ours, put_icons, sprite_of
from ..profile.inspect_data import field_names
from ..profile.json_text import Json, as_object
from ..profile.open_draft import Opened
from ..profile.paths import (
    BASEMAPS_FILE,
    PROFILE_FILE,
    identifier,
    layer_config_path,
    layer_data_dir,
    layer_style_path,
)
from ..profile.session import Session, SnapshotError, from_snapshot, to_snapshot
from ..profile.spec import (
    BASEMAP,
    DATA,
    FLATGEOBUF,
    GEOJSON,
    IMAGE,
    SERVED,
    SETTINGS,
    STYLES,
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
from ..reader.ties import fits, tied
from .marks import Marks
from .readme_words import ReadmeText

SCOPE, KEY = "GeoLeafStudio", "/draft"
_WORLD = (-180.0, -60.0, 180.0, 75.0)
Done = Callable[[Exported | None, Exception | None], None]


class NothingTickedError(Exception):
    """An export was asked with no layer ticked."""


@dataclass(frozen=True)
class Again:
    """The draft on what QGIS holds now, the data to write, what is read, lost, or worth saying."""

    draft: Draft
    jobs: list[DataJob]
    specs: list[LayerSpec]
    lost: tuple[Loss, ...]
    noticed: list[Issue]


@dataclass(frozen=True)
class Foreseen:
    """What an export would change where it goes; `moved` when others wrote there since."""

    changes: list[Change]
    moved: bool


class Studio(QObject):  # type: ignore[misc]
    """The session on the project, and the links between its layers and the profile."""

    changed = pyqtSignal()
    reset = pyqtSignal()

    def __init__(self, project: QgsProject, marks: Marks | None = None) -> None:
        super().__init__()
        self.project = project
        self.marks = marks or Marks()
        self.unreadable = False
        self.specs: list[LayerSpec] = []
        self.lost: tuple[Loss, ...] = ()
        self.probe = Probe(project)
        self._weights: dict[tuple[str, LayerLink], int | None] = {}
        self._task: ExportTask | None = None
        self._profile: Opened | None = None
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
        return Session.start(self._new())

    def _new(self) -> Draft:
        label = self.project.title() or self.project.baseName() or self.tr("My map")
        return first_draft(label, _WORLD, [])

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

    def untied(self) -> dict[str, str]:
        """The names of the layers of the profile that no layer of QGIS gives, by identifier."""
        free = [i for i in self.draft.layer_ids() if i not in self.draft.links]
        return {i: str(content(self.draft, layer_config_path(i)).get("label") or i) for i in free}

    def is_opened(self, layer_id: str) -> bool:
        """Whether a layer comes from an opened profile: QGIS gives it only what is asked."""
        file = self.draft.files.get(layer_config_path(layer_id))
        return file is not None and file.opened

    def candidates(self, layer_id: str) -> list[Any]:
        """The layers of QGIS that could give a layer of the profile: free, and of its kind."""
        config = content(self.draft, layer_config_path(layer_id))
        return [la for la in self.layers() if self.linked(la.id()) is None and fits(la, config)]

    def tie(self, layer_id: str, source: str) -> None:
        """Ties a layer of the profile to a layer of QGIS, in the place of the one it had."""
        layer, held = self.project.mapLayer(source), self.draft.links.get(layer_id)
        if layer is None or not source:
            return
        if held is not None and not self.is_opened(layer_id):
            names = [s.name for s in held.styles if s.name in style_names(layer)]
            link = replace(held, source=source)
            if held.styles:
                known = style_links(names or style_names(layer)[:1], held.styles)
                link = replace(link, styles=known, fields=None)
        else:
            link = tied(layer, layer_id, self.draft)
        after = {**self.draft.links, layer_id: link}
        put = self._put(after, [layer_id]) if link.takes else [put_link(layer_id, link)]
        self.execute(grouped("tie", [*put, self._around(after)[1]], {"name": layer.name()}))

    def _rank(self, layer: QgsVectorLayer) -> int:
        order = self.layers()
        return len(order) - order.index(layer) + self._under()

    def _under(self) -> int:
        """The rank under which new layers would hide among those of an opened profile."""
        ranks = [
            f.base.get("zIndex")
            for f in map(self.draft.files.get, map(layer_config_path, self.draft.layer_ids()))
            if f is not None and f.opened
        ]
        return max((r for r in ranks if isinstance(r, int) and not isinstance(r, bool)), default=0)

    def _stacked(self, links: Mapping[str, LayerLink]) -> dict[str, LayerLink]:
        """These links, top layer first as in QGIS."""
        place = {la.id(): rank for rank, la in enumerate(self.layers())}
        return dict(sorted(links.items(), key=lambda li: place.get(li[1].source, len(place))))

    def _read(self, links: Mapping[str, LayerLink], only: Iterable[str]) -> dict[str, Described]:
        """Some of the layers as QGIS has them, `links` being all those of the profile."""
        sections = sections_of(self.project, links, self.tr("Other layers"))
        icons, out = is_ours(self.draft), {}
        for i in only:
            if links[i].format == BASEMAP or not links[i].takes:  # with the project, or not at all
                continue
            layer = self.project.mapLayer(links[i].source)
            place = Place(self._rank(layer), icons, sections[i].id)
            out[i] = describe(layer, i, links[i], place)
        return out

    def _around(self, links: Mapping[str, LayerLink]) -> tuple[ProjectSpec, Command]:
        """What the project says around these layers, and the change that takes it."""
        held = self._stacked({i: li for i, li in links.items() if not self.is_opened(i)})
        for i, link in held.items():
            layer = self.project.mapLayer(link.source)
            if layer is not None and link.styles:  # a theme can only name a style that goes out
                held[i] = replace(link, styles=tuple(styles_held(layer, link.styles)))
        spec = project_of(self.project, held, self.label(), self.tr("Other layers"))
        return spec, grouped("project", [order_layers(list(held)), put_project(spec)])

    def _put(self, links: Mapping[str, LayerLink], only: Iterable[str]) -> list[Command]:
        """The changes that take some of the layers from QGIS."""
        out = [put_link(i, links[i]) for i in only if links[i].format == BASEMAP]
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
                new = identifier(layer.name(), [*self._taken(), *fresh])
                fresh[new] = self._link(source, layer, names)
        if fresh:
            after = {**self.draft.links, **fresh}
            self.execute(grouped("tick", [*self._put(after, fresh), self._around(after)[1]]))

    def _taken(self) -> set[str]:
        basemaps = as_object(content(self.draft, BASEMAPS_FILE).get("basemaps"))
        theirs = basemaps if self.draft.files[PROFILE_FILE].opened else {}
        return {*self.draft.links, *self.draft.layer_ids(), *theirs}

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
            if not held[1].takes <= link.takes:  # what QGIS had given goes back
                there = self.origin()
                assets = {a.path: a for a in there.assets}
                leave = [put_back(held[0], there.documents, assets), put_link(held[0], link)]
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
        styles = [p for p in held.files if p.startswith(f"layers/{layer_id}/styles/")]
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
        if len(parts) > 1 and (link is None or DATA not in link.takes):
            return tuple(sorted(self._written_fields(parts[1])))
        if link is None or layer is None:
            return ()
        return tuple(layer.fields().at(i).name() for i in kept_fields(layer, link))

    def _written_fields(self, layer_id: str) -> set[str]:
        """The attributes of the data an opened profile came with."""
        folder = f"{layer_data_dir(layer_id)}/"
        assets = [a for p, a in self.draft.assets.items() if p.startswith(folder)]
        return {n for a in assets for n in field_names(a.summary) or ()}

    def weight(self, source: str) -> int | None:
        """The likely size of the data of a ticked layer, `None` when it cannot be told."""
        held, layer = self.linked(source), self.project.mapLayer(source)
        if held is None or layer is None or held[1].format not in (GEOJSON, FLATGEOBUF):
            return None
        if DATA not in held[1].takes:
            folder = f"{layer_data_dir(held[0])}/"
            return sum(a.size for p, a in self.draft.assets.items() if p.startswith(folder))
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
        if held is None or layer is None or not held[1].takes & {STYLES, SETTINGS}:
            return {}
        if held[1].format == IMAGE:
            return {"": image_config(layer)[1]}
        if held[1].format == BASEMAP:
            return {"": basemap_entry(held[0], layer)[1]}
        icons = is_ours(self.draft)
        gone = styles_gone(layer, held[1].styles)
        own = (*gone, *attributes_of(layer, held[1].fields)[1])
        if STYLES not in held[1].takes:
            return {"": own}
        read = read_link(layer, held[1], icons)[1]
        return {"": own, **{link.name: r.lost for link, r in read}}

    def forget_weights(self) -> None:
        self._weights.clear()

    # The export

    def sources_in(self, folder: Path) -> list[str]:
        """The ticked layers whose data QGIS reads from a folder: it cannot be replaced."""
        found, root = [], folder.resolve()
        for link in (li for li in self.draft.links.values() if li.takes):
            layer = self.project.mapLayer(link.source)
            if layer is None:
                continue
            parts = QgsProviderRegistry.instance().decodeUri(layer.providerType(), layer.source())
            path = parts.get("path")
            if path and Path(path).resolve().is_relative_to(root):
                found.append(layer.name())
        return found

    def again(self) -> Again:
        """The draft on what QGIS holds now."""
        if not self.draft.links and not self.draft.layer_ids():
            raise NothingTickedError
        links = {i: link for i, link in self.draft.links.items() if link.takes}
        layers = {i: self.project.mapLayer(link.source) for i, link in links.items()}
        for i, layer in layers.items():
            if not is_exportable(layer):
                raise LayerMissingError(i)
        read = self._read(links, self._stacked(links))
        specs = [found.spec for found in read.values()]
        around, change = self._around(links)
        steps = [*(put_layer(d.spec, d.link) for d in read.values()), put_icons(specs), change]
        if around.bounds is None and layers:
            drawn = [la for la in layers.values() if isinstance(la, QgsVectorLayer)]
            whole = ProjectSpec(bounds=extent_of(drawn or layers.values(), self.project))
            steps.append(put_project(whole))
        draft = grouped("read", steps).apply(self.draft)
        jobs = [
            prepare(layers[i], Going(i, self._going(i, draft), found.computed), self.project)
            for i, found in read.items()
            if found.link.format in (GEOJSON, FLATGEOBUF) and DATA in found.link.takes
        ]
        return Again(draft, jobs, specs, around.lost, self._behind(draft, read))

    def _behind(self, draft: Draft, read: Mapping[str, Described]) -> list[Issue]:
        """The styles kept from the profile whose classes are no longer those of QGIS: the data,
        taken again, would show in the wrong ones."""
        out = []
        for i, found in read.items():
            if STYLES in found.link.takes or DATA not in found.link.takes:
                continue
            for style in found.spec.styles if found.computed else ():
                path = layer_style_path(i, style.id)
                if classes_differ(content(draft, path), style.content):
                    out.append(warning("style-behind", path, (), found.spec.label))
        return out

    def services(self, draft: Draft) -> tuple[Issue, ...]:
        """What is wrong with the services of the images, where the map opens."""
        view: Any = as_object(content(draft, PROFILE_FILE).get("map")).get("bounds")
        try:
            (south, west), (north, east) = view
            place = ((west + east) / 2, (south + north) / 2)
        except (TypeError, ValueError):  # a profile opened from elsewhere may start otherwise
            place = (0.0, 0.0)
        links = {i: link for i, link in draft.links.items() if DATA in link.takes}
        return tuple(self.probe.look(links, place))

    def check(self) -> Validation:
        """Every finding on what an export would write now. The data is not written for that: what
        QGIS says of it stands in, with what the last export found."""
        read = self.again()
        draft = read.draft
        if self._task is None:  # an export under way reports on what it read itself
            self.specs, self.lost = read.specs, read.lost
        for job in read.jobs:
            draft = put_data(job.layer_id, self._foreseen(job, draft)).apply(draft)
        found = judged(draft, load_descriptor())
        return Validation((*found.issues, *read.noticed, *self.services(draft)))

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

    def foresee(self, path: Path) -> Foreseen:
        """What an export at this path would change there, and whether it moved since it was last
        written or opened from here."""
        there = documents_at(path)
        after = write_out(self.again().draft, load_descriptor())
        known = self.marks.of(path)
        return Foreseen(compare(there, after), bool(known) and known != mark_of(there))

    def export(self, to: Destination, title: str, done: Done) -> ExportTask:
        """Starts the export in the background; `done` is called on the main thread."""
        held, read = self.draft, self.again()
        draft, self.specs, self.lost = read.draft, read.specs, read.lost

        def finished(result: Exported | None, error: Exception | None) -> None:
            self._task = None
            if result is not None:
                self._keep(held, draft, result)
                self.marks.put(result.path, result.profile.bundle_file)
            done(result, error)

        words, sprite = ReadmeText().words(), sprite_of(self.specs)
        noticed = (*read.noticed, *self.services(draft))
        held_work = Work(draft, read.jobs, words, sprite, noticed)

        def work(report: Callable[[float], bool]) -> Exported:
            return export(held_work, to, report)

        task = ExportTask(title, work, finished)
        self.busy(task)
        QgsApplication.taskManager().addTask(task)
        return task

    def busy(self, task: ExportTask) -> None:
        """Keeps the work under way, so that it can be stopped."""
        self._task = task

    def freed(self) -> None:
        self._task = None

    def is_busy(self) -> bool:
        return self._task is not None

    def start_afresh(self) -> None:
        """Leaves the profile for an empty one; it can be undone."""
        fresh = self._new()
        self.execute(Command("new", lambda _: fresh))

    def take(self, layer_ids: Iterable[str], takes: frozenset[str]) -> None:
        """Says what layers of an opened profile take from QGIS."""
        for i in layer_ids:
            link = self.draft.links.get(i)
            if link is not None and self.is_opened(i):
                self.relink(link.source, replace(link, takes=takes))

    def remember(self, opened: Opened) -> None:
        """Keeps the profile just read: what a layer took from QGIS can go back to it."""
        self._profile = opened

    def origin(self) -> Opened:
        """The opened profile; read again when the project was closed since."""
        if self._profile is None or self._profile.origin != self.draft.origin:
            self._profile = read_profile(Path(self.draft.origin))
        return self._profile

    def _keep(self, held: Draft, read: Draft, result: Exported) -> None:
        """What the export read and measured, unless a gesture came since. Writes no project."""
        if self.draft is held:
            assets = result.profile.assets
            self.session = self.session.rebased(replace(read, assets=assets))

    def cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
