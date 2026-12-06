#!/usr/bin/env bash
# WhisperTyper（Linux）安裝檢查：逐項列出 ✅／❌ 與修正方法。只讀取，不修改任何設定。
target_dir="$HOME/.local/share/voicetyper"
ext_uuid="whispertyper-focus@whispertyper.local"
fail=0
ok()  { printf '✅ %s\n' "$1"; }
bad() { printf '❌ %s\n   → %s\n' "$1" "$2"; fail=1; }

echo "== 語音服務 =="
test -x "$target_dir/venv/bin/python" && ok "Python 環境：$target_dir/venv" \
  || bad "找不到 Python 環境" "依 linux/README.md「全新安裝」建立 venv 並安裝 faster-whisper"
systemctl --user is-active --quiet voicetyper.service && ok "voicetyper.service 執行中" \
  || bad "voicetyper.service 沒有執行" "systemctl --user restart voicetyper；看原因：journalctl --user -u voicetyper -n 50"
systemctl --user is-active --quiet voicetyper-tray.service && ok "常駐麥克風圖示執行中" \
  || bad "voicetyper-tray.service 沒有執行" "bash linux/install-ui.sh"

echo "== 錄音／剪貼簿／貼上 =="
for c in pw-record wl-copy ydotool zenity gdbus; do
  command -v "$c" >/dev/null && ok "$c" || bad "缺少 $c" "sudo apt install pipewire-bin wl-clipboard ydotool zenity libglib2.0-bin"
done
if [ "$(stat -c %G /dev/uinput 2>/dev/null)" = input ] && id -nG | grep -qw input; then
  ok "/dev/uinput 屬 input 群組，且你在 input 群組（ydotool 可送出 Ctrl+V）"
else
  bad "ydotool 沒有權限送出按鍵" "見 linux/README.md「全新安裝」第 3 步（uinput 規則＋加入 input 群組，然後重新開機）"
fi

echo "== 焦點偵測（問桌面，不問 App）=="
if gdbus call --session --dest org.whispertyper.Focus --object-path /org/whispertyper/Focus \
     --method org.whispertyper.Focus.Get >/dev/null 2>&1; then
  ok "桌面擴充功能有回應：$(gdbus call --session --dest org.whispertyper.Focus --object-path /org/whispertyper/Focus --method org.whispertyper.Focus.Get)"
elif test -d "$HOME/.local/share/gnome-shell/extensions/$ext_uuid"; then
  bad "擴充功能已安裝但沒有回應" "登出再登入一次（Wayland 只在登入時載入新擴充功能）；仍不行：gnome-extensions enable $ext_uuid"
else
  bad "沒有安裝桌面擴充功能" "bash linux/install-ui.sh，然後登出再登入"
fi
[ "$(gsettings get org.gnome.desktop.interface toolkit-accessibility)" = true ] && ok "輔助使用介面（AT-SPI）已開啟" \
  || bad "輔助使用介面沒開" "gsettings set org.gnome.desktop.interface toolkit-accessibility true，然後重新登入"
if test -f "$HOME/.vscode/argv.json" || command -v code >/dev/null; then
  grep -q '"force-renderer-accessibility"[[:space:]]*:[[:space:]]*true' "$HOME/.vscode/argv.json" 2>/dev/null \
    && ok "VS Code 已開啟 force-renderer-accessibility" \
    || bad "VS Code 沒開 force-renderer-accessibility（找不到 Claude Code／Codex 輸入框）" "bash linux/install-ui.sh，然後完全關閉 VS Code 再重開"
fi
if test -f /usr/share/applications/chatgpt.desktop; then
  grep -q 'force-renderer-accessibility' "$HOME/.local/share/applications/chatgpt.desktop" 2>/dev/null \
    && ok "ChatGPT 啟動捷徑已加上 force-renderer-accessibility" \
    || bad "ChatGPT 沒開 force-renderer-accessibility（找不到它的輸入框）" "bash linux/install-ui.sh，然後結束 ChatGPT 再重開"
  pid=$(pgrep -o -f /usr/lib/chatgpt/ChatGPT)
  if [ -n "$pid" ] && ! tr '\0' ' ' < "/proc/$pid/cmdline" | grep -q force-renderer-accessibility; then
    bad "執行中的 ChatGPT 是用舊設定開的" "從系統圖示選單選「結束」，再從應用程式選單重開"
  fi
fi

echo
[ $fail = 0 ] && echo "全部正常。" || echo "有項目需要處理（見上方 ❌）。最近的偵測紀錄：journalctl --user -u voicetyper -n 20 | grep -E 'focus kind|delivery'"
exit $fail
