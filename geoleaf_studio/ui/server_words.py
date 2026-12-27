# SPDX-License-Identifier: GPL-2.0-or-later
"""What the window says of a server: its key, what it holds, what went wrong."""

from __future__ import annotations

from qgis.PyQt.QtCore import QObject

from ..output.publish import LateError, MovedError, NotProfileError, Sent, There
from ..output.sftp import (
    AddressError,
    ClientMissingError,
    CommandError,
    CutError,
    HostKey,
    KeyChangedError,
    KeyRevokedError,
    KeyUnknownError,
    RefusedError,
    ServerError,
    UnreachableError,
    WayUnknownError,
)
from .numbers import size_text

_NAMED = 5


class ServerText(QObject):  # type: ignore[misc]
    """The words, in the language of QGIS."""

    def key(self, key: HostKey) -> str:
        text = self.tr(
            "The server {host} is not known on this computer. Its key is:\n\n{key}\n\nCompare it"
            " with the one its administrator gives. Is it the same?"
        )
        return str(text).format(host=key.hop, key=key.fingerprint)

    def question(self, there: There, address: str, last: str) -> str:
        """Asks before a profile of the server is replaced."""
        text = self.tr("Replace the profile “{name}” at {address}?")
        lines = [str(text).format(name=there.label, address=address)]
        if not last:
            lines.append(str(self.tr("It was not sent from this computer.")))
        elif last != there.digest:
            lines.append(
                str(self.tr("It has changed since it was last sent from here: that work goes."))
            )
        return "\n\n".join(lines)

    def sent(self, sent: Sent) -> list[str]:
        """What a sending did."""
        text = self.tr("Sent to {address}: {count} file(s), {size}")
        size = size_text(sent.size)
        lines = [str(text).format(address=sent.address, count=sent.files, size=size)]
        if sent.spared:
            text = self.tr("{count} file(s) already there, not sent again")
            lines.append(str(text).format(count=sent.spared))
        if sent.unread:
            text = self.tr("Left on the server, no longer read by the map: {files}")
            shown = ", ".join(sent.unread[:_NAMED]) + (" …" if len(sent.unread) > _NAMED else "")
            lines.append(str(text).format(files=shown))
        return lines

    def refused(self, error: ServerError) -> str:
        """Why a server could not be used."""
        if isinstance(error, AddressError):
            return self._field(error.reason)
        text = {**self._keys(), **self._ways()}.get(
            type(error), self.tr("The sending failed: {reason}")
        )
        return str(text).format(reason=error.reason)

    def _keys(self) -> dict[type[ServerError], str]:
        return {
            KeyChangedError: self.tr(
                "The server does not show the key it had: nothing was sent. Another server may be"
                " answering in its place; ask its administrator before anything else."
            ),
            KeyRevokedError: self.tr(
                "The key of this server is revoked on this computer: nothing was sent."
            ),
            KeyUnknownError: self.tr("The key of the server was not accepted: nothing was sent."),
            WayUnknownError: self.tr(
                "Your SSH settings go through a server never seen on this computer ({reason})."
                " Connect to it once with ssh, or write it under “Through the server”."
            ),
            RefusedError: self.tr(
                "The server refused your SSH key ({reason}). A key with a passphrase must be in the"
                " SSH agent; passwords are not supported."
            ),
        }

    def _ways(self) -> dict[type[ServerError], str]:
        return {
            ClientMissingError: self.tr(
                "OpenSSH is not on this computer: add it from the optional features of the system."
            ),
            UnreachableError: self.tr(
                "No connection to the server ({reason}). The map in service is whole; check the"
                " network or the VPN, then send again."
            ),
            CutError: self.tr("Sending stopped: the map in service has not changed."),
            LateError: self.tr(
                "The new map is in service, but the sending did not reach its end ({reason}). Send"
                " again to finish."
            ),
            MovedError: self.tr(
                "Someone else has just published at {reason}: their profile was left alone."
            ),
            NotProfileError: self.tr(
                "{reason} holds something else than a profile: it was left alone."
            ),
            CommandError: self.tr(
                "The server refused to write ({reason}). The map in service is whole."
            ),
        }

    def _field(self, name: str) -> str:
        known = {
            "host": self.tr("The host is a name or an address, without anything else."),
            "user": self.tr("The user holds a character SSH does not take."),
            "port": self.tr("The port goes from 1 to 65535; 0 leaves it to the SSH settings."),
            "folder": self.tr('The folder is needed, without any of these: " \\ * ? [ ]'),
            "jump": self.tr("The server to go through is written user@host:port."),
            "key": self.tr("The path of the key holds a character SSH does not take."),
        }
        return str(known.get(name, name))
