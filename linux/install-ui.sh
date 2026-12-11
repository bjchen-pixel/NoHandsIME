#!/usr/bin/env bash
# Update an existing installation; preserve models, keys and settings.
set -euo pipefail
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(cd -- "$source_dir/.." && pwd)"
target_dir="$HOME/.local/share/voicetyper"
python_bin="$target_dir/venv/bin/python"
# UI language: same rule as the tray (linux_text.detect_lang); Chinese when it cannot be read.
ui_lang="$(python3 -I -c 'import sys; sys.path[:0] = sys.argv[1:]; import linux_text; print(linux_text.detect_lang())' \
  "$source_dir" "$repo_dir" 2>/dev/null || echo zh)"
say() { if [ "$ui_lang" = zh ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
test -x "$python_bin" || { say '請先安裝 VoiceTyper 的 Python 環境與模型。' 'Install the VoiceTyper Python environment and model first.' >&2; exit 1; }
export GI_TYPELIB_PATH="$target_dir/runtime/usr/lib/x86_64-linux-gnu/girepository-1.0${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
"$python_bin" -c 'import gi; gi.require_version("Gtk", "3.0"); gi.require_version("AyatanaAppIndicator3", "0.1")'
backup_dir="$target_dir/.backups/ui-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup_dir" "$target_dir/icons" "$HOME/.config/systemd/user" "$HOME/.local/share/applications"
for name in voicetyper.py voicetyper-tray.py linux_text.py ibus_commit.py ibus_backend.py reload.sh text_processing.py delivery_policy.py recording_archive.py cloud_asr.py vocabulary.py cloud_polish.py pipeline.py speech_gate.py key_rejection.py providers.py translation.py languages.py ui_text.py README.md; do
  if test -f "$target_dir/$name"; then cp -p "$target_dir/$name" "$backup_dir/$name"; fi
done
printf '%s\n' "$repo_dir" > "$target_dir/source_dir"
cp "$source_dir/voicetyper.py" "$source_dir/voicetyper-tray.py" "$source_dir/linux_text.py" "$source_dir/ibus_commit.py" "$source_dir/ibus_backend.py" "$source_dir/reload.sh" "$target_dir/"
chmod +x "$target_dir/reload.sh"
cp "$source_dir/../text_processing.py" "$source_dir/README.md" "$target_dir/"
cp "$source_dir/../delivery_policy.py" "$source_dir/../recording_archive.py" "$source_dir/../cloud_asr.py" "$source_dir/../vocabulary.py" "$source_dir/../cloud_polish.py" "$source_dir/../pipeline.py" "$source_dir/../speech_gate.py" "$source_dir/../key_rejection.py" "$source_dir/../providers.py" "$source_dir/../translation.py" "$source_dir/../languages.py" "$source_dir/../ui_text.py" "$target_dir/"
cp "$source_dir"/icons/*.svg "$target_dir/icons/"
cp "$source_dir/voicetyper-tray.service" "$HOME/.config/systemd/user/"
# IBus 送字：服務停止時 ibus-daemon 會清空全域引擎，停止後補回使用者原本的引擎。
# 用 drop-in 而不是覆蓋 voicetyper.service（本機另有 drop-in，見 PLAN 雷區）。
mkdir -p "$HOME/.config/systemd/user/voicetyper.service.d"
cp "$source_dir/60-ibus-restore.conf" "$HOME/.config/systemd/user/voicetyper.service.d/"
# 跟著桌面登入啟動、登出停止（原本掛 default.target，重新登入後不會再啟動）。
cp "$source_dir/70-graphical-session.conf" "$HOME/.config/systemd/user/voicetyper.service.d/"
cp "$source_dir/WhisperTyper.desktop" "$HOME/.local/share/applications/"

# ---- 焦點偵測所需的桌面設定（規則：問桌面，不問 App；見 shared/RULES.md）----
# 1) GNOME Shell 擴充功能：向桌面查詢目前鍵盤焦點所在的視窗（只回傳 pid 與 WM class）。
ext_uuid="whispertyper-focus@whispertyper.local"
ext_root="$HOME/.local/share/gnome-shell/extensions"
ext_dir="$ext_root/$ext_uuid"
# 舊版用過別的 UUID：移除其他 whispertyper-focus@* 目錄，免得兩份擴充功能搶同一個 D-Bus 名稱。
for old_dir in "$ext_root"/whispertyper-focus@*; do
  if [ -d "$old_dir" ] && [ "$old_dir" != "$ext_dir" ]; then rm -rf "$old_dir"; fi
done
mkdir -p "$ext_dir"
cp "$source_dir/gnome-extension/$ext_uuid/"* "$ext_dir/"
python3 -I - "$ext_uuid" <<'PY'
import ast, subprocess, sys
uuid = sys.argv[1]
cur = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                     capture_output=True, text=True).stdout.strip()
items = list(ast.literal_eval(cur.replace("@as ", ""))) if cur else []
kept = [i for i in items if not (i.startswith("whispertyper-focus@") and i != uuid)]
if uuid not in kept:
    kept.append(uuid)
if kept != items:
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(kept)], check=True)
PY
gsettings set org.gnome.shell disable-user-extensions false

# 2) 開啟輔助使用介面（AT-SPI），用來在目標 App 裡找打字游標。
gsettings set org.gnome.desktop.interface toolkit-accessibility true

# 3) Electron／Chromium App 預設不公開畫面結構，要加 force-renderer-accessibility。
#    VS Code：寫進 ~/.vscode/argv.json（保留原有內容與註解）。
if command -v code >/dev/null 2>&1 || test -d "$HOME/.vscode"; then
  mkdir -p "$HOME/.vscode"
  python3 -I - "$HOME/.vscode/argv.json" <<'PY'
import re, sys
path = sys.argv[1]
try:
    text = open(path, encoding="utf-8").read()
except FileNotFoundError:
    open(path, "w", encoding="utf-8").write('{\n\t"force-renderer-accessibility": true\n}\n')
    sys.exit(0)
if not re.search(r'^\s*"force-renderer-accessibility"', text, re.M):
    text = text.replace("{", '{\n\t"force-renderer-accessibility": true,', 1)
    open(path, "w", encoding="utf-8").write(text)
PY
fi
#    ChatGPT 桌面版：在使用者目錄建立帶參數的啟動捷徑（不改系統檔）。
if test -f /usr/share/applications/chatgpt.desktop; then
  sed 's#^Exec=chatgpt #Exec=chatgpt --force-renderer-accessibility #' \
    /usr/share/applications/chatgpt.desktop > "$HOME/.local/share/applications/chatgpt.desktop"
fi
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

systemctl --user daemon-reload
# 舊安裝掛在 default.target：拿掉，改掛 graphical-session.target（drop-in 的 [Install] 不會被 systemd 採用）。
# 已安裝的服務檔不會被本腳本覆蓋（本機另有設定），只改它的 [Install]，
# 否則狀態列「登入後自動啟動」執行 systemctl enable 時又會掛回 default.target。
sed -i 's/^WantedBy=default.target$/WantedBy=graphical-session.target/' "$HOME/.config/systemd/user/voicetyper.service"
rm -f "$HOME/.config/systemd/user/default.target.wants/voicetyper.service"
systemctl --user add-wants graphical-session.target voicetyper.service
systemctl --user restart voicetyper.service
systemctl --user enable --now voicetyper-tray.service
systemctl --user restart voicetyper-tray.service
# 閃退排查（2026-12-05）：偵測 gnome-shell segfault，自動存下前後紀錄。
cp "$source_dir/crash-watch.sh" "$target_dir/"
chmod +x "$target_dir/crash-watch.sh"
cp "$source_dir/voicetyper-crashwatch.service" "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now voicetyper-crashwatch.service
systemctl --user restart voicetyper-crashwatch.service

if gdbus call --session --dest org.whispertyper.Focus --object-path /org/whispertyper/Focus \
     --method org.whispertyper.Focus.Get >/dev/null 2>&1; then
  say "安裝完成。" "Installed."
else
  say "安裝完成。【請登出再登入一次】桌面擴充功能才會載入；登入前語音輸入只會跳出文字視窗、不會自動貼上。" \
    "Installed. [Log out and back in once] so the desktop extension loads; until then dictation only opens a text window instead of typing."
fi
say "VS Code、ChatGPT 若正在執行，請完全關閉後重開，新的輔助使用設定才會生效。" \
  "If VS Code or ChatGPT is running, quit it completely and reopen it so the new accessibility setting applies."
say "檢查安裝狀態：bash $source_dir/doctor.sh" "Check the installation: bash $source_dir/doctor.sh"
