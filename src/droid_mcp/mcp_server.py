from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Any, Callable, Dict

from .android_tools import collect_logcat, doctor, format_command_result, run_gradle, take_screenshot
from .explain import explain_errors
from .project import discover_project, make_context_markdown


PROTOCOL_VERSION = "2024-11-05"


def run_server() -> int:
    server = MCPServer()
    return server.serve()


class MCPServer:
    def __init__(self) -> None:
        self.tools: Dict[str, Callable[[Dict[str, Any]], str]] = {
            "android_doctor": self._android_doctor,
            "android_context": self._android_context,
            "android_gradle": self._android_gradle,
            "android_logcat": self._android_logcat,
            "android_screenshot": self._android_screenshot,
            "android_explain_error": self._android_explain_error,
        }

    def serve(self) -> int:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
                response = self.handle(request)
            except Exception as exc:  # noqa: BLE001 - MCP server must return structured errors
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {
                        "code": -32603,
                        "message": str(exc),
                        "data": traceback.format_exc(),
                    },
                }
            if response is not None:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        return 0

    def handle(self, request: Dict[str, Any]) -> Dict[str, Any] | None:
        method = request.get("method")
        request_id = request.get("id")
        params = request.get("params") or {}

        if method == "initialize":
            return self._result(
                request_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "droid-mcp", "version": "0.1.0"},
                },
            )
        if method == "notifications/initialized":
            return None
        if method == "tools/list":
            return self._result(request_id, {"tools": _tool_schemas()})
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in self.tools:
                return self._error(request_id, -32602, f"Unknown tool: {name}")
            try:
                output = self.tools[name](arguments)
            except Exception as exc:  # noqa: BLE001 - report tool errors as tool output
                output = f"Tool `{name}` failed: {exc}\n\n{traceback.format_exc()}"
            return self._result(
                request_id,
                {"content": [{"type": "text", "text": output}], "isError": False},
            )

        return self._error(request_id, -32601, f"Unknown method: {method}")

    def _android_doctor(self, arguments: Dict[str, Any]) -> str:
        return doctor(_cwd(arguments))

    def _android_context(self, arguments: Dict[str, Any]) -> str:
        project = discover_project(_cwd(arguments))
        depth = int(arguments.get("max_depth", 3))
        return make_context_markdown(project, max_depth=depth)

    def _android_gradle(self, arguments: Dict[str, Any]) -> str:
        tasks = arguments.get("tasks") or ["assembleDebug"]
        extra_args = arguments.get("args") or []
        timeout = int(arguments.get("timeout", 600))
        result = run_gradle(_cwd(arguments), tasks, extra_args, timeout=timeout)
        return format_command_result(result)

    def _android_logcat(self, arguments: Dict[str, Any]) -> str:
        return collect_logcat(
            package=arguments.get("package"),
            lines=int(arguments.get("lines", 300)),
            level=arguments.get("level"),
            clear=bool(arguments.get("clear", False)),
            timeout=int(arguments.get("timeout", 60)),
        )

    def _android_screenshot(self, arguments: Dict[str, Any]) -> str:
        output = Path(arguments.get("output", "artifacts/android-screenshot.png"))
        return take_screenshot(output, timeout=int(arguments.get("timeout", 30)))

    def _android_explain_error(self, arguments: Dict[str, Any]) -> str:
        return explain_errors(str(arguments.get("text", "")))

    @staticmethod
    def _result(request_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _cwd(arguments: Dict[str, Any]) -> Path:
    return Path(arguments.get("cwd") or ".").resolve()


def _tool_schemas() -> list[dict[str, Any]]:
    return [
        {
            "name": "android_doctor",
            "description": "Check Android, Gradle, adb, SDK, and connected-device readiness.",
            "inputSchema": {
                "type": "object",
                "properties": {"cwd": {"type": "string"}},
            },
        },
        {
            "name": "android_context",
            "description": "Generate a compact Android project context summary for AI coding agents.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "cwd": {"type": "string"},
                    "max_depth": {"type": "integer", "default": 3},
                },
            },
        },
        {
            "name": "android_gradle",
            "description": "Run Gradle tasks using the project wrapper when available.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "cwd": {"type": "string"},
                    "tasks": {"type": "array", "items": {"type": "string"}},
                    "args": {"type": "array", "items": {"type": "string"}},
                    "timeout": {"type": "integer", "default": 600},
                },
            },
        },
        {
            "name": "android_logcat",
            "description": "Read, filter, and summarize adb logcat output.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "package": {"type": "string"},
                    "lines": {"type": "integer", "default": 300},
                    "level": {"type": "string", "description": "V, D, I, W, E, or F"},
                    "clear": {"type": "boolean", "default": False},
                    "timeout": {"type": "integer", "default": 60},
                },
            },
        },
        {
            "name": "android_screenshot",
            "description": "Capture an Android device screenshot through adb.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "output": {"type": "string", "default": "artifacts/android-screenshot.png"},
                    "timeout": {"type": "integer", "default": 30},
                },
            },
        },
        {
            "name": "android_explain_error",
            "description": "Explain common Android or Gradle build errors and suggest fixes.",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    ]
