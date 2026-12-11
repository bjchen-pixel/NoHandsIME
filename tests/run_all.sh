#!/bin/zsh
set -eu
cd "${0:A:h:h}"
mkdir -p build/audit
TEST_BIN_DIR="$(mktemp -d /tmp/whispertyper-audit.XXXXXX)"
trap 'rm -rf "$TEST_BIN_DIR"' EXIT
venv/bin/python -m unittest discover -s tests -v
for spec in SessionGate HotkeyPolicy InstanceLock WAVRecordingStore IMKCommit DeliveryRoute ProviderOptions CustomPolish LocalPolish SaveFlow MenuModel; do
    if [ "$spec" = HotkeyPolicy ]; then
        source_file=mac/HotkeyPolicy.swift
    elif [ "$spec" = ProviderOptions ]; then
        source_file=mac/ProviderOptions.swift
    elif [ "$spec" = CustomPolish ]; then
        source_file=mac/CustomPolish.swift
    elif [ "$spec" = LocalPolish ]; then
        source_file="mac/CustomPolish.swift mac/LocalPolish.swift"
    elif [ "$spec" = MenuModel ]; then
        source_file=mac/MenuModel.swift
    elif [ "$spec" = SaveFlow ]; then
        source_file=mac/SaveFlow.swift
    elif [ "$spec" = IMKCommit ]; then
        source_file=mac/IMKCommit.swift
    else
        source_file=mac/SessionPolicy.swift
    fi
    xcrun swiftc -swift-version 5 ${=source_file} "tests/${spec}Tests.swift" -o "$TEST_BIN_DIR/$spec"
    "$TEST_BIN_DIR/$spec"
done
for spec in HotkeyAdapter Pipeline; do
    if [ "$spec" = HotkeyAdapter ]; then test_flag=HOTKEY_ADAPTER_TEST; else test_flag=PIPELINE_TEST; fi
    xcrun swiftc -swift-version 5 -D "$test_flag" \
      mac/main.swift mac/SessionPolicy.swift mac/ResultWindow.swift mac/HotkeyPolicy.swift mac/HotkeySettingsWindow.swift mac/ProvidersWindow.swift mac/CustomPolishWindow.swift mac/CustomPolish.swift mac/LocalPolishWindow.swift mac/LocalPolish.swift mac/SaveFlow.swift mac/ProviderOptions.swift mac/IMKCommit.swift mac/IMKBackend.swift mac/MenuModel.swift \
      "tests/${spec}Tests.swift" -o "$TEST_BIN_DIR/$spec" \
      -framework Cocoa -framework AVFoundation -framework ApplicationServices -framework Carbon
    "$TEST_BIN_DIR/$spec"
done
zsh -n build.sh start.sh WhisperTyper
bash -n start.command stop.sh
plutil -lint mac/Info.plist mac/imk/Info.plist mac/com.local.whispertyper.plist
printf 'PASS: all automated checks completed; live microphone and target-app verification remain separate.\n'
