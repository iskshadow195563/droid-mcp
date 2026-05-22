from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence


DEFAULT_TIMEOUT_SECONDS = 60


@dataclass
class CommandResult:
    command: Sequence[str]
    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def display_command(self) -> str:
        return " ".join(str(part) for part in self.command)


def run_command(
    command: Sequence[str],
    cwd: Optional[Path] = None,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    env: Optional[Mapping[str, str]] = None,
) -> CommandResult:
    try:
        process = subprocess.run(
            list(command),
            cwd=str(cwd) if cwd else None,
            env={**os.environ, **dict(env or {})},
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return CommandResult(
            command=command,
            returncode=127,
            stdout="",
            stderr=f"Command not found: {command[0]}",
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        return CommandResult(
            command=command,
            returncode=124,
            stdout=stdout,
            stderr=(stderr + f"\nCommand timed out after {timeout} seconds.").strip(),
        )
    return CommandResult(
        command=command,
        returncode=process.returncode,
        stdout=process.stdout,
        stderr=process.stderr,
    )


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def which(name: str) -> Optional[str]:
    value = shutil.which(name)
    return str(Path(value)) if value else None


def read_text(path: Path, max_bytes: int = 500_000) -> str:
    data = path.read_bytes()
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return data.decode("utf-8", errors="replace")


def find_upward(start: Path, names: Sequence[str]) -> Optional[Path]:
    current = start.resolve()
    if current.is_file():
        current = current.parent

    while True:
        for name in names:
            candidate = current / name
            if candidate.exists():
                return current
        if current.parent == current:
            return None
        current = current.parent


def relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path)


def bullet(items: Sequence[str]) -> str:
    if not items:
        return "- none"
    return "\n".join(f"- {item}" for item in items)


def truncate_lines(text: str, max_lines: int) -> str:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    omitted = len(lines) - max_lines
    return "\n".join(lines[:max_lines] + [f"... ({omitted} lines omitted)"])
