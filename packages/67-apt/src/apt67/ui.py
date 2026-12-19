"""Terminal UI helpers providing authentic APT-style output formatting."""

from __future__ import annotations

import os
import sys
from typing import Iterable


class Colors:
    """ANSI color codes disabled automatically for non-TTY or NO_COLOR."""

    def __init__(self, enabled: bool | None = None) -> None:
        if enabled is None:
            no_color = os.environ.get("NO_COLOR", "") != ""
            enabled = sys.stdout.isatty() and not no_color
        self.enabled = enabled

    def wrap(self, text: str, code: str) -> str:
        if not self.enabled:
            return text
        return f"\033[{code}m{text}\033[0m"

    def bold(self, text: str) -> str:
        return self.wrap(text, "1")

    def green(self, text: str) -> str:
        return self.wrap(text, "32")

    def yellow(self, text: str) -> str:
        return self.wrap(text, "33")

    def red(self, text: str) -> str:
        return self.wrap(text, "31")

    def cyan(self, text: str) -> str:
        return self.wrap(text, "36")

    def dim(self, text: str) -> str:
        return self.wrap(text, "2")


class Console:
    """APT-style console output writer."""

    def __init__(self, quiet: bool = False, color: bool | None = None) -> None:
        self.quiet = quiet
        self.colors = Colors(enabled=color)

    def info(self, message: str) -> None:
        if not self.quiet:
            print(message)

    def note(self, message: str) -> None:
        if not self.quiet:
            print(f"{self.colors.cyan('N:')} {message}")

    def warn(self, message: str) -> None:
        print(f"{self.colors.yellow('W:')} {message}", file=sys.stderr)

    def error(self, message: str) -> None:
        print(f"{self.colors.red('E:')} {message}", file=sys.stderr)

    def reading_lists(self) -> None:
        if not self.quiet:
            print("Reading package lists... Done")
            print("Building dependency tree... Done")
            print("Reading state information... Done")

    def pkg_block(self, heading: str, packages: Iterable[str]) -> None:
        pkgs = sorted(set(packages))
        if not pkgs or self.quiet:
            return
        print(heading)
        line = " "
        for pkg in pkgs:
            if len(line) + len(pkg) + 1 > 78:
                print(line)
                line = " "
            line += f" {pkg}"
        if line.strip():
            print(line)

    def confirm(self, prompt: str = "Do you want to continue? [Y/n] ", assume_yes: bool = False) -> bool:
        if assume_yes:
            return True
        try:
            answer = input(prompt).strip().lower()
        except EOFError:
            return False
        except KeyboardInterrupt:
            print()
            return False
        return answer in ("", "y", "yes")
