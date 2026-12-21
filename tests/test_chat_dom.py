import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import douyin_keep_streak as streak


class ChatDomTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for offline DOM fixtures")
    def test_browser_detection_against_dom_fixtures(self):
        driver = MagicMock()
        driver.execute_script.return_value = {"ok": False}
        streak._chat_has_today_activity(driver, object())
        scan = driver.execute_script.call_args.args[0]
        driver.execute_script.return_value = 0
        streak._outgoing_message_count(driver, object(), "1")
        count = driver.execute_script.call_args.args[0]
        result = subprocess.run(
            [shutil.which("node"), str(Path(__file__).with_name("chat_dom_fixture.cjs"))],
            input=json.dumps({"scan": scan, "count": count}), capture_output=True,
            text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("10 offline DOM scenarios passed", result.stdout)
