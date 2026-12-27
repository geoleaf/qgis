# SPDX-License-Identifier: GPL-2.0-or-later
"""The export, away from the main thread: data, documents, then one move into place."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any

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
from ..output.memory import Seen, see
from ..output.publish import Sent, Terms, send
from ..output.sftp import Client
from ..output.source import OpenCancelledError, OriginChangedError, copy_assets, texts_at
from ..profile.advice import released
from ..profile.commands import put_data
from ..profile.compile import Compiled, compile_profile
from ..profile.descriptor import load_descriptor
from ..profile.draft import DataAsset, Draft
from ..profile.findings import Issue
from ..profile.icons import SPRITE
from ..profile.paths import README_FILE
from ..profile.publish import published
from ..profile.readme import ReadmeWords, readme
from ..profile.spec import Loss
from ..profile.validate import Validation
from .data import CancelledError, DataJob, write
from .layers import data_file

_LAST_WAIT = 5  # seconds
_PAUSE = 0.02
WRITTEN = 30
"""The share of a sending, 0 to 100, at which the profile is written and begins to go."""


@dataclass(frozen=True)
class Kept:
    """The data of a layer as it was written before, and still is."""

    asset: DataAsset
    file: Path


@dataclass(frozen=True)
class Work:
    """What an export has to write: the draft, the data of its layers, its icons; what was
    noticed on the way there, and the data that needs no second writing, by layer."""

    draft: Draft
    jobs: Sequence[DataJob]
    words: ReadmeWords
    sprite: str = ""
    noticed: tuple[Issue, ...] = ()
    kept: Mapping[str, Kept] = field(default_factory=dict)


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
    sent: Sent | None = None


@dataclass(frozen=True)
class Shipping:
    """Where a profile is sent, and what the user accepted to replace there."""

    client: Client
    terms: Terms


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
            kept = work.kept.get(job.layer_id)
            share = _share(report, before, total)
            asset = _again(kept, folder) if kept else write(job, folder, share)
            draft = put_data(job.layer_id, asset).apply(draft)
            before += job.count
        profile = released(compile_profile(draft, load_descriptor()))
        found = Validation((*profile.validation.issues, *work.noticed))
        profile = replace(profile, validation=found)
        texts = _take_along(work, profile, folder, lambda: report(97))
        same = write_documents(folder, profile, texts) and not jobs
        page = folder / README_FILE
        if same and README_FILE in texts:
            page.write_bytes(texts[README_FILE])
        else:
            write_text(page, readme(profile, work.words))
        if work.sprite and SPRITE in profile.assets:
            write_text(folder / SPRITE, work.sprite)
        profile = replace(profile, assets=_sealed(profile.assets, folder))
        _deliver(stage, folder, to, lambda: report(99))
    lost = {(job.layer_id, c.style): c.lost() for job in jobs for c in job.computed if c.lost()}
    return Exported(to.path, profile, lost)


def _again(kept: Kept, folder: Path) -> DataAsset:
    """Puts back data written before, without a copy where the disk allows it."""
    target = folder / kept.asset.path
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(kept.file, target)
    except OSError:
        shutil.copyfile(kept.file, target)
    return kept.asset


def ship(work: Work, to: Shipping, report: Callable[[float], bool]) -> tuple[Exported, Seen]:
    """Writes the profile in a temporary folder, then sends it. Gives, with what went out, the
    profile as the server holds it: the data has other names there."""
    with tempfile.TemporaryDirectory(prefix="geoleaf-", ignore_cleanup_errors=True) as near:
        here = Path(near) / "profile" / work.draft.id
        here.parent.mkdir()
        done = export(work, Destination(here), lambda share: report(share * WRITTEN / 100))
        out = published(done.profile)
        there = Path(near) / "sent" / work.draft.id
        for name, source in out.files.items():
            (there / name).parent.mkdir(parents=True, exist_ok=True)
            (here / source).rename(there / name)
        write_documents(there, out.profile, texts_at(here))
        write_text(there / README_FILE, readme(out.profile, work.words))
        if not report(WRITTEN):
            raise CancelledError
        sent = send(
            to.client, there, to.terms, lambda s: report(WRITTEN + s * (100 - WRITTEN) / 100)
        )
        digests = {a.path: a.digest for a in out.profile.assets.values()}
        seen = replace(see(there, done.profile.id, "", digests), path=sent.address)
    return replace(done, sent=sent), seen


def _sealed(assets: Mapping[str, DataAsset], folder: Path) -> dict[str, DataAsset]:
    """The files as they were written: one replaced elsewhere will be known by its digest."""
    out = {}
    for path, asset in assets.items():
        with (folder / path).open("rb") as file:
            out[path] = replace(asset, digest=hashlib.file_digest(file, "sha256").hexdigest())
    return out


def _take_along(
    work: Work, profile: Compiled, folder: Path, go_on: Callable[[], bool]
) -> dict[str, bytes]:
    """Copies the files of the opened profile that nothing replaces; gives its texts."""
    origin = work.draft.origin
    if not origin:
        return {}
    written = {data_file(job.layer_id, job.link) for job in work.jobs}
    ours = {SPRITE} if work.sprite else set()
    wanted = {p: a for p, a in profile.assets.items() if p not in written | ours}
    try:
        copy_assets(Path(origin), wanted, folder, go_on)
        return texts_at(Path(origin))
    except OpenCancelledError as error:
        raise CancelledError from error
    except OSError as error:
        raise OriginChangedError(origin) from error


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
    """Runs an export, or an opening, in the background. QGIS falls with an exception that leaves
    `run`: each is kept for `finished`, which runs on the main thread and hands it to `done`."""

    def __init__(
        self,
        title: str,
        work: Callable[[Callable[[float], bool]], Any],
        done: Callable[[Any, Exception | None], None],
    ) -> None:
        super().__init__(title, QgsTask.Flag.CanCancel)
        self._work = work
        self._done = done
        self._result: Any = None
        self._error: Exception | None = None
        self._started, self._ended = Event(), Event()

    def _report(self, share: float) -> bool:
        self.setProgress(share)
        return not self.isCanceled()

    def forget(self) -> None:
        """Stops the work without waiting; nobody hears of its end."""
        self._done = lambda *_: None
        self.cancel()

    def abandon(self) -> None:
        """Stops the work and forgets who asked: the plugin is going away."""
        self.forget()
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
        # Stopped before its turn came, it has nothing to say: that is no success.
        never = CancelledError() if not self._started.is_set() else None
        self._done(self._result, self._error or never)
