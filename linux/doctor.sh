#!/usr/bin/env bash
# WhisperTyper（Linux）安裝檢查：逐項列出 ✅／❌ 與修正方法。只讀取，不修改任何設定。
target_dir="$HOME/.local/share/voicetyper"
ext_uuid="whispertyper-focus@whispertyper.local"
fail=0
source_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# UI language: same rule as the tray (linux_text.detect_lang); Chinese when it cannot be read.
ui_lang="$(python3 -I -c 'import sys; sys.path[:0] = sys.argv[1:]; import linux_text; print(linux_text.detect_lang())' \
  "$source_dir" "$source_dir/.." 2>/dev/null || echo zh)"
say() { if [ "$ui_lang" = zh ]; then printf '%s\n' "$1"; else printf '%s\n' "$2"; fi; }
ok()  { printf '✅ %s\n' "$1"; }
bad() { printf '❌ %s\n   → %s\n' "$1" "$2"; fail=1; }

say "== 語音服務 ==" "== Dictation service =="
test -x "$target_dir/venv/bin/python" && ok "$(say "Python 環境：$target_dir/venv" "Python environment: $target_dir/venv")" \
  || bad "$(say "找不到 Python 環境" "Python environment not found")" \
       "$(say "依 linux/README.md「全新安裝」建立 venv 並安裝 faster-whisper" "Create the venv and install faster-whisper as in linux/README.md (fresh install)")"
systemctl --user is-active --quiet voicetyper.service && ok "$(say "voicetyper.service 執行中" "voicetyper.service is running")" \
  || bad "$(say "voicetyper.service 沒有執行" "voicetyper.service is not running")" \
       "$(say "systemctl --user restart voicetyper；看原因：journalctl --user -u voicetyper -n 50" "systemctl --user restart voicetyper; see why: journalctl --user -u voicetyper -n 50")"
systemctl --user is-active --quiet voicetyper-tray.service && ok "$(say "常駐麥克風圖示執行中" "Tray microphone icon is running")" \
  || bad "$(say "voicetyper-tray.service 沒有執行" "voicetyper-tray.service is not running")" "bash linux/install-ui.sh"

say "== 錄音／剪貼簿／貼上 ==" "== Recording / clipboard / paste =="
for c in pw-record wl-copy ydotool zenity gdbus; do
  command -v "$c" >/dev/null && ok "$c" || bad "$(say "缺少 $c" "Missing $c")" "sudo apt install pipewire-bin wl-clipboard ydotool zenity libglib2.0-bin"
done
if [ "$(stat -c %G /dev/uinput 2>/dev/null)" = input ] && id -nG | grep -qw input; then
  ok "$(say "/dev/uinput 屬 input 群組，且你在 input 群組（ydotool 可送出 Ctrl+V）" "/dev/uinput belongs to the input group and you are in it (ydotool can send Ctrl+V)")"
else
  bad "$(say "ydotool 沒有權限送出按鍵" "ydotool may not send keys")" \
      "$(say "見 linux/README.md「全新安裝」第 3 步（uinput 規則＋加入 input 群組，然後重新開機）" "See linux/README.md, fresh install step 3 (uinput rule, join the input group, then reboot)")"
fi

say "== 焦點偵測（問桌面，不問 App）==" "== Focus detection (ask the desktop, not the app) =="
if gdbus call --session --dest org.whispertyper.Focus --object-path /org/whispertyper/Focus \
     --method org.whispertyper.Focus.Get >/dev/null 2>&1; then
  ok "$(say "桌面擴充功能有回應：" "Desktop extension answers: ")$(gdbus call --session --dest org.whispertyper.Focus --object-path /org/whispertyper/Focus --method org.whispertyper.Focus.Get)"
elif test -d "$HOME/.local/share/gnome-shell/extensions/$ext_uuid"; then
  bad "$(say "擴充功能已安裝但沒有回應" "Extension is installed but does not answer")" \
      "$(say "登出再登入一次（Wayland 只在登入時載入新擴充功能）；仍不行：gnome-extensions enable $ext_uuid" "Log out and back in (Wayland loads new extensions only at login); still failing: gnome-extensions enable $ext_uuid")"
else
  bad "$(say "沒有安裝桌面擴充功能" "Desktop extension is not installed")" "$(say "bash linux/install-ui.sh，然後登出再登入" "bash linux/install-ui.sh, then log out and back in")"
fi
[ "$(gsettings get org.gnome.desktop.interface toolkit-accessibility)" = true ] && ok "$(say "輔助使用介面（AT-SPI）已開啟" "Accessibility (AT-SPI) is on")" \
  || bad "$(say "輔助使用介面沒開" "Accessibility is off")" \
       "$(say "gsettings set org.gnome.desktop.interface toolkit-accessibility true，然後重新登入" "gsettings set org.gnome.desktop.interface toolkit-accessibility true, then log in again")"
if test -f "$HOME/.vscode/argv.json" || command -v code >/dev/null; then
  grep -q '"force-renderer-accessibility"[[:space:]]*:[[:space:]]*true' "$HOME/.vscode/argv.json" 2>/dev/null \
    && ok "$(say "VS Code 已開啟 force-renderer-accessibility" "VS Code has force-renderer-accessibility on")" \
    || bad "$(say "VS Code 沒開 force-renderer-accessibility（找不到 Claude Code／Codex 輸入框）" "VS Code lacks force-renderer-accessibility (Claude Code / Codex input boxes cannot be found)")" \
         "$(say "bash linux/install-ui.sh，然後完全關閉 VS Code 再重開" "bash linux/install-ui.sh, then quit VS Code completely and reopen it")"
fi
if test -f /usr/share/applications/chatgpt.desktop; then
  grep -q 'force-renderer-accessibility' "$HOME/.local/share/applications/chatgpt.desktop" 2>/dev/null \
    && ok "$(say "ChatGPT 啟動捷徑已加上 force-renderer-accessibility" "ChatGPT launcher has force-renderer-accessibility")" \
    || bad "$(say "ChatGPT 沒開 force-renderer-accessibility（找不到它的輸入框）" "ChatGPT lacks force-renderer-accessibility (its input box cannot be found)")" \
         "$(say "bash linux/install-ui.sh，然後結束 ChatGPT 再重開" "bash linux/install-ui.sh, then quit ChatGPT and reopen it")"
  pid=$(pgrep -o -f /usr/lib/chatgpt/ChatGPT)
  if [ -n "$pid" ] && ! tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q force-renderer-accessibility; then
    bad "$(say "執行中的 ChatGPT 是用舊設定開的" "The running ChatGPT was started with the old setting")" \
        "$(say "從系統圖示選單選「結束」，再從應用程式選單重開" "Choose Quit from its tray menu, then reopen it from the app menu")"
  fi
fi

echo
[ $fail = 0 ] && say "全部正常。" "All good." \
  || say "有項目需要處理（見上方 ❌）。最近的偵測紀錄：journalctl --user -u voicetyper -n 20 | grep -E 'focus kind|delivery'" \
         "Some items need attention (see ❌ above). Recent detection log: journalctl --user -u voicetyper -n 20 | grep -E 'focus kind|delivery'"
exit $fail
