#!/usr/bin/env python3
"""Unit tests for st_memory_watcher.py (every-5-keep-1 trigger, dormant guard, settle delay)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import st_memory_tool as smt  # noqa: E402
import st_memory_watcher as smw  # noqa: E402


class TestStMemoryWatcher(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="st_watcher_test_"))
        self.user_root = self.tmp / "data" / "default-user"
        (self.user_root / "chats" / "旧角色").mkdir(parents=True)
        (self.user_root / "worlds").mkdir(parents=True)
        self.paths = smt.get_paths(self.tmp, "default-user")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_chat(self, char_folder: str, filename: str, num_floors: int, mtime_offset: float = -60.0) -> Path:
        d = self.user_root / "chats" / char_folder
        d.mkdir(parents=True, exist_ok=True)
        p = d / filename
        lines = [json.dumps({"user_name": "玩家", "character_name": "unused", "chat_metadata": {}}, ensure_ascii=False)]
        for i in range(num_floors):
            lines.append(json.dumps({"name": char_folder, "is_user": bool(i % 2), "mes": f"第 {i} 楼内容"}, ensure_ascii=False))
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        ts = time.time() + mtime_offset
        os.utime(p, (ts, ts))
        return p

    def test_five_leave_one_math_and_settle_delay(self) -> None:
        now = 1000.0
        # 5 floors (0..4), keep_tail=1 -> eligible_to=3 -> only 4 eligible floors (< 5) -> wait
        d1 = smw.evaluate_chat_trigger(
            status={"total_floors": 5, "covered_to_floor": -1, "mtime": now - 60},
            prev_record={"baseline_floors": 0, "activated": True},
            every=5,
            keep_tail=1,
            settle_seconds=30,
            now_ts=now,
        )
        self.assertFalse(d1["should_trigger"])
        self.assertEqual(d1["eligible_to_floor"], 3)
        self.assertEqual(d1["eligible_new_floors"], 4)

        # 6 floors (0..5), keep_tail=1 -> eligible_to=4 -> 5 eligible floors, but mtime only 10s ago -> settling
        d2 = smw.evaluate_chat_trigger(
            status={"total_floors": 6, "covered_to_floor": -1, "mtime": now - 10},
            prev_record={"baseline_floors": 0, "activated": True},
            every=5,
            keep_tail=1,
            settle_seconds=30,
            now_ts=now,
        )
        self.assertFalse(d2["should_trigger"])
        self.assertIn("settling", d2["reason"])

        # Same 6 floors after 35s quiet -> TRIGGER up to floor 4 (leaves floor 5 as buffer!)
        d3 = smw.evaluate_chat_trigger(
            status={"total_floors": 6, "covered_to_floor": -1, "mtime": now - 35},
            prev_record={"baseline_floors": 0, "activated": True},
            every=5,
            keep_tail=1,
            settle_seconds=30,
            now_ts=now,
        )
        self.assertTrue(d3["should_trigger"])
        self.assertEqual(d3["eligible_to_floor"], 4)

        # After floor 4 is summarized, 10 floors (0..9) -> eligible_to=8 (8-4=4 < 5) -> wait
        d4 = smw.evaluate_chat_trigger(
            status={"total_floors": 10, "covered_to_floor": 4, "mtime": now - 60},
            prev_record={"baseline_floors": 0, "activated": True},
            every=5,
            keep_tail=1,
            settle_seconds=30,
            now_ts=now,
        )
        self.assertFalse(d4["should_trigger"])

        # 11 floors (0..10) -> eligible_to=9 (9-4=5 >= 5) -> TRIGGER up to floor 9 (leaves floor 10!)
        d5 = smw.evaluate_chat_trigger(
            status={"total_floors": 11, "covered_to_floor": 4, "mtime": now - 60},
            prev_record={"baseline_floors": 0, "activated": True},
            every=5,
            keep_tail=1,
            settle_seconds=30,
            now_ts=now,
        )
        self.assertTrue(d5["should_trigger"])
        self.assertEqual(d5["eligible_to_floor"], 9)

    def test_dormant_existing_chat_skipped_but_new_chat_triggers(self) -> None:
        # Existing old chat with 20 floors before watcher boot
        self._write_chat("旧角色", "旧角色 - old.jsonl", num_floors=20, mtime_offset=-3600)
        state: dict = {"version": 1, "chats": {}}

        # Boot poll: should baseline old chat without triggering
        ev1 = smw.poll_once(
            paths=self.paths,
            state=state,
            every=5,
            keep_tail=1,
            settle_seconds=30,
            agy_bin=Path("/bin/true"),
            model=None,
            timeout_sec=30,
            include_existing=False,
            dry_run=True,
        )
        self.assertEqual(ev1, [])
        self.assertTrue(state.get("initialized"))

        # Brand-new chat created AFTER boot with 6 floors (0..5) -> triggers up to floor 4!
        new_chat = self._write_chat("新角色", "新角色 - live.jsonl", num_floors=6, mtime_offset=-45)
        ev2 = smw.poll_once(
            paths=self.paths,
            state=state,
            every=5,
            keep_tail=1,
            settle_seconds=30,
            agy_bin=Path("/bin/true"),
            model=None,
            timeout_sec=30,
            include_existing=False,
            dry_run=True,
        )
        self.assertEqual(len(ev2), 1)
        self.assertEqual(ev2[0]["chat"], str(new_chat))
        self.assertEqual(ev2[0]["to_floor"], 4)

    def test_publish_job_status_preserves_books(self) -> None:
        sync_file = self.tmp / "sync-state.json"
        sync_file.write_text(
            json.dumps({"version": 2, "books": {"AGY记忆-测试": {"version": 123, "coveredToFloor": 4}}}, ensure_ascii=False),
            encoding="utf-8",
        )
        smw.publish_job_status(
            sync_state_path=sync_file,
            chat_stem="测试 - 2026",
            char_folder="测试",
            target_book="AGY记忆-测试",
            job_id=999,
            status="running",
            to_floor=9,
        )
        s1 = json.loads(sync_file.read_text(encoding="utf-8"))
        self.assertEqual(s1["books"]["AGY记忆-测试"]["version"], 123)
        self.assertEqual(s1["jobs"]["测试 - 2026"]["status"], "running")
        self.assertEqual(s1["jobs"]["测试 - 2026"]["toFloor"], 9)

        smw.publish_job_status(
            sync_state_path=sync_file,
            chat_stem="测试 - 2026",
            char_folder="测试",
            target_book="AGY记忆-测试",
            job_id=999,
            status="ok",
            to_floor=9,
            covered_to_floor=9,
        )
        s2 = json.loads(sync_file.read_text(encoding="utf-8"))
        self.assertEqual(s2["jobs"]["测试 - 2026"]["status"], "ok")
        self.assertEqual(s2["jobs"]["测试 - 2026"]["coveredToFloor"], 9)

    def test_ui_config_override_and_dashboard_snapshot(self) -> None:
        self._write_chat("档案角色", "档案角色 - 01.jsonl", num_floors=8, mtime_offset=-120)
        cfg = smw.resolve_effective_config(
            cli_every=5,
            cli_keep_tail=1,
            ui_control={"config": {"paused": True, "every": 8, "keepTail": 2}},
        )
        self.assertTrue(cfg["paused"])
        self.assertEqual(cfg["every"], 8)
        self.assertEqual(cfg["keep_tail"], 2)

        state: dict = {"version": 2, "chats": {}, "history": [], "last_command_id": 0}
        snap = smw.publish_dashboard_state(
            paths=self.paths,
            state=state,
            effective_cfg=cfg,
            model="gemini-4-neon-low",
            poll_seconds=15.0,
            settle_seconds=30.0,
        )
        dash_file = smw.get_dashboard_state_path(self.paths)
        self.assertTrue(dash_file.is_file())
        self.assertTrue(snap["watcher"]["paused"])
        self.assertEqual(snap["watcher"]["every"], 8)
        self.assertEqual(len(snap["chats"]), 1)
        self.assertEqual(snap["chats"][0]["charFolder"], "档案角色")
        self.assertEqual(snap["chats"][0]["totalFloors"], 8)

    def test_manual_summarize_command_dedup(self) -> None:
        self._write_chat("手动角色", "手动角色 - 01.jsonl", num_floors=4, mtime_offset=-10)
        state: dict = {"version": 2, "chats": {}, "history": [], "last_command_id": 0}
        ui_ctrl = {"command": {"id": 1001, "action": "summarize_now", "chatStem": "手动角色 - 01", "keepTail": 0}}
        ran1 = smw.handle_ui_command(
            paths=self.paths,
            state=state,
            ui_control=ui_ctrl,
            effective_cfg={"paused": False, "every": 5, "keep_tail": 1},
            agy_bin=Path("/bin/true"),
            model=None,
            timeout_sec=30,
            poll_seconds=15.0,
            settle_seconds=30.0,
            dry_run=True,
        )
        self.assertTrue(ran1)
        self.assertEqual(state["last_command_id"], 1001)

        # Same command id must not re-run
        ran2 = smw.handle_ui_command(
            paths=self.paths,
            state=state,
            ui_control=ui_ctrl,
            effective_cfg={"paused": False, "every": 5, "keep_tail": 1},
            agy_bin=Path("/bin/true"),
            model=None,
            timeout_sec=30,
            poll_seconds=15.0,
            settle_seconds=30.0,
            dry_run=True,
        )
        self.assertFalse(ran2)

    def test_user_dir_forwarding_and_privacy_redaction(self) -> None:
        prompt = smw.build_headless_prompt("/tmp/alice.jsonl", 9, self.tmp, user_dir="alice")
        self.assertIn('--user-dir "alice"', prompt)
        self.assertEqual(prompt.count('--user-dir "alice"'), 3)

        self._write_chat("隐私角色", "隐私角色 - 01.jsonl", num_floors=6, mtime_offset=-120)
        state: dict = {"version": 2, "chats": {}, "history": [], "last_command_id": 0}
        snap = smw.publish_dashboard_state(
            paths=self.paths,
            state=state,
            effective_cfg={"paused": False, "every": 5, "keep_tail": 1},
            model=None,
            poll_seconds=15.0,
            settle_seconds=30.0,
            include_summaries=False,
        )
        self.assertTrue(snap["watcher"]["summariesRedacted"])
        self.assertEqual(snap["summaries"], {})

    def test_clean_agy_env_strips_stale_agent_vars_and_dead_proxy_but_keeps_live(self) -> None:
        import socket

        # Bind a live local listener to simulate Clash/V2Ray proxy
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        live_port = srv.getsockname()[1]

        # Grab an unused port for dead sandbox proxy
        dead_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        dead_sock.bind(("127.0.0.1", 0))
        dead_port = dead_sock.getsockname()[1]
        dead_sock.close()

        try:
            dirty = {
                "HOME": "/tmp",
                "PATH": "/usr/bin:/bin",
                "ANTIGRAVITY_AGENT": "1",
                "ANTIGRAVITY_LS_ADDRESS": "localhost:37607",
                "RPC_PROXY_DEST_OVERRIDE": f"127.0.0.1:{dead_port}",
                "SERVER_AUTHORIZATION_ENABLED_ASK_TO_USE": "false",
                "HTTP_PROXY": f"http://127.0.0.1:{dead_port}",
                "HTTPS_PROXY": f"http://127.0.0.1:{live_port}",
            }
            cleaned = smw.build_clean_agy_env(dirty)
            self.assertNotIn("ANTIGRAVITY_AGENT", cleaned)
            self.assertNotIn("ANTIGRAVITY_LS_ADDRESS", cleaned)
            self.assertNotIn("RPC_PROXY_DEST_OVERRIDE", cleaned)
            self.assertNotIn("SERVER_AUTHORIZATION_ENABLED_ASK_TO_USE", cleaned)
            self.assertNotIn("HTTP_PROXY", cleaned)
            self.assertEqual(cleaned.get("HTTPS_PROXY"), f"http://127.0.0.1:{live_port}")
        finally:
            srv.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
