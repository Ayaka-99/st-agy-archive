#!/usr/bin/env python3
"""
Obsidian Archive — Zero-token local SillyTavern chat watcher & dashboard publisher.
License: MIT (see LICENSE in repository root).

Capabilities:
  - Polls <ST_ROOT>/data/<user_dir>/chats/*/*.jsonl purely in Python (0 LLM tokens).
  - Supports live control from SillyTavern's Obsidian Archive UI via
    settings.json -> extension_settings.agy_memory_sync:
      * config: { paused, every, keepTail, updatedAt }
      * command: { id, action: "summarize_now", chatStem, keepTail }
  - Publishes two local JSON files for the agy-memory-sync frontend:
      * sync-state.json      (cache busting, RUBY boundary sync, live toastr job transitions)
      * dashboard-state.json (watcher config/status, all chats progress, per-chat sheet snapshots, run history)
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import st_memory_tool as smt  # noqa: E402

def resolve_default_agy_bin() -> Path:
    env_val = os.environ.get("AGY_BIN")
    if env_val:
        return Path(env_val).expanduser()
    found = shutil.which("agy")
    if found:
        return Path(found)
    return Path.home() / ".local" / "bin" / "agy"


DEFAULT_AGY_BIN = resolve_default_agy_bin()
DEFAULT_STATE_FILE = SCRIPTS_DIR.parent / "watcher-state.json"
MAX_HISTORY_ENTRIES = 25
MAX_CHRONICLE_ROWS_SNAPSHOT = 30
MAX_CHAR_ROWS_SNAPSHOT = 40

STOP_REQUESTED = False


def _handle_signal(signum: int, _frame: Any) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True
    logging.info("Received signal %s; shutting down gracefully...", signum)


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def get_dashboard_state_path(paths: dict[str, Path]) -> Path:
    return paths["sync_state_file"].parent / "dashboard-state.json"


def load_watcher_state(state_path: Path) -> dict[str, Any]:
    if not state_path.is_file():
        return {"version": 2, "chats": {}, "history": [], "last_command_id": 0}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("chats"), dict):
            data.setdefault("history", [])
            data.setdefault("last_command_id", 0)
            return data
    except Exception as exc:
        logging.warning("Failed to read state file %s (%s); starting fresh.", state_path, exc)
    return {"version": 2, "chats": {}, "history": [], "last_command_id": 0}


def save_watcher_state(state_path: Path, state: dict[str, Any]) -> None:
    state["version"] = 2
    state["updatedAt"] = utc_now_iso()
    smt.atomic_write_json(state_path, state, indent=2)


def read_ui_control_from_settings(settings_path: Path) -> dict[str, Any]:
    """Read optional extension_settings.agy_memory_sync written by SillyTavern's UI."""
    if not settings_path.is_file():
        return {}
    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
        ext = data.get("extension_settings", {}).get("agy_memory_sync", {})
        return ext if isinstance(ext, dict) else {}
    except Exception:
        return {}


def resolve_effective_config(
    *,
    cli_every: int,
    cli_keep_tail: int,
    ui_control: dict[str, Any],
) -> dict[str, Any]:
    cfg = ui_control.get("config") if isinstance(ui_control.get("config"), dict) else {}
    paused = bool(cfg.get("paused", False))
    every = cfg.get("every")
    keep_tail = cfg.get("keepTail")
    effective_every = int(every) if isinstance(every, int) and not isinstance(every, bool) and 1 <= every <= 50 else cli_every
    effective_keep_tail = int(keep_tail) if isinstance(keep_tail, int) and not isinstance(keep_tail, bool) and 0 <= keep_tail <= 20 else cli_keep_tail
    return {
        "paused": paused,
        "every": effective_every,
        "keep_tail": effective_keep_tail,
    }


