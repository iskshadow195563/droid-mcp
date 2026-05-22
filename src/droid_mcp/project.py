from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from .utils import find_upward, read_text, relative


ANDROID_PLUGIN_PATTERNS = (
    "com.android.application",
    "com.android.library",
    "com.android.test",
    "com.android.dynamic-feature",
)

IGNORED_DIRS = {
    ".git",
    ".gradle",
    ".idea",
    ".kotlin",
    "build",
    "node_modules",
    "out",
    ".cxx",
}


@dataclass
class AndroidModule:
    name: str
    path: Path
    build_file: Path
    manifest_files: List[Path] = field(default_factory=list)
    source_dirs: List[Path] = field(default_factory=list)
    package_names: List[str] = field(default_factory=list)
    application_ids: List[str] = field(default_factory=list)
    plugins: List[str] = field(default_factory=list)


@dataclass
class AndroidProject:
    root: Path
    settings_file: Optional[Path]
    root_build_files: List[Path]
    gradle_wrapper: Optional[Path]
    modules: List[AndroidModule]

    @property
    def is_android(self) -> bool:
        return bool(self.modules or self.settings_file or self.gradle_wrapper)


def discover_project(start: Path) -> AndroidProject:
    root = find_upward(
        start,
        (
            "settings.gradle",
            "settings.gradle.kts",
            "gradlew",
            "gradlew.bat",
            "build.gradle",
            "build.gradle.kts",
        ),
    )
    if root is None:
        root = start.resolve()
        if root.is_file():
            root = root.parent

    settings_file = _first_existing(root, ("settings.gradle", "settings.gradle.kts"))
    root_build_files = [p for p in (root / "build.gradle", root / "build.gradle.kts") if p.exists()]
    gradle_wrapper = _first_existing(root, ("gradlew", "gradlew.bat"))
    modules = _discover_modules(root)
    return AndroidProject(
        root=root,
        settings_file=settings_file,
        root_build_files=root_build_files,
        gradle_wrapper=gradle_wrapper,
        modules=modules,
    )


