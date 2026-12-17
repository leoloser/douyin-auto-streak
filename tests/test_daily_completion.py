import csv
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import douyin_keep_streak as streak


TODAY = date(2026, 12, 14)
YESTERDAY = TODAY - timedelta(days=1)
FRIEND_NAMES = ["好友甲", "好友乙", "好友丙", "好友丁"]


class FixedDate(date):
    @classmethod
    def today(cls):
        return TODAY


class DailyCompletionTests(unittest.TestCase):
    def setUp(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        self.directory = Path(temporary_directory.name)
        self.record = self.directory / "last_completed_date.csv"
        self.patch("LAST_COMPLETED_DATE_FILE", self.record)
        self.patch("date", FixedDate)
        self.patch("DRY_RUN_OPEN_CHAT_ONLY", False)
        self.patch("TARGET_FRIENDS", FRIEND_NAMES)
        self.load_config = self.patch("_load_local_config_once")
        self.close_edge = self.patch("_close_started_edge_process")
        self.write_report = self.patch("_write_run_report")
        self.patch("STARTED_EDGE_PID", None)
        self.build_driver = self.patch("_build_driver")
        self.open_page = self.patch("_open_message_page")
        self.open_chat = self.patch("_open_chat_for_friend", return_value=True)
        self.patch("_sleep_random")

    def patch(self, name, *args, **kwargs):
        patcher = patch.object(streak, name, *args, **kwargs)
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def write_date(self, completed_on):
        self.record.write_text(completed_on.isoformat() + "\n", encoding="utf-8")

    def assert_recorded(self, completed_on):
        with self.record.open(encoding="utf-8", newline="") as record:
            self.assertEqual(list(csv.reader(record)), [[completed_on.isoformat()]])

    def test_today_skips_before_any_browser_or_message_action(self):
        self.write_date(TODAY)
        previous_contents = self.record.read_bytes()

        self.assertEqual(streak.run_once(), [])

        self.build_driver.assert_not_called()
        self.open_page.assert_not_called()
        self.open_chat.assert_not_called()
        self.load_config.assert_not_called()
        self.close_edge.assert_not_called()
        self.write_report.assert_not_called()
        self.assertEqual(self.record.read_bytes(), previous_contents)

    def test_first_success_creates_one_date_for_all_configured_friends(self):
        results = streak.run_once()

        expected_names = FRIEND_NAMES
        self.assertEqual([item.friend for item in results], expected_names)
        self.assertTrue(all(item.ok for item in results))
        self.assertEqual(
            [call.args[1].confirm for call in self.open_chat.call_args_list],
            expected_names,
        )
        self.assert_recorded(TODAY)
        self.load_config.assert_called_once()
        self.close_edge.assert_called_once()
        self.write_report.assert_called_once()

        self.build_driver.reset_mock()
        self.open_chat.reset_mock()
        self.assertEqual(streak.run_once(), [])
        self.build_driver.assert_not_called()
        self.open_chat.assert_not_called()

    def test_startup_logs_source_and_date_check_even_when_skipped(self):
        self.write_date(TODAY)

        with self.assertLogs(streak.log, level="INFO") as captured:
            self.assertEqual(streak.run_once(), [])

        output = "\n".join(captured.output)
        self.assertIn(str(Path(streak.__file__).resolve()), output)
        self.assertIn(str(self.record), output)
        self.assertIn(f"今天={TODAY.isoformat()}", output)
        self.assertIn(f"上次成功={TODAY.isoformat()}", output)
        self.assertIn("跳过本次执行", output)
        self.assertNotIn("本次目标好友数量", output)
        self.build_driver.assert_not_called()

    def test_startup_logs_missing_record_and_loaded_target_count(self):
        self.patch("TARGET_FRIENDS", ["默认好友"])

        def load_config():
            streak.TARGET_FRIENDS = FRIEND_NAMES.copy()

        self.load_config.side_effect = load_config

        with self.assertLogs(streak.log, level="INFO") as captured:
            self.assertEqual(len(streak.run_once()), 4)

        output = "\n".join(captured.output)
        self.assertIn("上次成功=无有效记录", output)
        self.assertIn("本次目标好友数量：4", output)
        self.assert_recorded(TODAY)

    def test_yesterdays_record_runs_and_is_replaced_instead_of_appended(self):
        self.write_date(YESTERDAY)

        self.assertEqual(len(streak.run_once()), 4)

        self.assert_recorded(TODAY)

    def test_a_week_old_record_runs_normally(self):
        self.write_date(TODAY - timedelta(days=7))

        self.assertEqual(len(streak.run_once()), 4)

        self.assert_recorded(TODAY)

    def test_next_day_runs_again(self):
        self.write_date(TODAY)
        tomorrow = TODAY + timedelta(days=1)
        with patch.object(FixedDate, "today", return_value=tomorrow):
            self.assertEqual(len(streak.run_once()), 4)

        self.assert_recorded(tomorrow)

    def test_partial_failure_preserves_previous_date_and_allows_retry(self):
        self.write_date(YESTERDAY)
        self.open_chat.side_effect = [True, False, True, True]

        results = streak.run_once()

        self.assertEqual([item.ok for item in results], [True, False, True, True])
        self.assert_recorded(YESTERDAY)
        self.open_chat.side_effect = None
        self.assertEqual(len(streak.run_once()), 4)
        self.assert_recorded(TODAY)

    def test_all_failed_does_not_create_record(self):
        self.open_chat.return_value = False

        self.assertEqual(len(streak.run_once()), 4)

        self.assertFalse(self.record.exists())

    def test_dry_run_does_not_create_record(self):
        self.patch("DRY_RUN_OPEN_CHAT_ONLY", True)

        self.assertEqual(len(streak.run_once()), 4)

        self.assertFalse(self.record.exists())

    def test_dry_run_preserves_previous_date(self):
        self.write_date(YESTERDAY)
        self.patch("DRY_RUN_OPEN_CHAT_ONLY", True)

        streak.run_once()

        self.assert_recorded(YESTERDAY)

    def test_browser_start_failure_preserves_previous_date(self):
        self.write_date(YESTERDAY)
        self.build_driver.side_effect = RuntimeError("browser start failed")

        with self.assertRaisesRegex(RuntimeError, "browser start failed"):
            streak.run_once()

        self.assert_recorded(YESTERDAY)
        self.open_chat.assert_not_called()

    def test_page_failure_does_not_create_record(self):
        self.open_page.side_effect = RuntimeError("page failed")

        with self.assertRaisesRegex(RuntimeError, "page failed"):
            streak.run_once()

        self.assertFalse(self.record.exists())
        self.open_chat.assert_not_called()

    def test_interruption_does_not_mark_complete(self):
        self.write_date(YESTERDAY)
        self.open_chat.side_effect = [True, KeyboardInterrupt()]

        with self.assertRaises(KeyboardInterrupt):
            streak.run_once()

        self.assert_recorded(YESTERDAY)

    def test_invalid_or_empty_table_runs_and_repairs_after_success(self):
        for contents in ("", "invalid-date\n", "2026-02-30\n", "2026-12-14,extra\n", "2026-12-14\n2026-12-14\n", "\ufffd\n"):
            with self.subTest(contents=contents):
                self.record.write_text(contents, encoding="utf-8")

                self.assertEqual(len(streak.run_once()), 4)

                self.assert_recorded(TODAY)

    def test_excel_utf8_bom_date_is_recognized(self):
        self.record.write_text(TODAY.isoformat() + "\n", encoding="utf-8-sig")

        self.assertEqual(streak.run_once(), [])

        self.build_driver.assert_not_called()

    def test_changing_working_directory_still_uses_same_record(self):
        original_directory = Path.cwd()
        self.addCleanup(os.chdir, original_directory)
        other_directory = self.directory / "other"
        other_directory.mkdir()
        os.chdir(other_directory)

        self.assertEqual(len(streak.run_once()), 4)
        self.assert_recorded(TODAY)
        self.assertFalse((other_directory / self.record.name).exists())
        self.assertEqual(streak.run_once(), [])

    def test_failed_atomic_replace_preserves_date_and_removes_temporary_file(self):
        self.write_date(YESTERDAY)
        with patch.object(streak.os, "replace", side_effect=OSError("disk error")):
            with self.assertRaisesRegex(OSError, "disk error"):
                streak.run_once()

        self.assert_recorded(YESTERDAY)
        self.assertEqual(list(self.directory.glob(".last_completed_date.*.tmp")), [])

    def test_empty_friend_list_does_not_mark_complete(self):
        self.patch("TARGET_FRIENDS", [])

        with self.assertRaisesRegex(ValueError, "target_friends"):
            streak.run_once()

        self.assertFalse(self.record.exists())
        self.build_driver.assert_not_called()

    def test_date_is_updated_only_after_every_friend_finishes(self):
        self.write_date(YESTERDAY)

        def process_friend(_driver, _friend):
            self.assert_recorded(YESTERDAY)
            return True

        self.open_chat.side_effect = process_friend

        self.assertEqual(len(streak.run_once()), 4)

        self.assert_recorded(TODAY)

    def test_finishing_after_midnight_records_the_completion_date(self):
        tomorrow = TODAY + timedelta(days=1)
        with patch.object(FixedDate, "today", side_effect=[TODAY, tomorrow]):
            self.assertEqual(len(streak.run_once()), 4)

        self.assert_recorded(tomorrow)


if __name__ == "__main__":
    unittest.main()