def publish_job_status(
    *,
    sync_state_path: Path,
    chat_stem: str,
    char_folder: str,
    target_book: str,
    job_id: int,
    status: str,
    to_floor: int,
    covered_to_floor: int | None = None,
    error: str | None = None,
) -> None:
    """Publish live watcher job status into agy-memory-sync/sync-state.json for ST toastr UI."""
    if sync_state_path.is_file():
        try:
            state = json.loads(sync_state_path.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                state = {"version": 2, "books": {}, "jobs": {}}
        except Exception:
            state = {"version": 2, "books": {}, "jobs": {}}
    else:
        state = {"version": 2, "books": {}, "jobs": {}}

    jobs = state.setdefault("jobs", {})
    now_iso = utc_now_iso()
    entry = dict(jobs.get(chat_stem) or {})
    entry.update(
        {
            "jobId": job_id,
            "status": status,
            "charFolder": char_folder,
            "chatStem": chat_stem,
            "targetBook": target_book,
            "toFloor": to_floor,
            "updatedAt": now_iso,
        }
    )
    if status == "running":
        entry["startedAt"] = now_iso
        entry.pop("error", None)
    elif status == "ok":
        entry["finishedAt"] = now_iso
        entry["coveredToFloor"] = covered_to_floor if covered_to_floor is not None else to_floor
        entry.pop("error", None)
    elif status == "error":
        entry["finishedAt"] = now_iso
        entry["error"] = (error or "unknown error")[:240]

    jobs[chat_stem] = entry
    state["version"] = 2
    state["updatedAt"] = smt.utc_now_ms()
    smt.atomic_write_json(sync_state_path, state, indent=2)


def get_chat_coverage_status(paths: dict[str, Path], chat_path: Path) -> dict[str, Any]:
    header, messages = smt.load_chat_jsonl(chat_path)
    char_folder = chat_path.parent.name
    chat_stem = chat_path.stem
    target_info = smt.resolve_target_worldbook(
        worlds_dir=paths["worlds_dir"],
        header=header,
        char_folder=char_folder,
        chat_stem=chat_stem,
    )
    target_book = target_info["target_book"]
    book_data = smt.read_worldbook(paths["worlds_dir"] / f"{target_book}.json")
    agy_meta = smt.extract_agy_meta_from_book(book_data)
    shujuku_boundary = smt.get_shujuku_boundary_from_messages(messages)
    if agy_meta and isinstance(agy_meta.get("covered_to_floor"), int):
        covered_to = max(agy_meta["covered_to_floor"], shujuku_boundary)
    else:
        covered_to = shujuku_boundary

    return {
        "chat_path": str(chat_path),
        "char_folder": char_folder,
        "chat_stem": chat_stem,
        "total_floors": len(messages),
        "covered_to_floor": covered_to,
        "target_book": target_book,
        "bind_mode": target_info["bind_mode"],
        "has_acu_entries": smt.book_has_acu_entries(book_data),
        "mtime": chat_path.stat().st_mtime,
    }


def _extract_compact_summary_snapshot(paths: dict[str, Path], chat_path: Path, status: dict[str, Any]) -> dict[str, Any] | None:
    book_path = paths["worlds_dir"] / f"{status['target_book']}.json"
    book_data = smt.read_worldbook(book_path)
    if not book_data or not smt.book_has_acu_entries(book_data):
        return None

    agy_meta = smt.extract_agy_meta_from_book(book_data)
    sheets: dict[str, list[dict[str, Any]]] = {}
    if agy_meta and isinstance(agy_meta.get("sheets"), dict):
        sheets = {str(k): list(v) for k, v in agy_meta["sheets"].items() if isinstance(v, list)}
    else:
        try:
            _, messages = smt.load_chat_jsonl(chat_path)
            preset = smt.load_shujuku_preset(paths=paths, messages=messages)
            sheets = smt.parse_existing_sheets_from_book(book_data, preset)
        except Exception:
            return None

    if not sheets:
        return None

    compact_sheets: dict[str, Any] = {}
    for name, rows in sheets.items():
        if not isinstance(rows, list):
            continue
        if name in ("剧情编年史", "纪要表", "纪要"):
            compact_sheets[name] = rows[-MAX_CHRONICLE_ROWS_SNAPSHOT:]
        elif name in ("人物档案", "重要角色表"):
            compact_sheets[name] = rows[:MAX_CHAR_ROWS_SNAPSHOT]
        else:
            compact_sheets[name] = rows[:20]

    return {
        "targetBook": status["target_book"],
        "coveredToFloor": status["covered_to_floor"],
        "detectedScript": agy_meta.get("detected_script") if agy_meta else None,
        "templateSource": agy_meta.get("template_source") if agy_meta else "native_shujuku",
        "updatedAt": agy_meta.get("updated_at") if agy_meta else None,
        "sheets": compact_sheets,
    }


def publish_dashboard_state(
    *,
    paths: dict[str, Path],
    state: dict[str, Any],
    effective_cfg: dict[str, Any],
    model: str | None,
    poll_seconds: float,
    settle_seconds: float,
    active_job: dict[str, Any] | None = None,
    include_summaries: bool = True,
) -> dict[str, Any]:
    """Build and atomically write dashboard-state.json for the Obsidian Archive UI."""
    chats_dir = paths["chats_dir"]
    records = state.get("chats", {})
    chats_out: list[dict[str, Any]] = []
    summaries_out: dict[str, Any] = {}

    if chats_dir.is_dir():
        all_chats = sorted(chats_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        for chat_path in all_chats[:40]:
            try:
                status = get_chat_coverage_status(paths, chat_path)
            except Exception:
                continue
            rec = records.get(str(chat_path)) or {}
            total = status["total_floors"]
            covered = status["covered_to_floor"]
            unsummarized = max(0, total - (covered + 1)) if covered >= 0 else total
            eligible_to = total - 1 - effective_cfg["keep_tail"]
            eligible_new = max(0, eligible_to - covered) if total > effective_cfg["keep_tail"] else 0

            chats_out.append(
                {
                    "charFolder": status["char_folder"],
                    "chatStem": status["chat_stem"],
                    "totalFloors": total,
                    "coveredToFloor": covered,
                    "unsummarizedFloors": unsummarized,
                    "eligibleNewFloors": eligible_new,
                    "targetBook": status["target_book"],
                    "bindMode": status["bind_mode"],
                    "hasAcuEntries": status["has_acu_entries"],
                    "activated": bool(rec.get("activated", False)),
                    "mtime": datetime.datetime.fromtimestamp(status["mtime"], datetime.timezone.utc).replace(microsecond=0).isoformat(),
                    "lastResult": rec.get("last_result"),
                    "lastResultAt": rec.get("last_result_at"),
                }
            )
            if include_summaries:
                snap = _extract_compact_summary_snapshot(paths, chat_path, status)
                if snap is not None:
                    summaries_out[status["chat_stem"]] = snap

    payload = {
        "version": 2,
        "updatedAt": utc_now_iso(),
        "updatedAtMs": smt.utc_now_ms(),
        "watcher": {
            "online": True,
            "paused": effective_cfg["paused"],
            "every": effective_cfg["every"],
            "keepTail": effective_cfg["keep_tail"],
            "model": model or "<default>",
            "pollSeconds": poll_seconds,
            "settleSeconds": settle_seconds,
            "summariesRedacted": not include_summaries,
            "activeJob": active_job,
        },
        "chats": chats_out,
        "summaries": summaries_out,
        "history": list(state.get("history", []))[-MAX_HISTORY_ENTRIES:][::-1],
    }
    smt.atomic_write_json(get_dashboard_state_path(paths), payload, indent=2)
    return payload


def evaluate_chat_trigger(
    *,
    status: dict[str, Any],
    prev_record: dict[str, Any] | None,
    every: int,
    keep_tail: int,
    settle_seconds: float,
    now_ts: float,
    include_existing: bool = False,
) -> dict[str, Any]:
    """Pure decision function for auto-trigger evaluation."""
    total = int(status["total_floors"])
    covered = int(status["covered_to_floor"])
    mtime = float(status["mtime"])

    eligible_to_floor = total - 1 - keep_tail
    eligible_new_floors = eligible_to_floor - covered

    if total <= keep_tail:
        return {
            "should_trigger": False,
            "reason": "below_keep_tail",
            "eligible_to_floor": eligible_to_floor,
            "eligible_new_floors": eligible_new_floors,
        }

    if prev_record is None and not include_existing:
        return {
            "should_trigger": False,
            "reason": "baseline_registered",
            "eligible_to_floor": eligible_to_floor,
            "eligible_new_floors": eligible_new_floors,
        }

    if prev_record is not None and not include_existing:
        baseline_floors = int(prev_record.get("baseline_floors", 0))
        if not prev_record.get("activated", False) and total <= baseline_floors:
            return {
                "should_trigger": False,
                "reason": "dormant_unchanged",
                "eligible_to_floor": eligible_to_floor,
                "eligible_new_floors": eligible_new_floors,
            }

    if eligible_new_floors < every:
        return {
            "should_trigger": False,
            "reason": f"need_more_floors ({eligible_new_floors}/{every})",
            "eligible_to_floor": eligible_to_floor,
            "eligible_new_floors": eligible_new_floors,
        }

    if prev_record is not None:
        last_attempt_floor = prev_record.get("last_attempt_to_floor")
        last_attempt_ts = float(prev_record.get("last_attempt_ts", 0))
        if last_attempt_floor == eligible_to_floor and (now_ts - last_attempt_ts) < 600:
            return {
                "should_trigger": False,
                "reason": "cooldown_same_floor",
                "eligible_to_floor": eligible_to_floor,
                "eligible_new_floors": eligible_new_floors,
            }

    age_sec = now_ts - mtime
    if age_sec < settle_seconds:
        return {
            "should_trigger": False,
            "reason": f"settling ({age_sec:.1f}s/{settle_seconds}s)",
            "eligible_to_floor": eligible_to_floor,
            "eligible_new_floors": eligible_new_floors,
        }

    return {
        "should_trigger": True,
        "reason": f"ready ({eligible_new_floors} new floors -> up to floor {eligible_to_floor})",
        "eligible_to_floor": eligible_to_floor,
        "eligible_new_floors": eligible_new_floors,
    }


def build_headless_prompt(
    chat_path: str,
    to_floor: int,
    st_root: Path,
    user_dir: str = smt.DEFAULT_USER_DIR,
) -> str:
    tool = SCRIPTS_DIR / "st_memory_tool.py"
    user_flag = f"--user-dir {json.dumps(user_dir, ensure_ascii=False)}"
    return (
        f"You are an automated background SillyTavern plot memory summarizer worker. "
        f"Execute the summarization directly (do NOT spawn a nested subagent) for chat:\n"
        f"  chat_path: {chat_path}\n"
        f"  target end floor (inclusive, 0-based): {to_floor}\n\n"
        f"Steps:\n"
        f"1. Run: python3 {tool} --st-root {st_root} {user_flag} inspect-chat --chat {json.dumps(chat_path, ensure_ascii=False)} --to-floor {to_floor} --max-chars 85000\n"
        f"2. If returned_range is null, stop immediately and reply UP_TO_DATE.\n"
        f"3. Follow shujuku_preset.char_card_rules, shujuku_preset.sheets_schema (exact sheet & column names), and script.output_language_instruction "
        f"(if zh-Hans, write 100% pure Simplified Chinese with ZERO Traditional Chinese characters).\n"
        f"4. Record ONLY facts actually present in the inspected floors. Continue sequential episode codes from next_episode_code (e.g., E001 or your preset's existing prefix).\n"
        f"5. Write the JSON payload (with covered_to_floor = {to_floor}) to /tmp/st_auto_payload_{os.getpid()}.json.\n"
        f"6. Run: python3 {tool} --st-root {st_root} {user_flag} apply-summary --chat {json.dumps(chat_path, ensure_ascii=False)} --payload /tmp/st_auto_payload_{os.getpid()}.json\n"
        f"7. Run: python3 {tool} --st-root {st_root} {user_flag} verify-book --chat {json.dumps(chat_path, ensure_ascii=False)}\n"
        f"8. Delete /tmp/st_auto_payload_{os.getpid()}.json and return a 3-line summary."
    )


def _is_dead_loopback_proxy(raw_url: str) -> bool:
    """Return True if raw_url points to a localhost/127.0.0.1 TCP port that is not listening."""
    try:
        u = raw_url.strip()
        if not u:
            return False
        if "://" not in u:
            u = f"http://{u}"
        parsed = urllib.parse.urlparse(u)
        host = (parsed.hostname or "").lower()
        port = parsed.port
        if host not in ("127.0.0.1", "localhost", "::1") or not port:
            return False
        with socket.create_connection((host, port), timeout=0.25):
            return False
    except OSError:
        return True
    except Exception:
        return False


def build_clean_agy_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """
    Build a sanitized child env for headless `agy -p`.
    Strips ephemeral ANTIGRAVITY_* / RPC_PROXY_* / SERVER_AUTHORIZATION_* vars and
    dead loopback proxy URLs (commonly inherited when pm2/watcher was started from
    inside an agent tool shell), while preserving live local proxies (e.g. Clash).
    """
    src = dict(os.environ if base_env is None else base_env)
    out: dict[str, str] = {}
    proxy_keys = {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "CLOUD_CODE_URL",
        "BILLION_CONTEXT_PROXY",
    }
    strip_prefixes = ("ANTIGRAVITY_", "RPC_PROXY_", "SERVER_AUTHORIZATION_")

    for k, v in src.items():
        if k.startswith(strip_prefixes):
            continue
        if k in proxy_keys and _is_dead_loopback_proxy(v):
            continue
        out[k] = v

    if hasattr(os, "getuid"):
        uid = os.getuid()
        runtime_dir = f"/run/user/{uid}"
        if "XDG_RUNTIME_DIR" not in out and os.path.isdir(runtime_dir):
            out["XDG_RUNTIME_DIR"] = runtime_dir
        bus_sock = f"{runtime_dir}/bus"
        if "DBUS_SESSION_BUS_ADDRESS" not in out and os.path.exists(bus_sock):
            out["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_sock}"
    return out


def trigger_agy_summary(
    *,
    agy_bin: Path,
    st_root: Path,
    user_dir: str = smt.DEFAULT_USER_DIR,
    chat_path: str,
    to_floor: int,
    model: str | None,
    timeout_sec: int,
) -> tuple[bool, str]:
    prompt = build_headless_prompt(chat_path, to_floor, st_root, user_dir=user_dir)
    cmd = [
        str(agy_bin),
        "-p",
        prompt,
        "--mode",
        "auto",
        "--dangerously-skip-permissions",
        "--print-timeout",
        f"{timeout_sec}s",
        "--output-format",
        "text",
    ]
    if model:
        cmd.extend(["--model", model])

    logging.info("Triggering headless agy summarization: chat=%s to_floor=%d", chat_path, to_floor)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(st_root),
            env=build_clean_agy_env(),
            capture_output=True,
            text=True,
            timeout=timeout_sec + 30,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, f"agy timed out after {timeout_sec}s"
    except Exception as exc:
        return False, f"Failed to launch agy: {exc}"

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[-800:]
        return False, f"agy exited {proc.returncode}: {err}"

    out = (proc.stdout or "").strip()[-400:]
    return True, out


def _execute_summary_job(
    *,
    paths: dict[str, Path],
    state: dict[str, Any],
    effective_cfg: dict[str, Any],
    chat_path: Path,
    status: dict[str, Any],
    to_floor: int,
    trigger_source: str,
    agy_bin: Path,
    model: str | None,
    timeout_sec: int,
    poll_seconds: float,
    settle_seconds: float,
    user_dir: str = smt.DEFAULT_USER_DIR,
    include_summaries: bool = True,
) -> bool:
    records = state.setdefault("chats", {})
    key = str(chat_path)
    rec = records.setdefault(
        key,
        {
            "char_folder": status["char_folder"],
            "baseline_floors": status["total_floors"],
            "last_seen_mtime": status["mtime"],
            "activated": True,
        },
    )
    job_id = smt.utc_now_ms()
    started_ts = time.time()
    started_iso = utc_now_iso()
    from_floor = max(0, int(status["covered_to_floor"]) + 1)

    rec["last_attempt_to_floor"] = to_floor
    rec["last_attempt_ts"] = started_ts

    active_job = {
        "jobId": job_id,
        "charFolder": status["char_folder"],
        "chatStem": status["chat_stem"],
        "targetBook": status["target_book"],
        "trigger": trigger_source,
        "fromFloor": from_floor,
        "toFloor": to_floor,
        "startedAt": started_iso,
    }
    publish_job_status(
        sync_state_path=paths["sync_state_file"],
        chat_stem=status["chat_stem"],
        char_folder=status["char_folder"],
        target_book=status["target_book"],
        job_id=job_id,
        status="running",
        to_floor=to_floor,
    )
    publish_dashboard_state(
        paths=paths,
        state=state,
        effective_cfg=effective_cfg,
        model=model,
        poll_seconds=poll_seconds,
        settle_seconds=settle_seconds,
        active_job=active_job,
        include_summaries=include_summaries,
    )

    ok, detail = trigger_agy_summary(
        agy_bin=agy_bin,
        st_root=paths["st_root"],
        user_dir=user_dir,
        chat_path=key,
        to_floor=to_floor,
        model=model,
        timeout_sec=timeout_sec,
    )

    verified_covered = int(status["covered_to_floor"])
    if ok:
        try:
            post_status = get_chat_coverage_status(paths, chat_path)
            verified_covered = int(post_status["covered_to_floor"])
            if verified_covered < to_floor:
                ok = False
                detail = f"agy exited 0 but disk covered_to_floor ({verified_covered}) < target ({to_floor})"
        except Exception as exc:
            ok = False
            detail = f"Post-summary disk verification failed: {exc}"

    duration_sec = round(time.time() - started_ts, 1)
    finished_iso = utc_now_iso()
    rec["last_result"] = "ok" if ok else "error"
    rec["last_result_at"] = finished_iso

    history = state.setdefault("history", [])
    history.append(
        {
            "jobId": job_id,
            "charFolder": status["char_folder"],
            "chatStem": status["chat_stem"],
            "targetBook": status["target_book"],
            "trigger": trigger_source,
            "status": "ok" if ok else "error",
            "fromFloor": from_floor,
            "toFloor": verified_covered if ok else to_floor,
            "durationSec": duration_sec,
            "startedAt": started_iso,
            "finishedAt": finished_iso,
            "error": None if ok else detail[:240],
        }
    )
    if len(history) > MAX_HISTORY_ENTRIES:
        del history[:-MAX_HISTORY_ENTRIES]

    publish_job_status(
        sync_state_path=paths["sync_state_file"],
        chat_stem=status["chat_stem"],
        char_folder=status["char_folder"],
        target_book=status["target_book"],
        job_id=job_id,
        status="ok" if ok else "error",
        to_floor=to_floor,
        covered_to_floor=verified_covered if ok else None,
        error=None if ok else detail,
    )
    publish_dashboard_state(
        paths=paths,
        state=state,
        effective_cfg=effective_cfg,
        model=model,
        poll_seconds=poll_seconds,
        settle_seconds=settle_seconds,
        active_job=None,
        include_summaries=include_summaries,
    )
    if ok:
        logging.info("Summary [%s] succeeded for %s (up to floor %d in %.1fs)", trigger_source, status["char_folder"], verified_covered, duration_sec)
    else:
        logging.error("Summary [%s] failed for %s (up to floor %d in %.1fs): %s", trigger_source, status["char_folder"], to_floor, duration_sec, detail)
    return ok


def handle_ui_command(
    *,
    paths: dict[str, Path],
    state: dict[str, Any],
    ui_control: dict[str, Any],
    effective_cfg: dict[str, Any],
    agy_bin: Path,
    model: str | None,
    timeout_sec: int,
    poll_seconds: float,
    settle_seconds: float,
    dry_run: bool,
    user_dir: str = smt.DEFAULT_USER_DIR,
    include_summaries: bool = True,
) -> bool:
    cmd = ui_control.get("command")
    if not isinstance(cmd, dict):
        return False
    cmd_id = cmd.get("id")
    if not isinstance(cmd_id, (int, float)) or cmd_id <= float(state.get("last_command_id", 0)):
        return False

    state["last_command_id"] = cmd_id
    action = str(cmd.get("action") or "").strip()
    if action != "summarize_now":
        return False

    chat_stem = str(cmd.get("chatStem") or "").strip()
    if not chat_stem:
        logging.warning("Ignoring summarize_now command without chatStem")
        return False

    try:
        chat_path = smt.resolve_chat_path(paths["chats_dir"], chat_stem)
        status = get_chat_coverage_status(paths, chat_path)
    except Exception as exc:
        logging.error("Manual summarize_now failed to resolve chat '%s': %s", chat_stem, exc)
        publish_job_status(
            sync_state_path=paths["sync_state_file"],
            chat_stem=chat_stem,
            char_folder=chat_stem,
            target_book="",
            job_id=smt.utc_now_ms(),
            status="error",
            to_floor=0,
            error=f"找不到聊天檔案：{exc}",
        )
        return False

    keep_tail_cmd = cmd.get("keepTail")
    keep_tail = int(keep_tail_cmd) if isinstance(keep_tail_cmd, int) and keep_tail_cmd >= 0 else 0
    to_floor = status["total_floors"] - 1 - keep_tail
    if to_floor < 0 or to_floor <= status["covered_to_floor"]:
        logging.info("Manual summarize_now skipped for %s: already covered to floor %d (target %d)", status["char_folder"], status["covered_to_floor"], to_floor)
        publish_job_status(
            sync_state_path=paths["sync_state_file"],
            chat_stem=status["chat_stem"],
            char_folder=status["char_folder"],
            target_book=status["target_book"],
            job_id=smt.utc_now_ms(),
            status="ok",
            to_floor=max(0, status["covered_to_floor"]),
            covered_to_floor=max(0, status["covered_to_floor"]),
        )
        return True

    if dry_run:
        logging.info("[DRY-RUN] Would run manual summarize_now for %s up to floor %d", status["char_folder"], to_floor)
        return True

    _execute_summary_job(
        paths=paths,
        state=state,
        effective_cfg=effective_cfg,
        chat_path=chat_path,
        status=status,
        to_floor=to_floor,
        trigger_source="manual",
        agy_bin=agy_bin,
        model=model,
        timeout_sec=timeout_sec,
        poll_seconds=poll_seconds,
        settle_seconds=settle_seconds,
        user_dir=user_dir,
        include_summaries=include_summaries,
    )
    return True


def poll_once(
    *,
    paths: dict[str, Path],
    state: dict[str, Any],
    every: int,
    keep_tail: int,
    settle_seconds: float,
    agy_bin: Path,
    model: str | None,
    timeout_sec: int,
    include_existing: bool,
    dry_run: bool,
    only_chat: str | None = None,
    paused: bool = False,
    poll_seconds: float = 15.0,
    user_dir: str = smt.DEFAULT_USER_DIR,
    include_summaries: bool = True,
) -> list[dict[str, Any]]:
    chats_dir = paths["chats_dir"]
    if not chats_dir.is_dir():
        logging.warning("Chats dir not found: %s", chats_dir)
        return []

    now_ts = time.time()
    records = state.setdefault("chats", {})
    is_initial_boot = not bool(state.get("initialized", False))
    events: list[dict[str, Any]] = []
    effective_cfg = {"paused": paused, "every": every, "keep_tail": keep_tail}

    all_chats = sorted(chats_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    for chat_path in all_chats:
        if STOP_REQUESTED:
            break
        key = str(chat_path)
        if only_chat and only_chat.lower() not in chat_path.parent.name.lower() and only_chat.lower() not in chat_path.stem.lower():
            continue

        prev = records.get(key)
        mtime = chat_path.stat().st_mtime
        if prev is not None and not include_existing and not prev.get("activated", False) and prev.get("last_seen_mtime") == mtime:
            continue

        try:
            status = get_chat_coverage_status(paths, chat_path)
        except Exception as exc:
            logging.warning("Skipping unreadable chat %s: %s", chat_path, exc)
            continue

        if prev is None and not is_initial_boot:
            prev = {
                "char_folder": status["char_folder"],
                "baseline_floors": 0,
                "last_seen_mtime": mtime,
                "activated": True,
            }
            records[key] = prev

        decision = evaluate_chat_trigger(
            status=status,
            prev_record=prev,
            every=every,
            keep_tail=keep_tail,
            settle_seconds=settle_seconds,
            now_ts=now_ts,
            include_existing=include_existing,
        )

        if prev is None:
            records[key] = {
                "char_folder": status["char_folder"],
                "baseline_floors": status["total_floors"],
                "last_seen_mtime": mtime,
                "activated": bool(include_existing),
            }
            if not decision["should_trigger"]:
                continue
        else:
            prev["last_seen_mtime"] = mtime
            if status["total_floors"] > int(prev.get("baseline_floors", 0)):
                prev["activated"] = True

        if paused or not decision["should_trigger"]:
            continue

        to_floor = decision["eligible_to_floor"]
        events.append({"chat": key, "to_floor": to_floor, "decision": decision})
        if dry_run:
            logging.info("[DRY-RUN] Would summarize %s up to floor %d (%s)", status["char_folder"], to_floor, decision["reason"])
            continue

        _execute_summary_job(
            paths=paths,
            state=state,
            effective_cfg=effective_cfg,
            chat_path=chat_path,
            status=status,
            to_floor=to_floor,
            trigger_source="auto",
            agy_bin=agy_bin,
            model=model,
            timeout_sec=timeout_sec,
            poll_seconds=poll_seconds,
            settle_seconds=settle_seconds,
            user_dir=user_dir,
            include_summaries=include_summaries,
        )

    if is_initial_boot:
        state["initialized"] = True
    return events


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Zero-token local SillyTavern every-N-floors memory watcher")
    p.add_argument("--st-root", default=str(smt.DEFAULT_ST_ROOT))
    p.add_argument("--user-dir", default=smt.DEFAULT_USER_DIR)
    p.add_argument("--every", type=int, default=5, help="Trigger after this many new eligible floors (default: 5)")
    p.add_argument("--keep-tail", type=int, default=1, help="Keep last K floors unsummarized as reroll buffer (default: 1)")
    p.add_argument("--poll-seconds", type=float, default=15.0, help="Chat polling interval in seconds (default: 15)")
    p.add_argument("--settle-seconds", type=float, default=30.0, help="Wait this long after last chat write before triggering (default: 30)")
    p.add_argument("--agy-bin", default=str(DEFAULT_AGY_BIN))
    p.add_argument("--model", default=None, help="Optional model override for agy -p")
    p.add_argument("--timeout", type=int, default=300, help="Timeout per summarization run in seconds (default: 300)")
    p.add_argument("--state-file", default=str(DEFAULT_STATE_FILE))
    p.add_argument("--chat", default=None, help="Optional filter to watch only matching character/chat")
    p.add_argument("--include-existing", action="store_true", help="Also trigger on existing chats without waiting for new messages")
    p.add_argument(
        "--no-dashboard-summaries",
        action="store_true",
        help="Privacy mode for public-facing VPS: omit plot summary text from static dashboard-state.json (keep floor progress only)",
    )
    p.add_argument("--once", action="store_true", help="Run a single poll cycle and exit")
    p.add_argument("--dry-run", action="store_true", help="Log triggers without invoking agy")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    if args.every < 1:
        logging.error("--every must be >= 1")
        return 1
    if args.keep_tail < 0:
        logging.error("--keep-tail must be >= 0")
        return 1

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    paths = smt.get_paths(Path(args.st_root), args.user_dir)
    if not paths["chats_dir"].is_dir():
        logging.error(
            "Chats directory not found: %s (check --st-root and --user-dir; multi-user ST uses data/<handle>/)",
            paths["chats_dir"],
        )
        return 1

    state_path = Path(args.state_file)
    state = load_watcher_state(state_path)
    agy_bin = Path(args.agy_bin)
    if not args.dry_run and not agy_bin.is_file():
        logging.error(
            "Antigravity CLI binary not found at: %s (install agy or pass --agy-bin /path/to/agy)",
            agy_bin,
        )
        return 1

    include_summaries = not args.no_dashboard_summaries
    ui_control = read_ui_control_from_settings(paths["settings_file"])
    effective_cfg = resolve_effective_config(cli_every=args.every, cli_keep_tail=args.keep_tail, ui_control=ui_control)

    logging.info(
        "st-memory-watcher started: user=%s every=%d keep_tail=%d paused=%s poll=%.1fs settle=%.1fs model=%s summaries=%s st_root=%s",
        args.user_dir,
        effective_cfg["every"],
        effective_cfg["keep_tail"],
        effective_cfg["paused"],
        args.poll_seconds,
        args.settle_seconds,
        args.model or "<default>",
        "visible" if include_summaries else "redacted",
        args.st_root,
    )

    last_settings_mtime = 0.0
    last_chat_poll_ts = 0.0

    while not STOP_REQUESTED:
        now_ts = time.time()
        settings_changed = False
        if paths["settings_file"].is_file():
            sm = paths["settings_file"].stat().st_mtime
            if sm != last_settings_mtime:
                last_settings_mtime = sm
                settings_changed = True
                ui_control = read_ui_control_from_settings(paths["settings_file"])
                new_cfg = resolve_effective_config(cli_every=args.every, cli_keep_tail=args.keep_tail, ui_control=ui_control)
                if new_cfg != effective_cfg:
                    logging.info("Applied live UI config: %s", new_cfg)
                    effective_cfg = new_cfg

        cmd_ran = False
        if settings_changed or last_chat_poll_ts == 0.0:
            cmd_ran = handle_ui_command(
                paths=paths,
                state=state,
                ui_control=ui_control,
                effective_cfg=effective_cfg,
                agy_bin=agy_bin,
                model=args.model,
                timeout_sec=args.timeout,
                poll_seconds=args.poll_seconds,
                settle_seconds=args.settle_seconds,
                dry_run=args.dry_run,
                user_dir=args.user_dir,
                include_summaries=include_summaries,
            )

        need_chat_poll = (now_ts - last_chat_poll_ts) >= args.poll_seconds or last_chat_poll_ts == 0.0
        if need_chat_poll:
            last_chat_poll_ts = now_ts
            poll_once(
                paths=paths,
                state=state,
                every=effective_cfg["every"],
                keep_tail=effective_cfg["keep_tail"],
                settle_seconds=args.settle_seconds,
                agy_bin=agy_bin,
                model=args.model,
                timeout_sec=args.timeout,
                include_existing=args.include_existing,
                dry_run=args.dry_run,
                only_chat=args.chat,
                paused=effective_cfg["paused"],
                poll_seconds=args.poll_seconds,
                user_dir=args.user_dir,
                include_summaries=include_summaries,
            )

        if need_chat_poll or settings_changed or cmd_ran:
            publish_dashboard_state(
                paths=paths,
                state=state,
                effective_cfg=effective_cfg,
                model=args.model,
                poll_seconds=args.poll_seconds,
                settle_seconds=args.settle_seconds,
                active_job=None,
                include_summaries=include_summaries,
            )
            save_watcher_state(state_path, state)

        if args.once:
            break

        # Wake up every 3s to check settings.json for instant UI button response (0 CPU)
        sleep_until = time.time() + 3.0
        while not STOP_REQUESTED and time.time() < sleep_until:
            time.sleep(0.5)

    logging.info("st-memory-watcher stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
