import os
import sys
import unittest
from pathlib import Path

import importlib


class CliPathTests(unittest.TestCase):
    def test_install_root_env_override(self):
        tmp = Path("/tmp/yaxshi_test_root")
        os.environ["YAXSHILINK_ROOT"] = str(tmp)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        cli = importlib.reload(importlib.import_module("scripts.yaxshilink_cli"))
        self.assertEqual(cli.install_root(), tmp)
        os.environ.pop("YAXSHILINK_ROOT", None)

    def test_app_dir_inside_root(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        cli = importlib.reload(importlib.import_module("scripts.yaxshilink_cli"))
        root = cli.install_root()
        self.assertEqual(cli.app_dir(), root / "app")


if __name__ == "__main__":
    unittest.main()
