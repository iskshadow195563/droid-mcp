from __future__ import annotations

import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence

from .project import AndroidProject, discover_project
from .utils import CommandResult, command_exists, relative, run_command, truncate_lines, which


@dataclass
class DoctorCheck:
    name: str
    status: str
    detail: str


def doctor(start: Path) -> str:
    project = discover_project(start)
    checks = [
        _check_project(project),
        _check_executable("java", ["java", "-version"]),
        _check_gradle(project),
        _check_executable("adb", ["adb", "version"]),
        _check_android_sdk(),
        _check_connected_devices(),
    ]

    lines = ["# Android Agent Doctor", ""]
    for check in checks:
        symbol = "OK" if check.status == "ok" else "WARN" if check.status == "warn" else "FAIL"
        lines.append(f"- [{symbol}] {check.name}: {check.detail}")

    lines.extend(
        [
            "",
            "## Detected Project",
            "",
            f"- Root: `{project.root}`",
            f"- Settings: `{relative(project.settings_file, project.root)}`" if project.settings_file else "- Settings: none",
            f"- Gradle wrapper: `{relative(project.gradle_wrapper, project.root)}`"
            if project.gradle_wrapper
            else "- Gradle wrapper: none",
            f"- Android modules: {len(project.modules)}",
        ]
    )
    return "\n".join(lines) + "\n"


def run_gradle(start: Path, tasks: Sequence[str], extra_args: Sequence[str], timeout: int) -> CommandResult:
    project = discover_project(start)
    executable = _gradle_executable(project)
    command = [executable, *tasks, *extra_args]
    return run_command(command, cwd=project.root, timeout=timeout)


def format_command_result(result: CommandResult, max_lines: int = 240) -> str:
    text_parts = [
        f"$ {result.display_command()}",
        f"exit code: {result.returncode}",
    ]
    if result.stdout.strip():
        text_parts.extend(["", "stdout:", truncate_lines(result.stdout.rstrip(), max_lines)])
    if result.stderr.strip():
        text_parts.extend(["", "stderr:", truncate_lines(result.stderr.rstrip(), max_lines)])
    return "\n".join(text_parts).rstrip() + "\n"


def collect_logcat(
    package: Optional[str],
    lines: int,
    level: Optional[str],
    clear: bool,
    timeout: int,
) -> str:
    if not command_exists("adb"):
        return "adb was not found on PATH. Run `android-agent doctor` for setup details.\n"

    if clear:
        run_command(["adb", "logcat", "-c"], timeout=timeout)
        return "Cleared logcat buffer.\n"

    command = ["adb", "logcat", "-d", "-v", "time"]
    result = run_command(command, timeout=timeout)
    if not result.ok:
        return format_command_result(result)

    entries = _filter_logcat(result.stdout.splitlines(), package=package, level=level)
    selected = entries[-lines:] if lines > 0 else entries
    return _summarize_logcat(selected, package=package, level=level)


def list_devices(timeout: int = 15) -> str:
    if not command_exists("adb"):
        return "adb was not found on PATH.\n"
    result = run_command(["adb", "devices", "-l"], timeout=timeout)
    return format_command_result(result, max_lines=120)


def list_emulators(timeout: int = 15) -> str:
    emulator = which("emulator")
    if not emulator:
        return "Android emulator command was not found on PATH.\n"
    result = run_command([emulator, "-list-avds"], timeout=timeout)
    return format_command_result(result, max_lines=120)


def start_emulator(avd: str, wait: bool, timeout: int) -> str:
    emulator = which("emulator")
    if not emulator:
        return "Android emulator command was not found on PATH.\n"

    command = [emulator, "-avd", avd]
    subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not wait:
        return f"Started emulator `{avd}` in the background.\n"

    deadline = time.time() + timeout
    while time.time() < deadline:
        boot = run_command(["adb", "shell", "getprop", "sys.boot_completed"], timeout=10)
        if boot.ok and boot.stdout.strip() == "1":
            return f"Emulator `{avd}` booted.\n"
        time.sleep(3)
    return f"Started emulator `{avd}`, but boot did not complete within {timeout} seconds.\n"


def launch_app(package: str, activity: Optional[str], timeout: int) -> str:
    if not command_exists("adb"):
        return "adb was not found on PATH.\n"

    if activity:
        component = f"{package}/{activity}"
        result = run_command(["adb", "shell", "am", "start", "-n", component], timeout=timeout)
    else:
        result = run_command(
            ["adb", "shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"],
            timeout=timeout,
        )
    return format_command_result(result, max_lines=120)


