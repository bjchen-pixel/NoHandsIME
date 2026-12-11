#!/bin/zsh
# Restart WhisperTyper and load the newest code (menu: 重啟並載入程式).
# Usage: reload.sh [pid-of-running-app]
#   1. wait for the app to quit
#   2. stop this project's recognition server (also one left behind by an earlier app)
#   3. rebuild only when something under mac/ is newer than the built app
#   4. open the app again (a failed build keeps the old app and says so)
set -u
ROOT="${0:A:h}"
cd "$ROOT"
APP="$ROOT/build/WhisperTyper.app"
BIN="$APP/Contents/MacOS/WhisperTyper"
LOG_DIR="$HOME/Library/Logs/WhisperTyper"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/reload.log"
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') reload"

# UI language as the app picks it: the first of the user's languages it ships (en, zh-*); English otherwise.
ui_lang() {
  case "$(defaults read -g AppleLanguages 2>/dev/null | tr -d ' "(),' | grep -E '^(en|zh)' | head -n 1)" in
    zh*) echo zh ;; *) echo en ;;
  esac
}

notify() {
  /usr/bin/osascript -e "display notification \"$1\" with title \"WhisperTyper\"" >/dev/null 2>&1 || true
}

if [[ -n "${1:-}" ]]; then
  for _ in {1..50}; do
    kill -0 "$1" 2>/dev/null || break
    sleep 0.2
  done
fi

pkill -f "$ROOT/whisper_server.py" 2>/dev/null && echo "stopped recognition server"
for _ in {1..25}; do
  pgrep -f "$ROOT/whisper_server.py" >/dev/null || break
  sleep 0.2
done

if [[ ! -x "$BIN" || -n "$(find mac -newer "$BIN" -type f 2>/dev/null | head -1)" ]]; then
  echo "mac/ changed: building"
  if ./build.sh; then
    echo "build ok"
  else
    echo "build FAILED: opening the previous app"
    if [ "$(ui_lang)" = zh ]; then
      notify "編譯失敗，先用舊版開啟。細節在 ~/Library/Logs/WhisperTyper/reload.log"
    else
      notify "Build failed; opening the previous version. Details: ~/Library/Logs/WhisperTyper/reload.log"
    fi
  fi
else
  echo "no Swift change: restart only"
fi

/usr/bin/open -n "$APP"
echo "opened $APP"
