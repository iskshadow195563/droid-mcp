import unittest

from droid_mcp.cli import build_parser


class CliParserTests(unittest.TestCase):
    def test_gradle_passes_through_dash_arguments(self) -> None:
        args = build_parser().parse_args(["gradle", "assembleDebug", "--stacktrace"])

        self.assertEqual(args.gradle_args, ["assembleDebug", "--stacktrace"])


if __name__ == "__main__":
    unittest.main()