def make_context_markdown(project: AndroidProject, max_depth: int = 3) -> str:
    lines = [
        "# Android Project Context",
        "",
        f"Root: `{project.root}`",
        f"Settings: `{relative(project.settings_file, project.root)}`" if project.settings_file else "Settings: none",
        f"Gradle wrapper: `{relative(project.gradle_wrapper, project.root)}`"
        if project.gradle_wrapper
        else "Gradle wrapper: none",
        "",
        "## Modules",
        "",
    ]

    if project.modules:
        for module in project.modules:
            lines.extend(
                [
                    f"### {module.name}",
                    "",
                    f"- Path: `{relative(module.path, project.root)}`",
                    f"- Build file: `{relative(module.build_file, project.root)}`",
                    f"- Plugins: {', '.join(module.plugins) if module.plugins else 'unknown'}",
                    f"- Application IDs: {', '.join(module.application_ids) if module.application_ids else 'none found'}",
                    f"- Packages: {', '.join(module.package_names) if module.package_names else 'none found'}",
                    "- Manifests:",
                    *_format_paths(module.manifest_files, project.root),
                    "- Source dirs:",
                    *_format_paths(module.source_dirs, project.root),
                    "",
                ]
            )
    else:
        lines.extend(["No Android modules were detected.", ""])

    lines.extend(
        [
            "## Project Tree",
            "",
            "```text",
            *_tree_lines(project.root, max_depth=max_depth),
            "```",
            "",
            "## Agent Notes",
            "",
            "- Prefer the Gradle wrapper when present.",
            "- Run `android-agent doctor` before build or device automation.",
            "- Use `android-agent logcat --package <applicationId>` after reproducing a crash.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def _first_existing(root: Path, names: Sequence[str]) -> Optional[Path]:
    for name in names:
        candidate = root / name
        if candidate.exists():
            return candidate
    return None


def _discover_modules(root: Path) -> List[AndroidModule]:
    modules: List[AndroidModule] = []
    for build_file in _iter_build_files(root):
        text = read_text(build_file)
        if not _looks_like_android_build(text, build_file):
            continue

        module_path = build_file.parent
        module = AndroidModule(
            name=_module_name(module_path, root),
            path=module_path,
            build_file=build_file,
            manifest_files=_find_manifests(module_path),
            source_dirs=_find_source_dirs(module_path),
            package_names=_extract_manifest_packages(module_path),
            application_ids=_extract_application_ids(text),
            plugins=_extract_plugins(text),
        )
        modules.append(module)

    return sorted(modules, key=lambda module: module.name)


def _iter_build_files(root: Path) -> Iterable[Path]:
    for pattern in ("build.gradle", "build.gradle.kts"):
        for path in root.rglob(pattern):
            if any(part in IGNORED_DIRS for part in path.parts):
                continue
            yield path


def _looks_like_android_build(text: str, build_file: Path) -> bool:
    if any(pattern in text for pattern in ANDROID_PLUGIN_PATTERNS):
        return True
    module_root = build_file.parent
    return (module_root / "src" / "main" / "AndroidManifest.xml").exists()


def _module_name(path: Path, root: Path) -> str:
    if path == root:
        return ":"
    return ":" + path.relative_to(root).as_posix().replace("/", ":")


def _find_manifests(module_path: Path) -> List[Path]:
    src = module_path / "src"
    if not src.exists():
        return []
    return sorted(src.rglob("AndroidManifest.xml"))


def _find_source_dirs(module_path: Path) -> List[Path]:
    candidates = [
        module_path / "src" / "main" / "java",
        module_path / "src" / "main" / "kotlin",
        module_path / "src" / "test",
        module_path / "src" / "androidTest",
    ]
    return [path for path in candidates if path.exists()]


def _extract_manifest_packages(module_path: Path) -> List[str]:
    packages = []
    for manifest in _find_manifests(module_path):
        text = read_text(manifest)
        match = re.search(r"\bpackage\s*=\s*['\"]([^'\"]+)['\"]", text)
        if match:
            packages.append(match.group(1))
    return sorted(set(packages))


def _extract_application_ids(text: str) -> List[str]:
    values = re.findall(r"\bapplicationId\s*(?:=|\s)\s*['\"]([^'\"]+)['\"]", text)
    return sorted(set(values))


def _extract_plugins(text: str) -> List[str]:
    plugins = []
    for plugin in ANDROID_PLUGIN_PATTERNS:
        if plugin in text:
            plugins.append(plugin)
    return plugins


def _format_paths(paths: Sequence[Path], root: Path) -> List[str]:
    if not paths:
        return ["  - none"]
    return [f"  - `{relative(path, root)}`" for path in paths]


def _tree_lines(root: Path, max_depth: int) -> List[str]:
    lines = [root.name + "/"]
    lines.extend(_tree_children(root, root, prefix="", depth=0, max_depth=max_depth))
    return lines


def _tree_children(root: Path, directory: Path, prefix: str, depth: int, max_depth: int) -> List[str]:
    if depth >= max_depth:
        return []

    try:
        children = sorted(
            [child for child in directory.iterdir() if child.name not in IGNORED_DIRS],
            key=lambda child: (child.is_file(), child.name.lower()),
        )
    except OSError:
        return []

    visible = children[:80]
    lines: List[str] = []
    for index, child in enumerate(visible):
        connector = "`-- " if index == len(visible) - 1 else "|-- "
        lines.append(prefix + connector + child.name + ("/" if child.is_dir() else ""))
        if child.is_dir():
            extension = "    " if index == len(visible) - 1 else "|   "
            lines.extend(_tree_children(root, child, prefix + extension, depth + 1, max_depth))

    omitted = len(children) - len(visible)
    if omitted > 0:
        lines.append(prefix + f"`-- ... ({omitted} entries omitted)")

    return lines
