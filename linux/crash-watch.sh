#!/usr/bin/env bash
# 閃退排查（2026-12-05 起，見 PLAN 雷區）：偵測 gnome-shell segfault，
# 自動把閃退前 20 秒到後 3 秒的系統紀錄存到 ~/.local/state/voicetyper/crashes/，
# 再發通知提示紀錄檔位置。紀錄裡有 voicetyper 的足跡（stop / shell focus query /
# atspi probe / tray icon），用毫秒時間和 kernel 的 segfault 那一行比對。
set -u
here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# UI language: same rule as the tray (linux_text.detect_lang); Chinese when it cannot be read.
ui_lang="$(python3 -I -c 'import sys; sys.path[:0] = sys.argv[1:]; import linux_text; print(linux_text.detect_lang())' \
  "$here" "$here/.." 2>/dev/null || echo zh)"
say() { if [ "$ui_lang" = zh ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
out_dir="${XDG_STATE_HOME:-$HOME/.local/state}/voicetyper/crashes"
mkdir -p "$out_dir"

journalctl -k -f -n 0 -o short-unix --grep 'gnome-shell\[[0-9]+\]: segfault' |
while read -r ts rest; do
  sleep 3
  sec=${ts%.*}
  file="$out_dir/$(date -d "@$sec" +%Y%m%d-%H%M%S).log"
  {
    echo "segfault: $rest"
    echo "core files:"
    ls -la "$HOME"/core* 2>/dev/null || echo "(none)"
    echo
    journalctl -b 0 --no-pager -o short-precise --since "@$((sec - 20))" --until "@$((sec + 3))" |
      grep -v 'Could not resolve keysym'
  } > "$file"
  echo "crash recorded: $file"
  # 新的 gnome-shell 要十幾秒才起來，晚一點再發通知。
  (sleep 25; notify-send -u critical "$(say "WhisperTyper：記錄到一次桌面閃退" "WhisperTyper: a desktop crash was recorded")" \
     "$(say "紀錄檔：$file" "Log file: $file")" || true) &
done
