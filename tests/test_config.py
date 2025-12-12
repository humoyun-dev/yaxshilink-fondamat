import importlib
import json
import os
import sys
import tempfile
from pathlib import Path

import unittest


class ConfigSafetyTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["YAXSHILINK_ROOT"] = self.tmp.name
        # Reload module to pick up new root
        if "fandomat.config" in list(importlib.sys.modules):
            importlib.reload(importlib.import_module("fandomat.config"))
        self.config = importlib.import_module("fandomat.config")

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("YAXSHILINK_ROOT", None)

    def test_atomic_update_and_validation(self):
        data = {
            "WS_URL": "ws://example",
            "FANDOMAT_ID": 1,
            "DEVICE_TOKEN": "abc",
        }
        updated = self.config.update_config(data)
        path = self.config.CONFIG_PATH
        self.assertTrue(path.exists())
        self.assertEqual(json.loads(path.read_text("utf-8")), updated)

    def test_invalid_schema_is_backed_up(self):
        path = self.config.CONFIG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{\"WS_URL\": 123}", encoding="utf-8")
        cfg = self.config.load_existing_config()
        self.assertEqual(cfg, {})
        self.assertTrue(path.with_suffix(".bak").exists())


if __name__ == "__main__":
    unittest.main()
