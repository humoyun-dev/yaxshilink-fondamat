from __future__ import annotations

import os
from pathlib import Path
from unittest import TestCase, mock

import scripts.yaxshilink_cli as cli


class InstallRootTests(TestCase):
    def test_install_root_linux(self) -> None:
        with mock.patch("platform.system", return_value="Linux"):
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(cli.install_root(), Path.home() / ".yaxshilink")

    def test_install_root_windows(self) -> None:
        with mock.patch("platform.system", return_value="Windows"):
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:/Temp/Local"}, clear=True):
                self.assertEqual(str(cli.install_root()), str(Path("C:/Temp/Local") / "yaxshilink"))


class ParserSmokeTest(TestCase):
    def test_expected_commands_present(self) -> None:
        parser = cli.build_parser()
        commands = set(parser._subparsers._group_actions[0].choices.keys())
        expected = {
            "start",
            "stop",
            "restart",
            "status",
            "monitor",
            "setup",
            "configure",
            "device-setup",
            "update",
            "uninstall",
            "where",
        }
        self.assertTrue(expected.issubset(commands))
