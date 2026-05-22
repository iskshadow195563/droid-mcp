import unittest

from droid_mcp.explain import explain_errors


class ExplainTests(unittest.TestCase):
    def test_detects_namespace_error(self) -> None:
        output = explain_errors("Namespace not specified. Specify a namespace in the module's build file.")
        self.assertIn("Missing namespace", output)
        self.assertIn("namespace", output)

    def test_unknown_error_has_next_steps(self) -> None:
        output = explain_errors("some unrelated compiler output")
        self.assertIn("No known Android/Gradle error pattern", output)
        self.assertIn("--stacktrace", output)


if __name__ == "__main__":
    unittest.main()
