# SPDX-License-Identifier: GPL-2.0-or-later
"""Opening a profile into the draft, as one gesture that can be undone.

A profile this draft wrote comes back into it: what was changed elsewhere becomes settings of the
user. Any other takes the place of the draft, and QGIS gives it nothing until it is asked to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QObject

from ..output.source import OpenRefusedError, read_profile
from ..profile.changes import ADDED, Change
from ..profile.commands import Command
from ..profile.compile import Compiled, bundle_of, write_out
from ..profile.descriptor import load_descriptor
from ..profile.findings import Issue
from ..profile.merge import Merged, Sides, merged_onto
from ..profile.open_draft import Opened, SetAside, is_of, opened_draft
from ..profile.paths import PROFILE_FILE
from ..profile.retired import check_retired
from ..profile.validate import Validation
from ..reader.layers import LayerMissingError
from ..reader.task import ExportTask
from ..reader.ties import suggested
from .change_words import ChangeText
from .issues import IssueText
from .studio import Studio


@dataclass(frozen=True)
class Welcome:
    """What an opening did: `merged` tells the two sides apart, for a profile written here;
    `readme` that its README is not the one written here; `retired` the settings GeoLeaf removed."""

    label: str
    layers: int
    tied: int
    aside: tuple[SetAside, ...]
    merged: Merged | None = None
    readme: bool = False
    retired: tuple[Issue, ...] = ()


Done = Callable[[Welcome | None, Exception | None], None]


def _as_read(opened: Opened) -> Compiled:
    """An opened profile, as if it had just been written."""
    held, assets = PROFILE_FILE in opened.documents, {a.path: a for a in opened.assets}
    bundle = bundle_of(opened.id, opened.documents)[0] if held else ""
    return Compiled(opened.id, opened.documents, bundle, "", assets, Validation(()))


def take(studio: Studio, opened: Opened) -> Welcome:
    """Puts an opened profile in the draft."""
    before, merged = studio.draft, None
    if is_of(before, opened):
        held = write_out(before, load_descriptor())
        try:
            fresh = write_out(studio.again().draft, load_descriptor())
        except LayerMissingError:
            fresh = held
        seen = studio.memory.of(Path(opened.origin), opened.id, studio.project.fileName())
        sides = Sides(held, fresh, seen.documents, seen.digests) if seen else Sides(held, fresh)
        merged = merged_onto(before, opened, sides)
        draft = merged.draft
    else:
        draft = opened_draft(opened)
        draft = replace(draft, links=suggested(studio.layers(), draft, before.links))
    studio.remember(opened)
    studio.execute(Command("open", lambda _: draft, {"name": opened.id}))
    readme = studio.recall(Path(opened.origin), _as_read(opened), opened=True)
    ids = draft.layer_ids()
    count = sum(i in draft.links for i in ids)
    retired = tuple(check_retired(opened.documents))
    return Welcome(studio.label(), len(ids), count, opened.aside, merged, readme, retired)


def open_profile(studio: Studio, path: Path, title: str, done: Done) -> ExportTask:
    """Reads a profile in the background, then takes it in the draft."""
    asked = studio.draft

    def finished(opened: Opened | None, error: Exception | None) -> None:
        studio.freed()
        if opened is None:
            done(None, error)
        elif studio.draft is not asked:
            done(None, OpenRefusedError("meanwhile"))
        else:
            done(take(studio, opened), None)

    def work(report: Callable[[float], bool]) -> Opened:
        return read_profile(path, lambda: report(50))

    task = ExportTask(title, work, finished)
    studio.busy(task)
    QgsApplication.taskManager().addTask(task)
    return task


class OpeningText(QObject):  # type: ignore[misc]
    """What the window says of an opening."""

    def refused(self, error: Exception | None) -> str:
        known = {
            "missing": self.tr("it is no longer there"),
            "no-profile": self.tr("it holds no profile.json"),
            "several-profiles": self.tr("it holds several profiles: open one of them"),
            "not-a-zip": self.tr("this is not a zip archive"),
            "too-many-entries": self.tr("it holds too many files"),
            "too-large": self.tr("it is larger than GeoLeaf takes"),
            "ratio": self.tr("a file in it unpacks out of measure"),
            "encrypted": self.tr("it is locked by a password"),
            "method": self.tr("a file in it is packed in a way that is not accepted"),
            "corrupt": self.tr("it is damaged"),
            "meanwhile": self.tr("the profile was changed in the meantime"),
        }
        why = error.why if isinstance(error, OpenRefusedError) else ""
        reason = known.get(why) or (str(error) if error else self.tr("cancelled"))
        return str(self.tr("Not opened: {reason}.")).format(reason=reason)

    def _aside(self, aside: tuple[SetAside, ...]) -> list[str]:
        known = {
            "not-in-profile": self.tr("not a file of a profile"),
            "unsafe-path": self.tr("leads out of the profile"),
            "link": self.tr("a link, not a file"),
            "duplicate": self.tr("there twice"),
            "invalid-json": self.tr("cannot be read"),
            "not-sanitized": self.tr("an icon that does more than draw"),
        }
        if not aside:
            return []
        lines = [f"• {a.path[:200]} — {known.get(a.why, a.why)}" for a in aside[:_SHOWN]]
        more = [f"… +{len(aside) - _SHOWN}"] if len(aside) > _SHOWN else []
        return [str(self.tr("Left aside:")), *lines, *more]

    def _sides(self, merged: Merged) -> list[str]:
        """What was changed elsewhere, what is only here, and what QGIS decides."""
        words, lines = ChangeText(self), []
        if merged.kept:
            lines += [str(self.tr("Changed elsewhere, and kept:")), *words.listed(merged.kept)]
        else:
            lines.append(str(self.tr("Nothing was changed in it elsewhere.")))
        if merged.mine:
            text = self.tr("Changed on both sides: your settings stay:")
            lines += [str(text), *words.listed(merged.mine)]
        if merged.left:
            text = self.tr("Changed elsewhere, but given by QGIS: the next export replaces it:")
            lines += [str(text), *words.listed(merged.left)]
        if merged.here:
            lines.append(str(self.tr("Only in this project; the next export adds it:")))
            lines += words.listed([Change(p, ADDED) for p in merged.here])
        return lines

    def welcome(self, done: Welcome) -> str:
        """What was opened, and what the user can do from there."""
        head = str(self.tr("“{name}” opened: {count} layer(s), {tied} tied to this project."))
        lines = [head.format(name=done.label, count=done.layers, tied=done.tied)]
        if done.merged is not None:
            lines += self._sides(done.merged)
        else:
            lines.append(
                str(
                    self.tr(
                        "Nothing in it changes until you say, in the Layers tab, what each layer "
                        "takes from QGIS."
                    )
                )
            )
        if done.readme:
            text = self.tr(
                "Its README.md holds something else than the plugin writes: a change replaces it."
            )
            lines.append(str(text))
        lines += [f"• {IssueText(self).of(issue)}" for issue in done.retired]
        return "\n".join([*lines, *self._aside(done.aside)])


_SHOWN = 8
