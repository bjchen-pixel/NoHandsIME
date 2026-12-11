#!/usr/bin/env bash
# Restart VoiceTyper + tray and load the newest code from the repository (menu: 重啟並載入程式).
# Runs outside voicetyper-tray.service via `systemd-run --user --collect` so restarting the tray
# service does not kill this helper midway.
set -u

target_dir="$HOME/.local/share/voicetyper"
mkdir -p "$target_dir"
log_file="$target_dir/reload.log"
exec >>"$log_file" 2>&1

echo "=== $(date '+%F %T') reload"

# UI language: same rule as the tray (linux_text.detect_lang); Chinese when it cannot be read.
ui_lang="$(python3 -I -c 'import sys; sys.path[:0] = sys.argv[1:]; import linux_text; print(linux_text.detect_lang())' \
  "$target_dir" 2>/dev/null || echo zh)"
say() { if [ "$ui_lang" = zh ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }

notify_fail() {
  notify-send -a "WhisperTyper" -u critical "WhisperTyper" "$1" >/dev/null 2>&1 || true
}

repo_dir="${1:-}"
if [ -z "$repo_dir" ] && [ -f "$target_dir/source_dir" ]; then
  IFS= read -r repo_dir < "$target_dir/source_dir" || true
fi

if [ -z "$repo_dir" ] || [ ! -f "$repo_dir/linux/install-ui.sh" ]; then
  echo "reload FAILED: repository not found ($repo_dir)"
  notify_fail "$(say "找不到專案原始碼目錄，無法載入新程式。詳見 ~/.local/share/voicetyper/reload.log" \
    "Source folder not found, so the new code was not loaded. Details: ~/.local/share/voicetyper/reload.log")"
  exit 1
fi

python_bin="$target_dir/venv/bin/python"
if [ ! -x "$python_bin" ]; then
  python_bin="python3"
fi

# Pre-check syntax before touching installed files so a typo in the repo keeps the old daemon alive.
if ! "$python_bin" -m py_compile \
    "$repo_dir/linux/voicetyper.py" \
    "$repo_dir/linux/voicetyper-tray.py" \
    "$repo_dir/linux/linux_text.py" \
    "$repo_dir/linux/ibus_commit.py" \
    "$repo_dir/linux/ibus_backend.py" \
    "$repo_dir/text_processing.py" \
    "$repo_dir/delivery_policy.py" \
    "$repo_dir/recording_archive.py" \
    "$repo_dir/cloud_asr.py" \
    "$repo_dir/vocabulary.py" \
    "$repo_dir/cloud_polish.py" \
    "$repo_dir/key_rejection.py" \
    "$repo_dir/speech_gate.py" \
    "$repo_dir/providers.py" \
    "$repo_dir/translation.py" \
    "$repo_dir/languages.py" \
    "$repo_dir/ui_text.py" \
    "$repo_dir/pipeline.py"; then
  echo "reload FAILED: Python syntax check failed; keeping existing installation running"
  notify_fail "$(say "新程式碼語法檢查失敗，已維持舊版繼續運作。詳見 ~/.local/share/voicetyper/reload.log" \
    "The new code failed its syntax check; the current version keeps running. Details: ~/.local/share/voicetyper/reload.log")"
  exit 1
fi

prev_backup="$(ls -1dt "$target_dir/.backups"/ui-* 2>/dev/null | head -n 1 || true)"

if bash "$repo_dir/linux/install-ui.sh"; then
  # Ensure the tray itself is restarted even if install-ui.sh only ran `enable --now`.
  systemctl --user restart voicetyper-tray.service
  echo "reload ok (repo=$repo_dir)"
  exit 0
fi

echo "reload FAILED: install-ui.sh returned non-zero; restoring previous files if backed up"
latest_backup="$(ls -1dt "$target_dir/.backups"/ui-* 2>/dev/null | head -n 1 || true)"
if [ -n "$latest_backup" ] && [ "$latest_backup" != "$prev_backup" ] && [ -d "$latest_backup" ]; then
  cp -p "$latest_backup"/* "$target_dir/" 2>/dev/null || true
fi
systemctl --user start voicetyper.service voicetyper-tray.service >/dev/null 2>&1 || true
notify_fail "$(say "重啟並載入程式失敗，已維持舊版繼續運作。詳見 ~/.local/share/voicetyper/reload.log" \
  "Restart and reload failed; the current version keeps running. Details: ~/.local/share/voicetyper/reload.log")"
exit 1
