#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# In the throwaway container: drops the line, once, while the heavy file of the scenario is arriving.
rm -f /tmp/guet.log
while :; do
  for f in "/srv/carte s/profiles"/*/layers/arbres*/data/* "/srv/carte s/profiles"/*/layers/arbres*/data/.*; do
    [ -f "$f" ] && [ "$(stat -c %s "$f")" -gt 100000 ] || continue
    size=$(stat -c %s "$f")
    pkill -f '^sshd-session: essai'
    echo "$f $size octets" >/tmp/guet.log
    exit 0
  done
done
