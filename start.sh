#!/bin/zsh
set -eu
PROJECT_DIR="${0:A:h}"
for active_pid in $(pgrep -x WhisperTyper || true); do
    if [ "$active_pid" != "$$" ]; then
        echo 'WhisperTyper 正在執行。若要使用更新版本，請先從選單結束目前版本，再重新啟動。'
        exit 0
    fi
done
if [ ! -x "$PROJECT_DIR/build/WhisperTyper.app/Contents/MacOS/WhisperTyper" ]; then
    "$PROJECT_DIR/build.sh"
fi
exec /usr/bin/open -n "$PROJECT_DIR/build/WhisperTyper.app"
