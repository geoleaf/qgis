# SPDX-License-Identifier: GPL-2.0-or-later
"""The export, away from the main thread: data, documents, then one move into place."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from time import monotonic

from qgis.core import QgsTask
from qgis.PyQt.QtCore import QCoreApplication, QEventLoop

from ..output.archive import pack
from ..output.folder import (
    Held,
    TargetBusyError,
    TargetExistsError,
    look_at_file,
    settle,
    staging,
    write_documents,
    write_text,
)
from ..profile.advice import released
from ..profile.commands import put_data
from ..profile.compile import Compiled, compile_profile
from ..profile.descriptor import load_descriptor
from ..profile.draft import Draft
from ..profile.findings import Issue
from ..profile.icons import SPRITE
from ..profile.paths import README_FILE
from ..profile.readme import ReadmeWords, readme
from ..profile.spec import Loss
from ..profile.validate import Validation
from .data import CancelledError, DataJob, write

_LAST_WAIT = 5  # seconds
_PAUSE = 0.02


@dataclass(frozen=True)
class Work:
    """What an export has to write: the draft, the data of its layers, its icons; and what was
    noticed on the way there."""

    draft: Draft
    jobs: Sequence[DataJob]
    words: ReadmeWords
    sprite: str = ""
    noticed: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class Destination:
    """Where the profile goes: a folder, or an archive. `agreed` is what the user accepted to
    replace there."""

    path: Path
    zipped: bool = False
    agreed: Held | None = None


@dataclass(frozen=True)
class Exported:
    """What an export wrote, and where. `lost` is what only the features could tell, by layer and
    style."""

    path: Path
    profile: Compiled
    lost: Mapping[tuple[str, str], tuple[Loss, ...]] = field(default_factory=dict)


def _share(report: Callable[[float], bool], start: int, total: int) -> Callable[[int], bool]:
    """Counts the features of one layer as a share of the whole export."""
    return lambda done: report(min((start + done) / total, 1) * 95)


def export(work: Work, to: Destination, report: Callable[[float], bool]) -> Exported:
    """Writes the profile at its destination. `report` gets the share done, 0 to 100."""
    draft, jobs = work.draft, work.jobs
    total = sum(job.count for job in jobs) or 1
    with staging(to.path.parent) as stage:
        folder, before = stage / draft.id, 0
        folder.mkdir()
        for job in jobs:
            asset = write(job, folder, _share(report, before, total))
            draft = put_data(job.layer_id, asset).apply(draft)
            before += job.count
        profile = released(compile_profile(draft, load_descriptor()))
        found = Validation((*profile.validation.issues, *work.noticed))
        profile = replace(profile, validation=found)
        write_documents(folder, profile)
        write_text((stage if to.zipped else folder) / README_FILE, readme(profile, work.words))
        if work.sprite and SPRITE in profile.assets:
            write_text(folder / SPRITE, work.sprite)
        _deliver(stage, folder, to, lambda: report(99))
    lost = {(job.layer_id, c.style): c.lost() for job in jobs for c in job.computed if c.lost()}
    return Exported(to.path, profile, lost)


def _deliver(stage: Path, folder: Path, to: Destination, go_on: Callable[[], bool]) -> None:
    """The last step, all or nothing."""
    if not go_on():
        raise CancelledError
    if not to.zipped:
        settle(folder, to.path, to.agreed)
        return
    with staging(to.path.parent) as beside:
        archive = beside / to.path.name
        if not pack(stage, archive, go_on):
            raise CancelledError
        if look_at_file(to.path) != to.agreed:
            raise TargetExistsError(to.path)
        try:
            archive.replace(to.path)
        except OSError as error:
            raise TargetBusyError(to.path) from error


class ExportTask(QgsTask):  # type: ignore[misc]
    """Runs the export in the background. QGIS falls with an exception that leaves `run`: each is
    kept for `finished`, which runs on the main thread and hands it to `done`."""

    def __init__(
        self,
        title: str,
        work: Callable[[Callable[[float], bool]], Exported],
        done: Callable[[Exported | None, Exception | None], None],
    ) -> None:
        super().__init__(title, QgsTask.Flag.CanCancel)
        self._work = work
        self._done = done
        self._result: Exported | None = None
        self._error: Exception | None = None
        self._started, self._ended = Event(), Event()

    def _report(self, share: float) -> bool:
        self.setProgress(share)
        return not self.isCanceled()

    def abandon(self) -> None:
        """Stops the work and forgets who asked: the plugin is going away."""
        self._done = lambda *_: None
        self.cancel()
        end = monotonic() + _LAST_WAIT
        while self._started.is_set() and not self._ended.wait(_PAUSE) and monotonic() < end:
            # An expression that reads another layer waits for this thread: it must live on.
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def run(self) -> bool:
        self._started.set()
        try:
            self._result = self._work(self._report)
        except Exception as error:
            self._error = error
            return False
        finally:
            self._ended.set()
        return True

    def finished(self, _ok: bool) -> None:
        self._done(self._result, self._error)
