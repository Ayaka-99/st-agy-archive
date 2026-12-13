#!/usr/bin/env python3
"""Self-contained unit tests for st_memory_tool.py (Obsidian Archive MIT release)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_PATH = Path(__file__).resolve().parent / "st_memory_tool.py"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL_PATH), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestStMemoryTool(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="st_obsidian_test_"))
        self.user_root = self.tmp / "data" / "default-user"
        (self.user_root / "chats" / "林晚晴").mkdir(parents=True)
        (self.user_root / "worlds").mkdir(parents=True)
        (self.tmp / "public" / "scripts" / "extensions" / "third-party" / "agy-memory-sync").mkdir(parents=True)
        (self.user_root / "settings.json").write_text(
            json.dumps({"world_info_settings": {"world_info": {"charLore": []}}}),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_chat(self, char_folder: str, filename: str, header: dict, messages: list[dict]) -> Path:
        chat_dir = self.user_root / "chats" / char_folder
        chat_dir.mkdir(parents=True, exist_ok=True)
        p = chat_dir / filename
        lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(m, ensure_ascii=False) for m in messages]
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p

    def test_standalone_original_template_and_native_acu_render(self) -> None:
        """
        Verify standalone operation with ZERO external database extensions installed:
          1. Falls back to built-in MIT Obsidian Archive 4-sheet default template.
          2. Detects Simplified Chinese (zh-Hans).
          3. Renders native TavernDB-ACU-* entries & binds AGY记忆-林晚晴.
          4. Stamps TavernDB_ACU_AgySync on floor 2 and passes verify-book.
        """
        chat_path = self._write_chat(
            "林晚晴",
            "林晚晴 - 2026-04-10@12h00m00s.jsonl",
            {"user_name": "玩家", "character_name": "unused", "chat_metadata": {}},
            [
                {
                    "name": "林晚晴",
                    "is_user": False,
                    "mes": "<think_nya>隐藏思考</think_nya>她站在旧图书馆门口，手里握着一把生锈的铜钥匙，低声说：“这是图书馆地下室唯一的线索，我们必须查清楚。”",
                },
                {
                    "name": "玩家",
                    "is_user": True,
                    "mes": "我接过那把铜钥匙，检查了上面的刻痕，确认它属于三年前关闭的档案室。我们今晚就过去看看。",
                },
                {
                    "name": "林晚晴",
                    "is_user": False,
                    "mes": "她点点头，收起笔记本，带我穿过无人的走廊，来到档案室铁门前，决定先观察周围动静再开门。",
                },
            ],
        )

        insp = run_cli("--st-root", str(self.tmp), "inspect-chat", "--chat", str(chat_path))
        self.assertEqual(insp.returncode, 0, insp.stderr)
        insp_data = json.loads(insp.stdout)
        self.assertEqual(insp_data["script"]["detected_script"], "zh-Hans")
        self.assertEqual(insp_data["shujuku_preset"]["template_source"], "obsidian_archive_builtin_default")
        sheet_names = [s["name"] for s in insp_data["shujuku_preset"]["sheets_schema"]]
        self.assertEqual(
            sheet_names,
            ["当前局势与核心设定", "人物档案", "关键物品与约定", "剧情编年史"],
        )
        self.assertNotIn("隐藏思考", insp_data["floors"][0]["text"])

        payload = {
            "covered_to_floor": 2,
            "sheets": {
                "当前局势与核心设定": {
                    "mode": "replace",
                    "rows": [
                        {
                            "当前时间": "当晚",
                            "当前地点": "旧图书馆地下档案室铁门前",
                            "核心目标与主线": "调查三年前关闭的地下档案室真相",
                            "场景氛围与关键约束": "夜间无人走廊，需谨慎观察动静",
                        }
                    ],
                },
                "人物档案": {
                    "mode": "replace",
                    "rows": [
                        {
                            "角色名": "林晚晴",
                            "身份与定位": "线索持有者、同行搭档",
                            "外貌与特征": "随身携带笔记本",
                            "性格与核心动机": "谨慎细致，执意追查旧档案室秘密",
                            "与主角关系及态度": "合作互信，主动交出铜钥匙并带路",
                            "当前状态与去向": "与主角停留在地下档案室铁门外观察动静",
                            "_aliases": ["晚晴"],
                        }
                    ],
                },
                "关键物品与约定": {
                    "mode": "replace",
                    "rows": [
                        {
                            "名称": "生锈的铜钥匙",
                            "类型": "关键道具",
                            "归属或涉及方": "林晚晴转交予主角",
                            "核心作用或约定内容": "开启旧图书馆地下档案室的唯一已知钥匙",
                            "当前状态": "主角持有",
                        }
                    ],
                },
                "剧情编年史": {
                    "mode": "append",
                    "rows": [
                        {
                            "事件编号": "E001",
                            "时间点": "当晚",
                            "地点": "旧图书馆至地下档案室门前",
                            "涉及人物": "林晚晴、主角",
                            "事件经过与结果": "林晚晴交出带有刻痕的生锈铜钥匙，两人确认其对应三年前封闭的档案室，随后潜行至铁门前观察动静。",
                            "伏笔与后续影响": "档案室三年前封闭的原因尚未揭晓。",
                        }
                    ],
                },
            },
        }
        payload_path = self.tmp / "payload_standalone.json"
        payload_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        app = run_cli("--st-root", str(self.tmp), "apply-summary", "--chat", str(chat_path), "--payload", str(payload_path))
        self.assertEqual(app.returncode, 0, app.stderr)
        app_data = json.loads(app.stdout)
        self.assertEqual(app_data["book_name"], "AGY记忆-林晚晴")
        self.assertEqual(app_data["binding_and_boundary"]["mode"], "chat_bound")
        self.assertEqual(app_data["covered_to_floor"], 2)

        book_path = self.user_root / "worlds" / "AGY记忆-林晚晴.json"
        book_data = json.loads(book_path.read_text(encoding="utf-8"))
        by_comment = {e["comment"]: e for e in book_data["entries"].values()}
        self.assertIn("TavernDB-ACU-WrapperStart", by_comment)
        self.assertIn("TavernDB-ACU-ReadableDataTable", by_comment)
        self.assertIn("TavernDB-ACU-WrapperEnd", by_comment)
        self.assertIn("TavernDB-ACU-CustomExport-人物档案-1", by_comment)
        self.assertIn("TavernDB-ACU-CustomExport-人物档案-索引", by_comment)
        self.assertIn("TavernDB-ACU-CustomExport-剧情编年史-1", by_comment)
        self.assertEqual(by_comment["TavernDB-ACU-CustomExport-人物档案-1"]["key"], ["林晚晴", "晚晴"])
        self.assertTrue(by_comment["TavernDB-ACU-AgyMeta"]["disable"])

        ver = run_cli("--st-root", str(self.tmp), "verify-book", "--chat", str(chat_path))
        self.assertEqual(ver.returncode, 0, ver.stderr)
        ver_data = json.loads(ver.stdout)
        self.assertTrue(ver_data["valid"])
        self.assertEqual(ver_data["ruby_boundary_floor"], 2)

    def test_custom_preset_file_and_ruby_non_destructive_merge(self) -> None:
        """Verify --preset loading and non-destructive merge into an existing RUBY chat worldbook."""
        ruby_book_name = "ruby-林晚晴·剧情分析·2026"
        ruby_book_path = self.user_root / "worlds" / f"{ruby_book_name}.json"
        ruby_book_path.write_text(
            json.dumps(
                {
                    "entries": {
                        "0": {
                            "uid": 0,
                            "key": ["剧情"],
                            "comment": "RUBY-剧情分析-01",
                            "content": "这是 RUBY 既有分析条目，绝对不能被覆盖或删除。",
                            "constant": True,
                            "disable": False,
                        }
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        preset_path = self.tmp / "custom_preset.json"
        preset_path.write_text(
            json.dumps(
                {
                    "mate": {"type": "custom_test", "version": 1},
                    "sheet_custom": {
                        "uid": "sheet_custom",
                        "name": "自定义速记表",
                        "orderNo": 0,
                        "content": [["row_id", "摘要"]],
                        "exportConfig": {"enabled": False, "injectIntoWorldbook": True},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        chat_path = self._write_chat(
            "林晚晴",
            "林晚晴 - 2026-04-11@10h00m00s.jsonl",
            {"user_name": "玩家", "character_name": "unused", "chat_metadata": {"world_info": ruby_book_name}},
            [
                {"name": "林晚晴", "is_user": False, "mes": "我们在咖啡馆门口见面，今天天气很好，一切都很顺利。"},
                {"name": "玩家", "is_user": True, "mes": "我们点完咖啡后聊了很久，约定明天一起去书店。"},
            ],
        )

        payload_path = self.tmp / "payload_custom.json"
        payload_path.write_text(
            json.dumps(
                {
                    "covered_to_floor": 1,
                    "sheets": {
                        "自定义速记表": {
                            "mode": "replace",
                            "rows": [{"摘要": "两人于咖啡馆会面并约定次日去书店。"}],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        app = run_cli(
            "--st-root",
            str(self.tmp),
            "apply-summary",
            "--chat",
            str(chat_path),
            "--preset",
            str(preset_path),
            "--payload",
            str(payload_path),
        )
        self.assertEqual(app.returncode, 0, app.stderr)
        app_data = json.loads(app.stdout)
        self.assertEqual(app_data["book_name"], ruby_book_name)
        self.assertEqual(app_data["binding_and_boundary"]["mode"], "existing_chat_book")

        merged = json.loads(ruby_book_path.read_text(encoding="utf-8"))
        comments = [e["comment"] for e in merged["entries"].values()]
        self.assertIn("RUBY-剧情分析-01", comments)
        self.assertIn("TavernDB-ACU-ReadableDataTable", comments)
        wrapper = next(e for e in merged["entries"].values() if e["comment"] == "TavernDB-ACU-WrapperStart")
        self.assertIn("<剧情档案快照>", wrapper["content"])
        self.assertNotIn("你在进行剧情分析时必须以此最新的数据为准", wrapper["content"])

    def test_next_chronicle_code_for_default_and_shujuku_schemas(self) -> None:
        import st_memory_tool as smt

        default_preset = {"sheets_schema": [{"name": "剧情编年史"}]}
        self.assertEqual(smt.next_chronicle_code({}, preset=default_preset), "E001")
        self.assertEqual(
            smt.next_chronicle_code({"剧情编年史": [{"事件编号": "E001"}, {"事件编号": "E004"}]}, preset=default_preset),
            "E005",
        )
        shujuku_preset = {"sheets_schema": [{"name": "纪要表"}]}
        self.assertEqual(smt.next_chronicle_code({}, preset=shujuku_preset), "AM0001")
        self.assertEqual(
            smt.next_chronicle_code({"纪要表": [{"编码索引": "AM0002"}]}, preset=shujuku_preset),
            "AM0003",
        )

    def test_script_compliance_rejects_traditional_in_simplified_chat(self) -> None:
        """Simplified Chinese chat MUST reject Traditional Chinese characters in payload."""
        chat_path = self._write_chat(
            "林晚晴",
            "林晚晴 - 2026-04-12@10h00m00s.jsonl",
            {"user_name": "玩家", "character_name": "unused", "chat_metadata": {}},
            [
                {"name": "林晚晴", "is_user": False, "mes": "我们今天在图书馆讨论了很多关于剧情总结和历史档案的事情，大家都觉得这个方案非常清晰。"},
                {"name": "玩家", "is_user": True, "mes": "对，这样不仅稳定，而且不会触发接口限流，可以一直顺畅地继续对话。"},
            ],
        )
        bad_payload = self.tmp / "bad_payload.json"
        bad_payload.write_text(
            json.dumps(
                {
                    "covered_to_floor": 1,
                    "sheets": {
                        "当前局势与核心设定": {
                            "mode": "replace",
                            "rows": [
                                {
                                    "当前时间": "今天",
                                    "当前地点": "圖書館討論劇情總結與歷史檔案",
                                    "核心目标与主线": "測試繁體字攔截",
                                    "场景氛围与关键约束": "穩定",
                                }
                            ],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        app = run_cli("--st-root", str(self.tmp), "apply-summary", "--chat", str(chat_path), "--payload", str(bad_payload))
        self.assertNotEqual(app.returncode, 0)
        self.assertIn("Script mismatch", app.stderr)


if __name__ == "__main__":
    unittest.main()
