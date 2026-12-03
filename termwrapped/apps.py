"""Which apps you launched this year, read from the user journal.

Omarchy (and any session started with uwsm) logs every app launch as
"received: app -- <command>" in the user journal. Counting launches is the
closest honest answer to "what did you have open": it says how often you
started something, not how long it stayed open.
"""

from __future__ import annotations

import collections
import datetime as dt
import os
import re
import shlex
from dataclasses import dataclass

from termwrapped.util import run

LAUNCH = re.compile(r"^(\d+(?:\.\d+)?)\s+\S+\s+.*?received: app -- (.+)$")

# A shell started in a terminal is just "the terminal".
SHELLS = {"bash", "zsh", "fish", "sh"}

# Things the session starts for itself. Nobody "opened" these.
HELPERS = {
    "omarchy-hyprland-monitor-watch", "omarchy-shell", "udiskie", "mako", "swaybg",
    "waybar", "hyprsunset", "hypridle", "fcitx5", "xdg-desktop-portal",
}


@dataclass
class AppStats:
    launches: collections.Counter
    first: float  # epoch seconds of the earliest launch we saw

    @property
    def total(self) -> int:
        return sum(self.launches.values())

    def top(self, n: int = 3) -> list[tuple[str, int]]:
        return self.launches.most_common(n)

    def to_dict(self) -> dict:
        return {"total": self.total, "top": self.top(10)}


def app_name(command: str) -> str | None:
    """Turn a logged launch command into a short app name, or None for helpers."""
    try:
        parts = shlex.split(command)
    except ValueError:
        parts = command.split()
    if not parts:
        return None
    exe = os.path.basename(parts[0])
    if exe == "xdg-terminal-exec":
        # `xdg-terminal-exec -e claude ...` means "run claude in a terminal".
        if "-e" in parts and parts.index("-e") + 1 < len(parts):
            inner = os.path.basename(parts[parts.index("-e") + 1])
            if inner not in SHELLS:
                return inner
        return "Terminal"
    if exe == "gtk-launch" and len(parts) > 1:
        return re.sub(r"\.desktop$", "", os.path.basename(parts[1]))
    if exe in HELPERS:
        return None
    return exe


def parse(lines: str, year: int) -> AppStats | None:
    counts: collections.Counter = collections.Counter()
    first: float | None = None
    for line in lines.splitlines():
        m = LAUNCH.match(line)
        if not m:
            continue
        ts = float(m.group(1))
        if dt.datetime.fromtimestamp(ts).year != year:
            continue
        name = app_name(m.group(2))
        if not name:
            continue
        counts[name] += 1
        first = ts if first is None else min(first, ts)
    if not counts or first is None:
        return None
    return AppStats(counts, first)


def collect(year: int) -> AppStats | None:
    out = run(
        [
            "journalctl", "--user", "--no-pager", "-q", "-o", "short-unix",
            "--since", f"{year}-01-01", "--until", f"{year + 1}-01-01",
            "-g", "received: app -- ",
        ],
        timeout=60,
    )
    return parse(out, year) if out else None


DESKTOP_DIRS = [
    "/usr/share/applications",
    "/usr/local/share/applications",
    "/var/lib/flatpak/exports/share/applications",
    os.path.expanduser("~/.local/share/applications"),
    os.path.expanduser("~/.local/share/flatpak/exports/share/applications"),
]


def _desktop_entry(path: str) -> dict | None:
    """The [Desktop Entry] keys of one .desktop file, or None if it is not a visible app."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    keys: dict[str, str] = {}
    in_entry = False
    for line in lines:
        if line.startswith("["):
            in_entry = line.strip() == "[Desktop Entry]"
            continue
        if in_entry and "=" in line and not line.startswith("#"):
            k, _, v = line.partition("=")
            keys.setdefault(k.strip(), v.strip())
    if keys.get("Type") != "Application" or keys.get("NoDisplay") == "true" or keys.get("Hidden") == "true":
        return None
    # Settings panels and system tools are not "apps you installed".
    cats = set(keys.get("Categories", "").split(";"))
    if cats & {"Settings", "System", "Printing", "Qt"}:
        return None
    return keys


def unused_installed(launched: collections.Counter) -> list[str]:
    """Names of installed, visible apps that never show up in the launch log."""
    used = {k.lower() for k in launched}
    names: dict[str, str] = {}  # desktop id -> display name
    for d in DESKTOP_DIRS:
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if not fn.endswith(".desktop"):
                continue
            keys = _desktop_entry(os.path.join(d, fn))
            if not keys:
                continue
            stem = fn[: -len(".desktop")]
            exec_cmd = keys.get("Exec", "").split()
            exe = os.path.basename(exec_cmd[0]) if exec_cmd else ""
            if stem.lower() in used or exe.lower() in used or stem.split(".")[-1].lower() in used:
                continue
            names.setdefault(stem, keys.get("Name", stem))
    return sorted(set(names.values()), key=str.lower)
