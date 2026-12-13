---
name: st-memory-summarizer
description: Dispatch an isolated Antigravity subagent to incrementally summarize local SillyTavern chat logs into TavernDB-ACU-* World Info entries with zero SillyTavern API/RPM usage, RUBY shujuku-provider compatibility, automatic Simplified/Traditional Chinese matching, atomic backups, and live frontend cache sync.
---

# SillyTavern Plot Memory Summarizer (Obsidian Archive)

License: MIT

Use this skill whenever the user asks to summarize a local SillyTavern RP chat into World Info without spending SillyTavern API requests or hitting RPM limits.

## Core Design Principles

1. **Always delegate summarization to an isolated subagent (`self`)**:
   - Keeps raw RP chat logs out of the main conversation context.
2. **Zero SillyTavern API / RPM calls**:
   - Reads local JSONL logs and writes local World Info JSON directly via `scripts/st_memory_tool.py`.
3. **Standalone + Interoperable World Info format**:
   - Works standalone using the built-in MIT 4-sheet Obsidian Archive template (`当前局势与核心设定`, `人物档案`, `关键物品与约定`, `剧情编年史`).
   - If the user has their own `--preset` JSON, floor-0 `TavernDB_ACU_InternalSheetGuide`, or saved profile template in SillyTavern `settings.json`, automatically loads and follows it.
   - Outputs `TavernDB-ACU-*` entries and stamps `TavernDB_ACU_AgySync` on `messages[covered_to_floor]` so RUBY Analyzer's `shujuku` provider reads boundaries and summaries natively.
   - Preserves all non-ACU worldbook entries untouched.
4. **Strict Script Matching**:
   - `inspect-chat` detects whether chat prose is `zh-Hans`, `zh-Hant`, or `en`.
   - `apply-summary` rejects cross-script leakage (e.g. Traditional characters inside a Simplified Chinese chat).

## Environment Configuration

Set `ST_ROOT` if SillyTavern is not installed at `~/SillyTavern`:

```bash
export ST_ROOT="/path/to/SillyTavern"
```

## Subagent Workflow

Invoke a dedicated `self` subagent (`Role: "ST Plot Summarizer"`) and instruct it to run:

1. `python3 <skill_dir>/scripts/st_memory_tool.py list-chats --limit 10` (if the chat was not specified)
2. `python3 <skill_dir>/scripts/st_memory_tool.py inspect-chat --chat "<chat_path>" --max-chars 85000`
3. Summarize ONLY facts actually present in `messages`, strictly matching `shujuku_preset.sheets_schema` and `script.output_language_instruction`.
4. Write the JSON payload to a temporary file and run:
   `python3 <skill_dir>/scripts/st_memory_tool.py apply-summary --chat "<chat_path>" --payload <tmp.json>`
5. Verify integrity:
   `python3 <skill_dir>/scripts/st_memory_tool.py verify-book --chat "<chat_path>"`
6. Remove the temporary payload file and return a concise summary (target book, covered floor range, entry count, verification result).
