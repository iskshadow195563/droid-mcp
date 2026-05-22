from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from .android_tools import (
    collect_logcat,
    doctor,
    format_command_result,
    launch_app,
    list_devices,
    list_emulators,
    run_gradle,
    start_emulator,
    take_screenshot,
)
from .explain import explain_errors
from .mcp_server import run_server
from .project import discover_project, make_context_markdown


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        output = args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - CLI should surface friendly failures
        print(f"android-agent: {exc}", file=sys.stderr)
        return 1

    if isinstance(output, int):
        return output
    if output:
        print(output, end="" if output.endswith("\n") else "\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="android-agent",
        description="Android Dev Agent Toolkit for AI coding tools.",
    )
    parser.add_argument(
        "--cwd",
        default=".",
        help="Project directory to inspect or run commands from. Defaults to the current directory.",
    )
    subparsers = parser.add_subparsers(required=True)

    doctor_parser = subparsers.add_parser("doctor", help="Check Android, Gradle, adb, and SDK setup.")
    doctor_parser.set_defaults(func=_cmd_doctor)

    context_parser = subparsers.add_parser("context", help="Generate Android project context markdown.")
    context_parser.add_argument("--output", "-o", help="Write context to a file instead of stdout.")
    context_parser.add_argument("--max-depth", type=int, default=3, help="Project tree depth. Default: 3.")
    context_parser.set_defaults(func=_cmd_context)

    gradle_parser = subparsers.add_parser("gradle", help="Run Gradle tasks through the wrapper when present.")
    gradle_parser.add_argument(
        "gradle_args",
        nargs=argparse.REMAINDER,
        help="Gradle tasks and arguments, such as assembleDebug --stacktrace.",
    )
    gradle_parser.add_argument("--timeout", type=int, default=600, help="Command timeout in seconds.")
    gradle_parser.set_defaults(func=_cmd_gradle)

    logcat_parser = subparsers.add_parser("logcat", help="Collect and summarize adb logcat.")
    logcat_parser.add_argument("--package", "-p", help="Filter by package name or current app pid.")
    logcat_parser.add_argument("--lines", "-n", type=int, default=300, help="Number of lines to keep.")
    logcat_parser.add_argument("--level", "-l", help="Minimum log level: V, D, I, W, E, or F.")
    logcat_parser.add_argument("--clear", action="store_true", help="Clear logcat buffer and exit.")
    logcat_parser.add_argument("--timeout", type=int, default=60, help="adb timeout in seconds.")
    logcat_parser.set_defaults(func=_cmd_logcat)

    devices_parser = subparsers.add_parser("devices", help="List connected adb devices.")
    devices_parser.set_defaults(func=lambda _args: list_devices())

    emulator_parser = subparsers.add_parser("emulator", help="List or start Android emulators.")
    emulator_subparsers = emulator_parser.add_subparsers(required=True)
    emulator_list = emulator_subparsers.add_parser("list", help="List available Android Virtual Devices.")
    emulator_list.set_defaults(func=lambda _args: list_emulators())
    emulator_start = emulator_subparsers.add_parser("start", help="Start an Android Virtual Device.")
    emulator_start.add_argument("avd", help="AVD name from `android-agent emulator list`.")
    emulator_start.add_argument("--wait", action="store_true", help="Wait for boot completion.")
    emulator_start.add_argument("--timeout", type=int, default=180, help="Boot wait timeout in seconds.")
    emulator_start.set_defaults(func=_cmd_emulator_start)

    launch_parser = subparsers.add_parser("launch", help="Launch an installed Android app.")
    launch_parser.add_argument("package", help="Android application id/package.")
    launch_parser.add_argument("--activity", help="Optional fully qualified or relative activity name.")
    launch_parser.add_argument("--timeout", type=int, default=30, help="adb timeout in seconds.")
    launch_parser.set_defaults(func=_cmd_launch)

    screenshot_parser = subparsers.add_parser("screenshot", help="Capture a device screenshot.")
    screenshot_parser.add_argument(
        "--output",
        "-o",
        default="artifacts/android-screenshot.png",
        help="Output PNG path.",
    )
    screenshot_parser.add_argument("--timeout", type=int, default=30, help="adb timeout in seconds.")
    screenshot_parser.set_defaults(func=_cmd_screenshot)

    explain_parser = subparsers.add_parser("explain", help="Explain common Android/Gradle errors.")
    explain_parser.add_argument("--file", "-f", help="Read error text from a file. Defaults to stdin.")
    explain_parser.set_defaults(func=_cmd_explain)

    mcp_parser = subparsers.add_parser("mcp", help="Run the MCP stdio server.")
    mcp_parser.set_defaults(func=lambda _args: run_server())

    return parser


def _cmd_doctor(args: argparse.Namespace) -> str:
    return doctor(Path(args.cwd))


def _cmd_context(args: argparse.Namespace) -> str:
    project = discover_project(Path(args.cwd))
    context = make_context_markdown(project, max_depth=args.max_depth)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(context, encoding="utf-8")
        return f"Wrote context to `{output.resolve()}`.\n"
    return context


def _cmd_gradle(args: argparse.Namespace) -> str:
    if not args.gradle_args:
        raise ValueError("provide at least one Gradle task or argument")
    result = run_gradle(Path(args.cwd), args.gradle_args, [], timeout=args.timeout)
    return format_command_result(result)


def _cmd_logcat(args: argparse.Namespace) -> str:
    return collect_logcat(
        package=args.package,
        lines=args.lines,
        level=args.level,
        clear=args.clear,
        timeout=args.timeout,
    )


def _cmd_emulator_start(args: argparse.Namespace) -> str:
    return start_emulator(args.avd, wait=args.wait, timeout=args.timeout)


def _cmd_launch(args: argparse.Namespace) -> str:
    return launch_app(args.package, args.activity, timeout=args.timeout)


def _cmd_screenshot(args: argparse.Namespace) -> str:
    return take_screenshot(Path(args.output), timeout=args.timeout)


def _cmd_explain(args: argparse.Namespace) -> str:
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8", errors="replace")
    else:
        text = sys.stdin.read()
    return explain_errors(text)
