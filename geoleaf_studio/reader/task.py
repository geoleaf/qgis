# SPDX-License-Identifier: GPL-2.0-or-later
"""The export, away from the main thread: data, documents, then one move into place."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from qgis.core import QgsTask

from ..output.folder import settle, staging, write_documents
from ..profile.commands import put_data
from ..profile.compile import Compiled, compile_profile
from ..profile.descriptor import load_descriptor
from ..profile.draft import Draft
from .data import CancelledError, DataJob, write

_LAST_WAIT = 5000  # milliseconds


@dataclass(frozen=True)
class Exported:
    """What an export wrote, and where."""

    path: Path
    profile: Compiled


def _share(report: Callable[[float], bool], start: int, total: int) -> Callable[[int], bool]:
    """Counts the features of one layer as a share of the whole export."""
    return lambda done: report(min((start + done) / total, 1) * 95)


def export(
    draft: Draft, jobs: Sequence[DataJob], parent: Path, report: Callable[[float], bool]
) -> Exported:
    """Writes the profile in a new folder of `parent`. `report` gets the share done, 0 to 100."""
    total = sum(job.count for job in jobs) or 1
    with staging(parent) as folder:
        before = 0
        for job in jobs:
            asset = write(job, folder, _share(report, before, total))
            draft = put_data(job.layer_id, asset).apply(draft)
            before += job.count
        profile = compile_profile(draft, load_descriptor())
        write_documents(folder, profile)
        if not report(99):
            raise CancelledError
        settle(folder, parent / draft.id)
    return Exported(parent / draft.id, profile)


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

    def _report(self, share: float) -> bool:
        self.setProgress(share)
        return not self.isCanceled()

    def abandon(self) -> None:
        """Stops the work and forgets who asked: the plugin is going away."""
        self._done = lambda *_: None
        self.cancel()
        self.waitForFinished(_LAST_WAIT)

    def run(self) -> bool:
        try:
            self._result = self._work(self._report)
        except Exception as error:
            self._error = error
            return False
        return True

    def finished(self, _ok: bool) -> None:
        self._done(self._result, self._error)
