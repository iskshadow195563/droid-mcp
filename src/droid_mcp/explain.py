from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List


@dataclass(frozen=True)
class ErrorHint:
    name: str
    pattern: str
    cause: str
    fixes: List[str]


ERROR_HINTS = [
    ErrorHint(
        name="Android SDK path missing",
        pattern=r"SDK location not found|ANDROID_HOME|ANDROID_SDK_ROOT",
        cause="Gradle cannot find the Android SDK.",
        fixes=[
            "Set ANDROID_HOME or ANDROID_SDK_ROOT to the SDK directory.",
            "Create local.properties with sdk.dir=<absolute-sdk-path>.",
            "Run `android-agent doctor` to verify adb and SDK paths.",
        ],
    ),
    ErrorHint(
        name="Unsupported Java or Gradle version",
        pattern=r"Unsupported class file major version|invalid source release|requires Java",
        cause="The project, Android Gradle Plugin, Gradle, and JDK versions are not aligned.",
        fixes=[
            "Check `java -version` and the Gradle wrapper version.",
            "Use the JDK required by the Android Gradle Plugin.",
            "Prefer the checked-in Gradle wrapper instead of a global Gradle install.",
        ],
    ),
    ErrorHint(
        name="Duplicate class",
        pattern=r"Duplicate class|Program type already present",
        cause="Two dependencies provide the same class.",
        fixes=[
            "Run `./gradlew :module:dependencies` to find the conflicting artifacts.",
            "Exclude the duplicate transitive dependency from one dependency declaration.",
            "Check whether both AndroidX and legacy support libraries are mixed.",
        ],
    ),
    ErrorHint(
        name="Manifest merge failure",
        pattern=r"Manifest merger failed|uses-sdk:minSdkVersion",
        cause="Merged manifests contain conflicting attributes, SDK requirements, or components.",
        fixes=[
            "Open the manifest merger report under the module build outputs.",
            "Resolve conflicting attributes with explicit manifest values or tools:replace.",
            "Align minSdk and targetSdk with dependencies that declare stricter requirements.",
        ],
    ),
    ErrorHint(
        name="Kotlin metadata mismatch",
        pattern=r"Module was compiled with an incompatible version of Kotlin|binary version of its metadata",
        cause="A dependency was compiled with a Kotlin version newer than the project plugin.",
        fixes=[
            "Upgrade the Kotlin Gradle plugin.",
            "Downgrade the dependency to a version compatible with the current Kotlin plugin.",
            "Keep Kotlin plugin versions consistent across included builds.",
        ],
    ),
    ErrorHint(
        name="Missing namespace",
        pattern=r"Namespace not specified|android.namespace",
        cause="Recent Android Gradle Plugin versions require an explicit namespace.",
        fixes=[
            "Add `namespace = \"com.example.app\"` in the module `android {}` block.",
            "Use the manifest package only as a hint; AGP expects namespace in Gradle.",
        ],
    ),
    ErrorHint(
        name="Dependency resolution failure",
        pattern=r"Could not resolve all files|Could not find .*\.aar|Could not find .*\.jar|Could not resolve",
        cause="Gradle could not download or locate one or more dependencies.",
        fixes=[
            "Check repository declarations in settings.gradle or build.gradle.",
            "Verify network, proxy, credentials, and private Maven repository access.",
            "Run with `--refresh-dependencies` after fixing repository configuration.",
        ],
    ),
    ErrorHint(
        name="Resource linking failure",
        pattern=r"Android resource linking failed|AAPT: error|resource .* not found",
        cause="A resource reference, attribute, style, or dependency resource is missing or invalid.",
        fixes=[
            "Inspect the first AAPT error line; later lines are often cascading failures.",
            "Check XML namespaces, style parents, and version-specific attributes.",
            "Ensure the dependency that provides the referenced resource is included.",
        ],
    ),
    ErrorHint(
        name="Dex method or transform failure",
        pattern=r"DexArchiveMergerException|Cannot fit requested classes in a single dex|D8|R8",
        cause="The dexing or shrinking step failed.",
        fixes=[
            "For minSdk below 21, enable multidex if the app exceeds the method limit.",
            "Check R8 keep rules for classes accessed by reflection.",
            "Temporarily disable minification to separate code shrinking from dexing failures.",
        ],
    ),
]


def explain_errors(text: str) -> str:
    matches = list(match_error_hints(text))
    if not matches:
        return (
            "No known Android/Gradle error pattern was detected.\n\n"
            "Next steps:\n"
            "- Re-run the failing Gradle command with `--stacktrace`.\n"
            "- Paste the first error block into `android-agent explain`.\n"
            "- Run `android-agent doctor` to check Java, Gradle, adb, and SDK paths.\n"
        )

    sections = ["# Android Build Error Explanation", ""]
    for hint in matches:
        sections.extend(
            [
                f"## {hint.name}",
                "",
                f"Likely cause: {hint.cause}",
                "",
                "Suggested fixes:",
                *(f"- {fix}" for fix in hint.fixes),
                "",
            ]
        )
    return "\n".join(sections).rstrip() + "\n"


def match_error_hints(text: str) -> Iterable[ErrorHint]:
    for hint in ERROR_HINTS:
        if re.search(hint.pattern, text, flags=re.IGNORECASE | re.MULTILINE):
            yield hint
