#!/bin/zsh
set -eu
PROJECT_DIR="${0:A:h}"
# UI language as the app picks it: the first of the user's languages it ships (en, zh-*); English otherwise.
ui_lang() {
  case "$(defaults read -g AppleLanguages 2>/dev/null | tr -d ' "(),' | grep -E '^(en|zh)' | head -n 1)" in
    zh*) echo zh ;; *) echo en ;;
  esac
}
for active_pid in $(pgrep -x WhisperTyper || true); do
    if [ "$active_pid" != "$$" ]; then
        if [ "$(ui_lang)" = zh ]; then
            echo 'WhisperTyper 正在執行。若要使用更新版本，請先從選單結束目前版本，再重新啟動。'
        else
            echo 'WhisperTyper is already running. To use a newer version, quit it from its menu first, then start it again.'
        fi
        exit 0
    fi
done
if [ ! -x "$PROJECT_DIR/build/WhisperTyper.app/Contents/MacOS/WhisperTyper" ]; then
    "$PROJECT_DIR/build.sh"
fi
exec /usr/bin/open -n "$PROJECT_DIR/build/WhisperTyper.app"
