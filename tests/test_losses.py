# SPDX-License-Identifier: GPL-2.0-or-later
"""Every loss a reader reports has its words in the window, and no word is left without a loss."""

from __future__ import annotations

import re
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "geoleaf_studio"


def test_every_loss_has_its_words() -> None:
    readers = "".join(p.read_text("utf-8") for p in (PLUGIN / "reader").glob("*.py"))
    reported = set(re.findall(r'Loss\(\s*"([a-z-]+)"', readers))
    checked = re.findall(r"    checks = \{(.*?)\n    \}", readers, re.DOTALL)
    assert len(checked) == 2
    reported |= set(re.findall(r'^        "([a-z-]+)": ', "\n".join(checked), re.MULTILINE))
    reported |= set(re.findall(r'"((?:field|value|theme|title)-[a-z]+)"', readers))
    reported |= set(re.findall(r'"(icons-[a-z-]+)"', readers))
    words = (PLUGIN / "ui" / "losses.py").read_text("utf-8")
    assert reported == set(re.findall(r'^            "([a-z-]+)": self', words, re.MULTILINE))


def test_every_answer_of_a_service_has_its_words() -> None:
    services = (PLUGIN / "reader" / "services.py").read_text("utf-8")
    probe = (PLUGIN / "reader" / "probe.py").read_text("utf-8")
    judge = probe[probe.index("def _judge") : probe.index("# Images")]
    known = (PLUGIN / "ui" / "services.py").read_text("utf-8")
    words = set(re.findall(r'^            "([a-z-]+)": self', known, re.MULTILINE))
    codes = set(re.findall(r'RefusedError\("([a-z-]+)"\)', services))
    codes |= set(re.findall(r'return "([a-z-]+)"', judge))
    codes |= set(re.findall(r'^        "([a-z-]+)": ', judge, re.MULTILINE))
    assert len(codes) >= 10 and codes <= words, codes - words
