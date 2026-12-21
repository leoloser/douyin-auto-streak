import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import douyin_keep_streak as streak


class ChatDomTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for offline DOM fixtures")
    def test_server_snapshot_against_observed_dom_schema(self):
        driver = MagicMock()
        driver.execute_script.return_value = []
        streak._server_message_snapshot(driver)
        snapshot = driver.execute_script.call_args.args[0]
        result = subprocess.run(
            [shutil.which("node"), str(Path(__file__).with_name("chat_dom_fixture.cjs"))],
            input=json.dumps({"snapshot": snapshot}), capture_output=True,
            text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("server-ID DOM scenarios passed", result.stdout)

    def test_old_date_without_clock_does_not_become_today(self):
        driver = MagicMock()
        driver.execute_script.return_value = [
            {"label":"昨天", "id":"100"}, {"label":"10:00", "id":"200"},
        ]
        self.assertFalse(any(row["today"] for row in streak._server_message_snapshot(driver)))

    def test_clock_wrap_after_old_date_means_new_day(self):
        driver = MagicMock()
        driver.execute_script.return_value = [
            {"label":"昨天 23:55", "id":"100"}, {"label":"00:01", "id":"200"},
        ]
        rows = streak._server_message_snapshot(driver)
        self.assertFalse(rows[0]["today"])
        self.assertTrue(rows[1]["today"])

    def test_message_without_own_label_inherits_today_segment(self):
        driver = MagicMock()
        driver.execute_script.return_value = [
            {"label":"刚刚", "id":"100"}, {"label":"", "id":"200"},
        ]
        self.assertTrue(all(row["today"] for row in streak._server_message_snapshot(driver)))
