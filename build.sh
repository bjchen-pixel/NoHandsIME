#!/bin/zsh
set -eu
ROOT="${0:A:h}"
cd "$ROOT"
APP_PATH="${1:-build/WhisperTyper.app}"
IM_PATH="${WHISPERTYPER_IM_PATH:-$HOME/Library/Input Methods/WhisperTyperIM.app}"

SIGN_ID="${SIGN_IDENTITY:-}"
if [[ -z "$SIGN_ID" ]]; then
  if security find-identity -v -p codesigning 2>/dev/null | grep -q '"WhisperTyper Local Sign"'; then
    SIGN_ID="WhisperTyper Local Sign"
  else
    SIGN_ID="-"
  fi
fi

# 1. Build main menu-bar app
mkdir -p "$APP_PATH/Contents/MacOS"
# Replace the executable atomically; a running instance keeps its existing inode.
BUILD_BINARY="$(mktemp "$APP_PATH/Contents/MacOS/.WhisperTyper.XXXXXX")"
trap 'rm -f "$BUILD_BINARY"' EXIT
xcrun swiftc -O -swift-version 5 -target arm64-apple-macosx14.0 \
  mac/main.swift mac/SessionPolicy.swift mac/ResultWindow.swift mac/HotkeyPolicy.swift mac/HotkeySettingsWindow.swift mac/ProvidersWindow.swift mac/CustomPolishWindow.swift mac/CustomPolish.swift mac/LocalPolishWindow.swift mac/LocalPolish.swift mac/SaveFlow.swift mac/ProviderOptions.swift mac/IMKCommit.swift mac/IMKBackend.swift mac/MenuModel.swift \
  -o "$BUILD_BINARY" -framework Cocoa -framework AVFoundation -framework ApplicationServices -framework Carbon
mv -f "$BUILD_BINARY" "$APP_PATH/Contents/MacOS/WhisperTyper"
cp mac/Info.plist "$APP_PATH/Contents/Info.plist"
# Localized text (S12 U1): en / zh-Hant / zh-Hans .lproj folders. Replace the folders so removed keys do not linger.
mkdir -p "$APP_PATH/Contents/Resources"
for lproj in mac/Resources/*.lproj; do
  rm -rf "$APP_PATH/Contents/Resources/${lproj:t}"
  cp -R "$lproj" "$APP_PATH/Contents/Resources/${lproj:t}"
done
/usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 2.0.0' "$APP_PATH/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleVersion 15' "$APP_PATH/Contents/Info.plist"
codesign --force --sign "$SIGN_ID" "$APP_PATH"
printf 'Built: %s (signed with: %s)\n' "$APP_PATH" "$SIGN_ID"

# 2. Build & install Input Method Kit bundle into ~/Library/Input Methods/
mkdir -p "$IM_PATH/Contents/MacOS"
mkdir -p "$IM_PATH/Contents/Resources/en.lproj"
mkdir -p "$IM_PATH/Contents/Resources/zh-Hant.lproj"
IM_BINARY="$(mktemp "$IM_PATH/Contents/MacOS/.WhisperTyperIM.XXXXXX")"
trap 'rm -f "$BUILD_BINARY" "$IM_BINARY"' EXIT
xcrun swiftc -O -swift-version 5 -target arm64-apple-macosx14.0 \
  mac/imk/WhisperTyperIMMain.swift \
  -o "$IM_BINARY" -framework Cocoa -framework InputMethodKit -framework Carbon
mv -f "$IM_BINARY" "$IM_PATH/Contents/MacOS/WhisperTyperIM"
cp mac/imk/Info.plist "$IM_PATH/Contents/Info.plist"
cp mac/imk/InfoPlist.strings "$IM_PATH/Contents/Resources/en.lproj/InfoPlist.strings"
cp mac/imk/InfoPlist.strings "$IM_PATH/Contents/Resources/zh-Hant.lproj/InfoPlist.strings"
codesign --force --deep --sign "$SIGN_ID" "$IM_PATH"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$IM_PATH" 2>/dev/null || true
printf 'Built IM: %s (signed with: %s)\n' "$IM_PATH" "$SIGN_ID"

if [[ -z "${WHISPERTYPER_SKIP_LAUNCHAGENT:-}" && -d "$HOME/Library/LaunchAgents" ]]; then
  APP_ABS="${APP_PATH:A}/Contents/MacOS/WhisperTyper"
  sed "s|__WHISPERTYPER_EXECUTABLE__|$APP_ABS|g" mac/com.local.whispertyper.plist > "$HOME/Library/LaunchAgents/com.local.whispertyper.plist"
  printf 'Updated LaunchAgent: %s\n' "$HOME/Library/LaunchAgents/com.local.whispertyper.plist"
fi
