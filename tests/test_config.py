from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from g27_garage.config import (
    AppConfig,
    ConfigError,
    load_config,
    save_config,
)


class ConfigTests(unittest.TestCase):
    def test_missing_file_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            self.assertEqual(load_config(path), AppConfig())

    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            expected = AppConfig(
                autocenter_enabled=True,
                autocenter_strength_percent=72,
            )

            save_config(expected, path)

            self.assertEqual(load_config(path), expected)

    def test_invalid_strength_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                json.dumps({
                    "autocenter_enabled": True,
                    "autocenter_strength_percent": 101,
                }),
                encoding="utf-8",
            )

            with self.assertRaises(ConfigError):
                load_config(path)

    def test_invalid_boolean_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(
                json.dumps({
                    "autocenter_enabled": "yes",
                    "autocenter_strength_percent": 20,
                }),
                encoding="utf-8",
            )

            with self.assertRaises(ConfigError):
                load_config(path)


if __name__ == "__main__":
    unittest.main()
