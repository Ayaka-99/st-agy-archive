#!/usr/bin/env bash
# Obsidian Archive — One-click installer for SillyTavern + Antigravity CLI
# License: MIT
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ST_ROOT="${ST_ROOT:-$HOME/SillyTavern}"
SKILL_DIR="${AGY_SKILL_DIR:-$HOME/.gemini/config/skills/st-memory-summarizer}"
EXT_DEST="$ST_ROOT/public/scripts/extensions/third-party/agy-memory-sync"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --st-root)
      ST_ROOT="$2"
      EXT_DEST="$ST_ROOT/public/scripts/extensions/third-party/agy-memory-sync"
      shift 2
      ;;
    --skill-dir)
      SKILL_DIR="$2"
      shift 2
      ;;
    -h|--help)
      echo "Usage: ./install.sh [--st-root /path/to/SillyTavern] [--skill-dir /path/to/skill]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if [[ ! -d "$ST_ROOT/public/scripts/extensions" ]] || [[ ! -d "$ST_ROOT/data" ]]; then
  echo "Error: SillyTavern directory not found or incomplete at: $ST_ROOT" >&2
  echo "Pass --st-root /path/to/SillyTavern or export ST_ROOT=/path/to/SillyTavern" >&2
  exit 1
fi

echo "[1/2] Installing SillyTavern frontend extension -> $EXT_DEST"
mkdir -p "$EXT_DEST"
cp "$SCRIPT_DIR/extension/manifest.json" "$EXT_DEST/"
cp "$SCRIPT_DIR/extension/index.js" "$EXT_DEST/"
cp "$SCRIPT_DIR/extension/ui.js" "$EXT_DEST/"
cp "$SCRIPT_DIR/extension/style.css" "$EXT_DEST/"
if [[ ! -f "$EXT_DEST/sync-state.json" ]]; then
  cp "$SCRIPT_DIR/extension/sync-state.json" "$EXT_DEST/"
fi
if [[ ! -f "$EXT_DEST/dashboard-state.json" ]]; then
  cp "$SCRIPT_DIR/extension/dashboard-state.json" "$EXT_DEST/"
fi

echo "[2/2] Installing Antigravity skill & scripts -> $SKILL_DIR"
mkdir -p "$SKILL_DIR/scripts"
cp "$SCRIPT_DIR/skill/SKILL.md" "$SKILL_DIR/"
cp "$SCRIPT_DIR/skill/scripts/st_memory_tool.py" "$SKILL_DIR/scripts/"
cp "$SCRIPT_DIR/skill/scripts/st_memory_watcher.py" "$SKILL_DIR/scripts/"
cp "$SCRIPT_DIR/skill/scripts/test_st_memory_tool.py" "$SKILL_DIR/scripts/"
cp "$SCRIPT_DIR/skill/scripts/test_st_memory_watcher.py" "$SKILL_DIR/scripts/"
chmod +x "$SKILL_DIR/scripts/st_memory_tool.py" "$SKILL_DIR/scripts/st_memory_watcher.py"

echo ""
echo "Installation complete!"
echo "Next steps:"
echo "  1. Refresh SillyTavern and confirm 'AGY 记忆世界书同步（黑曜石档案馆）' is enabled."
echo "  2. Start the 0-token background watcher (example with pm2 or direct python3):"
echo "     python3 \"$SKILL_DIR/scripts/st_memory_watcher.py\" --st-root \"$ST_ROOT\" --every 5 --keep-tail 1"
echo "  3. Optional: pass --model <your-agy-model> to choose a fast model for background summaries."