def take_screenshot(output: Path, timeout: int) -> str:
    if not command_exists("adb"):
        return "adb was not found on PATH.\n"

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        process = subprocess.run(
            ["adb", "exec-out", "screencap", "-p"],
            stdout=handle,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    if process.returncode != 0:
        stderr = process.stderr.decode("utf-8", errors="replace")
        return f"Screenshot failed with exit code {process.returncode}.\n{stderr}\n"
    return f"Saved screenshot to `{output.resolve()}`.\n"


def _check_project(project: AndroidProject) -> DoctorCheck:
    if project.modules:
        return DoctorCheck("Android project", "ok", f"detected {len(project.modules)} Android module(s)")
    if project.is_android:
        return DoctorCheck("Android project", "warn", "Gradle project found, but no Android modules detected")
    return DoctorCheck("Android project", "fail", "no Gradle or Android project files detected")


def _check_executable(name: str, command: Sequence[str]) -> DoctorCheck:
    path = which(name)
    if not path:
        return DoctorCheck(name, "fail", "not found on PATH")
    try:
        result = run_command(command, timeout=15)
    except Exception as exc:  # noqa: BLE001 - diagnostic command should report any failure
        return DoctorCheck(name, "warn", f"{path}; failed to execute: {exc}")

    output = (result.stdout or result.stderr).splitlines()
    version = output[0].strip() if output else "installed"
    return DoctorCheck(name, "ok" if result.ok else "warn", f"{path}; {version}")


def _check_gradle(project: AndroidProject) -> DoctorCheck:
    executable = _gradle_executable(project)
    if executable in {"gradle", "gradle.bat"} and not command_exists(executable):
        return DoctorCheck("Gradle", "fail", "no Gradle wrapper and global gradle not found")

    try:
        result = run_command([executable, "--version"], cwd=project.root, timeout=30)
    except Exception as exc:  # noqa: BLE001 - diagnostic command should report any failure
        return DoctorCheck("Gradle", "warn", f"{executable}; failed to execute: {exc}")

    first_line = next((line.strip() for line in result.stdout.splitlines() if "Gradle" in line), "installed")
    return DoctorCheck("Gradle", "ok" if result.ok else "warn", f"{executable}; {first_line}")


def _check_android_sdk() -> DoctorCheck:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not sdk:
        return DoctorCheck("Android SDK", "warn", "ANDROID_HOME or ANDROID_SDK_ROOT is not set")
    path = Path(sdk)
    if not path.exists():
        return DoctorCheck("Android SDK", "fail", f"{sdk} does not exist")
    return DoctorCheck("Android SDK", "ok", str(path))


def _check_connected_devices() -> DoctorCheck:
    if not command_exists("adb"):
        return DoctorCheck("Devices", "warn", "adb unavailable")
    result = run_command(["adb", "devices"], timeout=15)
    if not result.ok:
        return DoctorCheck("Devices", "warn", "adb devices failed")
    devices = [
        line
        for line in result.stdout.splitlines()
        if line.strip() and not line.startswith("List of devices") and "\tdevice" in line
    ]
    if not devices:
        return DoctorCheck("Devices", "warn", "no connected devices or booted emulators")
    return DoctorCheck("Devices", "ok", f"{len(devices)} device(s) connected")


def _gradle_executable(project: AndroidProject) -> str:
    if project.gradle_wrapper:
        return str(project.gradle_wrapper)
    return "gradle.bat" if os.name == "nt" else "gradle"


def _filter_logcat(lines: Sequence[str], package: Optional[str], level: Optional[str]) -> List[str]:
    min_level = _level_rank(level) if level else None
    selected = []
    pid_cache = _package_pids(package) if package else set()

    for line in lines:
        if package and package not in line:
            pid_match = re.search(r"\s(\d+)\s+\d+\s+[VDIWEAF]\s", line)
            if not pid_match or pid_match.group(1) not in pid_cache:
                continue
        if min_level is not None:
            parsed = re.search(r"\s[0-9]+\s+[0-9]+\s+([VDIWEAF])\s", line)
            if parsed and _level_rank(parsed.group(1)) < min_level:
                continue
        selected.append(line)
    return selected


def _package_pids(package: Optional[str]) -> set[str]:
    if not package or not command_exists("adb"):
        return set()
    result = run_command(["adb", "shell", "pidof", package], timeout=10)
    if not result.ok:
        return set()
    return set(result.stdout.split())


def _level_rank(level: Optional[str]) -> int:
    if not level:
        return 0
    order = {"V": 0, "D": 1, "I": 2, "W": 3, "E": 4, "F": 5}
    return order.get(level.upper()[0], 0)


def _summarize_logcat(lines: Sequence[str], package: Optional[str], level: Optional[str]) -> str:
    header = ["# Logcat Summary", ""]
    if package:
        header.append(f"- Package filter: `{package}`")
    if level:
        header.append(f"- Minimum level: `{level.upper()[0]}`")
    header.append(f"- Lines: {len(lines)}")
    header.append("")

    crashes = _extract_crashes(lines)
    if crashes:
        header.extend(["## Crash Signals", ""])
        for crash in crashes[:5]:
            header.append(f"- {crash}")
        header.append("")

    header.extend(["## Log Lines", "", "```text"])
    header.extend(lines if lines else ["No matching logcat lines found."])
    header.append("```")
    return "\n".join(header).rstrip() + "\n"


def _extract_crashes(lines: Sequence[str]) -> List[str]:
    signals: List[str] = []
    patterns = [
        "FATAL EXCEPTION",
        "AndroidRuntime",
        "ANR in",
        "StrictMode",
        "NullPointerException",
        "IllegalStateException",
        "RuntimeException",
    ]
    for line in lines:
        if any(pattern in line for pattern in patterns):
            cleaned = shlex.quote(line.strip())
            signals.append(cleaned[:260])
    return signals
