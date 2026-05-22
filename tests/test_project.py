import tempfile
import textwrap
import unittest
from pathlib import Path

from droid_mcp.project import discover_project, make_context_markdown


class ProjectDiscoveryTests(unittest.TestCase):
    def test_discovers_android_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "settings.gradle").write_text("pluginManagement {}\ninclude ':app'\n", encoding="utf-8")
            app = root / "app"
            app.mkdir()
            (app / "build.gradle").write_text(
                textwrap.dedent(
                    """
                    plugins {
                        id 'com.android.application'
                    }

                    android {
                        namespace 'com.example.demo'
                        defaultConfig {
                            applicationId 'com.example.demo'
                        }
                    }
                    """
                ),
                encoding="utf-8",
            )
            manifest = app / "src" / "main" / "AndroidManifest.xml"
            manifest.parent.mkdir(parents=True)
            manifest.write_text('<manifest package="com.example.demo" />', encoding="utf-8")

            project = discover_project(root)

            self.assertEqual(project.root, root.resolve())
            self.assertEqual(len(project.modules), 1)
            self.assertEqual(project.modules[0].name, ":app")
            self.assertEqual(project.modules[0].application_ids, ["com.example.demo"])

    def test_context_contains_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "settings.gradle.kts").write_text('include(":app")\n', encoding="utf-8")

            context = make_context_markdown(discover_project(root))

            self.assertIn("# Android Project Context", context)
            self.assertIn("Project Tree", context)


if __name__ == "__main__":
    unittest.main()
