import json
from contextlib import ExitStack
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import douyin_keep_streak as streak

TODAY = date(2026, 12, 21)
FRIENDS = ["好友甲", "好友乙", "好友丙", "好友丁"]


class FixedDate(date):
    current_day = TODAY

    @classmethod
    def today(cls):
        return cls.current_day


class DailyCompletionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.record = self.directory / "last_completed_date.csv"
        self.progress = self.directory / "friend_daily_progress.csv"
        FixedDate.current_day = TODAY
        self.patch("date", FixedDate)
        self.patch("LAST_COMPLETED_DATE_FILE", self.record)
        self.patch("FRIEND_PROGRESS_FILE", self.progress)
        self.patch("RUN_REPORT_PATH", str(self.directory / "summary.json"))
        self.patch("TARGET_FRIENDS", FRIENDS.copy())
        self.patch("DRY_RUN_OPEN_CHAT_ONLY", False)
        self.patch("STARTED_EDGE_PID", None)
        self.patch("_load_local_config_once")
        self.patch("_close_started_edge_process")
        self.patch("_sleep_random")
        self.driver = self.patch("_build_driver")
        self.chat = self.patch("_open_chat_for_friend", return_value=True)
        self.patch("_open_message_page")

    def patch(self, name, *args, **kwargs):
        patcher = patch.object(streak, name, *args, **kwargs)
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def statuses(self, day=TODAY):
        return streak._load_friend_progress(day)

    def report(self):
        return json.loads(Path(streak.RUN_REPORT_PATH).read_text(encoding="utf-8"))

    def seed_successes(self, names=FRIENDS, day=TODAY):
        targets = [streak._normalize_target(name) for name in names]
        streak._save_friend_progress(day, targets, {(name, name): ("success", "verified_success") for name in names})

    def attempted(self):
        return [call.args[1].confirm for call in self.chat.call_args_list]

    def test_first_run_persists_each_success_before_grand_date(self):
        def handle(_driver, friend):
            self.assertFalse(self.record.exists())
            for earlier in FRIENDS[:FRIENDS.index(friend.confirm)]:
                self.assertEqual(self.statuses()[(earlier, earlier)][0], "success")
            return True
        self.chat.side_effect = handle
        self.assertTrue(all(item.ok for item in streak.run_once()))
        self.assertEqual(self.attempted(), FRIENDS)
        self.assertEqual(streak._load_last_completed_date(), TODAY)
        self.assertTrue(self.report()["ok"])

    def test_partial_failure_retries_only_failed_person_from_csv(self):
        self.chat.side_effect = [True, False, True, True]
        self.assertFalse(streak.run_once()[1].ok)
        self.assertFalse(self.record.exists())
        self.assertFalse(self.report()["ok"])
        self.assertEqual(self.statuses()[(FRIENDS[1], FRIENDS[1])][0], "failed")
        self.chat.reset_mock(side_effect=True)
        self.chat.return_value = True
        self.assertTrue(all(item.ok for item in streak.run_once()))
        self.assertEqual(self.attempted(), [FRIENDS[1]])
        self.assertEqual(streak._load_last_completed_date(), TODAY)

    def test_all_confirmed_skips_browser_even_without_grand_date(self):
        self.seed_successes()
        self.assertTrue(all(item.detail == "cached_success" for item in streak.run_once()))
        self.driver.assert_not_called()
        self.assertEqual(streak._load_last_completed_date(), TODAY)

    def test_today_date_alone_cannot_skip_unconfirmed_people(self):
        streak._save_last_completed_date(TODAY)
        self.chat.return_value = False
        streak.run_once()
        self.assertEqual(self.attempted(), FRIENDS)
        self.assertFalse(self.record.exists())

    def test_adding_friend_after_full_success_runs_only_new_person(self):
        self.seed_successes()
        streak._save_last_completed_date(TODAY)
        streak.TARGET_FRIENDS.append("新增好友")
        self.assertTrue(all(item.ok for item in streak.run_once()))
        self.assertEqual(self.attempted(), ["新增好友"])

    def test_removing_failed_friend_allows_completion_without_browser(self):
        self.seed_successes(FRIENDS[:3])
        streak.TARGET_FRIENDS = FRIENDS[:3]
        self.assertTrue(all(item.ok for item in streak.run_once()))
        self.driver.assert_not_called()

    def test_changing_search_does_not_reuse_old_identity(self):
        self.seed_successes()
        streak.TARGET_FRIENDS[0] = {"search": "新搜索标识", "confirm": FRIENDS[0]}
        streak.run_once()
        self.assertEqual(self.attempted(), [FRIENDS[0]])
        self.assertIn(("新搜索标识", FRIENDS[0]), self.statuses())

    def test_duplicates_processed_once(self):
        streak.TARGET_FRIENDS += [FRIENDS[0]]
        self.assertEqual(len(streak.run_once()), 4)
        self.assertEqual(self.attempted(), FRIENDS)

    def test_old_successes_not_reused_next_day(self):
        self.seed_successes(day=TODAY - timedelta(days=1))
        streak.run_once()
        self.assertEqual(self.attempted(), FRIENDS)
        self.assertEqual(len(self.statuses()), 4)

    def test_midnight_cannot_mark_previous_successes_for_new_day(self):
        def handle(_driver, _friend):
            FixedDate.current_day = TODAY + timedelta(days=1)
            return True
        self.chat.side_effect = handle
        self.assertFalse(any(item.ok for item in streak.run_once()))
        self.assertFalse(self.record.exists())
        self.assertEqual(len(self.attempted()), 1)
        self.assertFalse(self.report()["ok"])
        self.assertFalse(self.statuses(TODAY + timedelta(days=1)))

    def test_one_person_exception_does_not_prevent_other_successes(self):
        self.chat.side_effect = [True, RuntimeError("one person failed"), True, True]
        self.assertEqual([item.ok for item in streak.run_once()], [True, False, True, True])
        self.assertEqual(len(self.attempted()), 4)
        self.assertFalse(self.record.exists())

    def test_interruption_preserves_success_for_retry(self):
        self.chat.side_effect = [True, KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            streak.run_once()
        self.assertEqual(self.statuses()[(FRIENDS[0], FRIENDS[0])][0], "success")
        self.assertFalse(self.report()["ok"])
        self.chat.reset_mock(side_effect=True)
        self.chat.return_value = True
        streak.run_once()
        self.assertEqual(self.attempted(), FRIENDS[1:])

    def test_browser_failure_cannot_create_grand_date_or_report_success(self):
        self.driver.side_effect = RuntimeError("browser failed")
        with self.assertRaises(RuntimeError):
            streak.run_once()
        self.assertFalse(self.record.exists())
        self.assertFalse(self.report()["ok"])
        self.assertEqual(self.report()["expected_count"], 4)

    def test_empty_configuration_is_not_success(self):
        streak.TARGET_FRIENDS = []
        with self.assertRaises(ValueError):
            streak.run_once()
        self.assertFalse(self.report()["ok"])
        self.assertFalse(self.record.exists())

    def test_dry_run_never_writes_success_even_when_chat_returns_true(self):
        streak.DRY_RUN_OPEN_CHAT_ONLY = True
        self.assertFalse(any(item.ok for item in streak.run_once()))
        self.assertFalse(self.record.exists())
        self.assertFalse(self.progress.exists())
        self.assertFalse(self.report()["ok"])

    def test_dry_run_preserves_existing_state(self):
        self.seed_successes(FRIENDS[:1])
        streak._save_last_completed_date(TODAY)
        before = (self.record.read_bytes(), self.progress.read_bytes())
        streak.DRY_RUN_OPEN_CHAT_ONLY = True
        streak.run_once()
        self.assertEqual((self.record.read_bytes(), self.progress.read_bytes()), before)

    def test_corrupt_progress_cannot_bypass_work_with_today_date(self):
        for data in ("broken\n", "date,search,confirm,status,detail\ninvalid,a,a,success,x\n"):
            with self.subTest(data=data):
                self.progress.write_text(data, encoding="utf-8")
                streak._save_last_completed_date(TODAY)
                self.chat.reset_mock()
                streak.run_once()
                self.assertEqual(self.attempted(), FRIENDS)

    def test_progress_write_failure_aborts_before_sending(self):
        with patch.object(streak, "_save_friend_progress", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                streak.run_once()
        self.driver.assert_not_called()
        self.assertFalse(self.record.exists())

    def test_grand_date_write_failure_keeps_successes_for_recovery(self):
        with patch.object(streak, "_save_last_completed_date", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                streak.run_once()
        self.assertEqual(len(self.statuses()), 4)
        self.assertFalse(self.record.exists())
        self.driver.reset_mock()
        streak.run_once()
        self.driver.assert_not_called()
        self.assertEqual(streak._load_last_completed_date(), TODAY)

    def test_atomic_failure_preserves_old_progress_and_removes_temp(self):
        self.seed_successes()
        before = self.progress.read_bytes()
        with patch.object(streak.os, "replace", side_effect=OSError("disk failed")):
            with self.assertRaises(OSError):
                streak._save_friend_progress(TODAY, streak._configured_targets(), {})
        self.assertEqual(self.progress.read_bytes(), before)
        self.assertEqual(list(self.directory.glob("*.tmp")), [])

    def test_report_cannot_be_success_for_zero_or_incomplete_results(self):
        now = datetime.now()
        for results in ([], [streak.TargetResult("好友甲", True, "verified_success")]):
            streak._write_run_report(results, now, now, expected_count=4)
            self.assertFalse(self.report()["ok"])

    def test_main_returns_failure_if_someone_unconfirmed(self):
        self.patch("DAILY_RUN_AT", None)
        self.chat.return_value = False
        self.assertEqual(streak.main(), 1)

    def test_startup_logs_paths_and_confirmed_pending_counts(self):
        self.seed_successes(FRIENDS[:2])
        with self.assertLogs(streak.log, level="INFO") as captured:
            streak.run_once()
        text = "\n".join(captured.output)
        self.assertIn(str(Path(streak.__file__).resolve()), text)
        self.assertIn(str(self.record), text)
        self.assertIn("今日已确认成功：2，待处理：2", text)


class SendConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.driver = MagicMock()
        self.friend = streak.TargetFriend("测试好友", "测试好友")

    def test_no_new_server_id_is_failure(self):
        with patch.object(streak, "_wait_for_server_message", return_value=None), patch.object(streak, "_reopen_and_confirm_id") as reopen:
            self.assertFalse(streak._confirm_message_sent(self.driver, "1", {"100"}, self.friend))
        reopen.assert_not_called()

    def test_reopened_chat_must_contain_exact_new_id(self):
        with patch.object(streak, "_wait_for_server_message", return_value="200"), patch.object(streak, "_reopen_and_confirm_id", return_value=False) as reopen:
            self.assertFalse(streak._confirm_message_sent(self.driver, "1", {"100"}, self.friend))
        reopen.assert_called_once_with(self.driver, self.friend, "200", "1")

    def test_new_id_survives_reload_is_success(self):
        with patch.object(streak, "_wait_for_server_message", return_value="200"), patch.object(streak, "_reopen_and_confirm_id", return_value=True):
            self.assertTrue(streak._confirm_message_sent(self.driver, "1", {"100"}, self.friend))

    def test_unchanged_count_with_replaced_old_message_confirms_new_id(self):
        with patch.object(streak, "_matching_server_ids", return_value={"200", "300"}), patch.object(streak.time, "monotonic", side_effect=[0, 0]):
            self.assertEqual(streak._wait_for_server_message(self.driver, "1", {"100", "200"}), "300")

    def test_same_old_ids_cannot_confirm_a_new_send(self):
        with patch.object(streak, "_matching_server_ids", return_value={"100"}), patch.object(streak.time, "monotonic", side_effect=[0, 0, 20]), patch.object(streak.time, "sleep"):
            self.assertIsNone(streak._wait_for_server_message(self.driver, "1", {"100"}))

    def test_reopen_selects_target_and_does_not_compare_visible_counts(self):
        rows = [{"id":"200", "text":"1", "outgoing":True, "settled":True}]
        with patch.object(streak, "_open_existing_chat_from_left_list", return_value=object()) as reopen, patch.object(streak, "_server_message_snapshot", return_value=rows):
            self.assertTrue(streak._reopen_and_confirm_id(self.driver, self.friend, "200", "1"))
        reopen.assert_called_once_with(self.driver, self.friend)
        self.driver.refresh.assert_not_called()

    def test_reload_showing_only_old_identical_text_is_failure(self):
        rows = [{"id":"100", "text":"1", "outgoing":True, "settled":True}]
        with patch.object(streak, "_open_existing_chat_from_left_list", return_value=object()), patch.object(streak, "_server_message_snapshot", return_value=rows), patch.object(streak.time, "monotonic", side_effect=[0, 0, 20]), patch.object(streak.time, "sleep"):
            self.assertFalse(streak._reopen_and_confirm_id(self.driver, self.friend, "200", "1"))

    def test_reload_missing_chat_box_is_failure(self):
        with patch.object(streak, "_open_existing_chat_from_left_list", return_value=None):
            self.assertFalse(streak._reopen_and_confirm_id(self.driver, self.friend, "200"))


class OpenChatResultTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.driver = MagicMock()
        self.friend = streak.TargetFriend("测试好友", "测试好友")
        self.stack.enter_context(patch.object(streak.time, "sleep"))
        self.stack.enter_context(patch.object(streak, "SKIP_IF_TODAY_ALREADY_ACTIVE", False))
        self.stack.enter_context(patch.object(streak, "DRY_RUN_OPEN_CHAT_ONLY", False))
        for name in ("_wait_for_any", "_find_clickable_text", "_wait_for_message_box"):
            self.stack.enter_context(patch.object(streak, name, return_value=MagicMock()))
        for name in ("_click_message_button_for_target", "_insert_message_text", "_click_send_button"):
            self.stack.enter_context(patch.object(streak, name, return_value=True))
        self.stack.enter_context(patch.object(streak, "_save_failure_screenshot"))
        self.stack.enter_context(patch.object(streak, "_matching_server_ids", return_value={"100"}))
        self.confirm = self.stack.enter_context(patch.object(streak, "_confirm_message_sent", return_value=False))

    def test_send_action_without_confirmation_cannot_return_success(self):
        self.assertFalse(streak._open_chat_for_friend(self.driver, self.friend))
        self.confirm.assert_called_once()

    def test_confirmed_send_returns_success(self):
        self.confirm.return_value = True
        self.assertTrue(streak._open_chat_for_friend(self.driver, self.friend))

    def test_dry_run_cannot_return_success(self):
        with patch.object(streak, "DRY_RUN_OPEN_CHAT_ONLY", True):
            self.assertFalse(streak._open_chat_for_friend(self.driver, self.friend))
        self.confirm.assert_not_called()

    def test_existing_today_message_requires_reopening_same_target(self):
        with patch.object(streak, "SKIP_IF_TODAY_ALREADY_ACTIVE", True), patch.object(streak, "_left_list_shows_today_activity", return_value=(False, "")), patch.object(streak, "_today_server_message_id", return_value="200"), patch.object(streak, "_reopen_and_confirm_id", return_value=False) as reopen:
            self.assertFalse(streak._open_chat_for_friend(self.driver, self.friend))
        reopen.assert_called_once_with(self.driver, self.friend, "200")
        self.confirm.assert_not_called()


if __name__ == "__main__":
    unittest.main()
