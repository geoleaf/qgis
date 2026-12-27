# SPDX-License-Identifier: GPL-2.0-or-later
"""Asks the services what a visitor's browser will get, through the network settings of QGIS."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from qgis.core import QgsNetworkAccessManager
from qgis.PyQt.QtCore import QEventLoop, QTimer, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

PATIENCE = 8_000
"""Milliseconds left to all the services together."""
MAX_BODY = 8 << 20
_ORIGIN = "https://example.org"  # any site but the service's own
_GOOD = range(200, 300)


@dataclass(frozen=True)
class Answer:
    """What a service answered. `shared` says that a page of another site may read it."""

    ok: bool = False
    shared: bool = False
    kind: str = ""
    body: bytes = b""


def _request(url: str) -> QNetworkRequest:
    request = QNetworkRequest(QUrl(url))
    request.setRawHeader(b"Origin", _ORIGIN.encode())
    request.setAttribute(
        QNetworkRequest.Attribute.CacheLoadControlAttribute,
        QNetworkRequest.CacheLoadControl.AlwaysNetwork,
    )
    return request


def _read(reply: QNetworkReply) -> Answer:
    if not reply.isFinished() or reply.error() != QNetworkReply.NetworkError.NoError:
        return Answer()
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    allowed = bytes(reply.rawHeader(b"Access-Control-Allow-Origin")).decode("latin-1").strip()
    kind = str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader) or "")
    return Answer(
        status in _GOOD,
        allowed in ("*", _ORIGIN),
        kind.partition(";")[0].strip().lower(),
        bytes(reply.readAll()),
    )


def ask(addresses: Mapping[str, str], patience: int = PATIENCE) -> dict[str, Answer]:
    """Asks these addresses together, by name. One too slow or too heavy gives no answer. The
    window waits, and takes no click meanwhile."""
    if not addresses:
        return {}
    manager, loop, timer = QgsNetworkAccessManager.instance(), QEventLoop(), QTimer()
    replies = {name: manager.get(_request(url)) for name, url in addresses.items()}

    def settled() -> None:
        if all(reply.isFinished() for reply in replies.values()):
            loop.quit()

    for reply in replies.values():
        reply.finished.connect(settled)
        reply.downloadProgress.connect(
            lambda done, _whole, r=reply: r.abort() if done > MAX_BODY else None
        )
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(patience)
    if not all(reply.isFinished() for reply in replies.values()):
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    timer.stop()
    found = {name: _read(reply) for name, reply in replies.items()}
    for reply in replies.values():
        reply.finished.disconnect(settled)
        if not reply.isFinished():
            reply.abort()
        reply.deleteLater()
    return found
