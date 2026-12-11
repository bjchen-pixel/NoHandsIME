import Foundation
@main
struct MenuModelTests {
    static func main() {
        // Slice 1: one grey line joins status and engine, led by a coloured dot.
        precondition(MenuStatusLine.title(status: "待命", engine: "Groq（雲端）") == "● 待命 · Groq（雲端）")
        precondition(MenuStatusLine.title(status: "待命", engine: "") == "● 待命", "No engine text yet: no dangling separator")
        precondition(StatusDot(icon: "🎙️") == .green)
        precondition(StatusDot(icon: "📄") == .green)
        precondition(StatusDot(icon: "🔴") == .red)
        precondition(StatusDot(icon: "⚡") == .yellow)
        precondition(StatusDot(icon: "⏳") == .yellow)
        precondition(StatusDot(icon: "⚠️") == .yellow)
        // Slice 2: the last-sentence row is clickable only when there is text, and copies that exact text.
        precondition(!LastSentenceRow.isClickable(latestText: ""))
        precondition(!LastSentenceRow.isClickable(latestText: " \n"), "Whitespace is not a sentence")
        precondition(LastSentenceRow.isClickable(latestText: "你好 world"))
        precondition(LastSentenceRow.textToCopy(latestText: "  你好 world\n") == "  你好 world\n", "Copy the full text untouched")
        // Last-sentence state: the row shows the start of the sentence itself; a password field hides it and is not clickable.
        var last = LastSentenceState(placeholderTitle: "上一句：尚無", secureTitle: "上一句：（密碼欄，不顯示）", titleFormat: "上一句：%@")
        precondition(last.title == "上一句：尚無" && last.copyPayload == nil && !last.isClickable, "Starts empty and not clickable")
        last.record(text: "你好 world")
        precondition(last.title == "上一句：你好 world", "The row shows the sentence itself")
        precondition(last.copyPayload == "你好 world", "Copy the sentence, never the row title")
        precondition(last.isClickable)
        precondition(last.displayTitle(copied: false, copiedTitle: "上一句：已複製") == "上一句：你好 world")
        precondition(last.displayTitle(copied: true, copiedTitle: "上一句：已複製") == "上一句：已複製")
        let long = "一二三四五六七八九十一二三四五六七八九十甲乙三四五六七"
        last.record(text: long)
        precondition(last.title == "上一句：一二三四五六七八九十一二三四五六七八九十甲乙三四…", "24 characters then an ellipsis")
        precondition(last.copyPayload == long, "The click still copies the whole sentence")
        last.record(text: "exactly twenty-four chr")
        precondition(!last.title.hasSuffix("…"), "23 characters are shown whole")
        last.record(text: "abcdefghijklmnopqrstuvwx")
        precondition(last.title == "上一句：abcdefghijklmnopqrstuvwx", "Exactly 24 characters get no ellipsis")
        last.record(text: "第一行\n第二行\n\n第三行")
        precondition(last.title == "上一句：第一行 第二行 第三行", "Line breaks and runs of blanks become one space")
        last.recordSecure()
        precondition(last.title == "上一句：（密碼欄，不顯示）", "A password field hides the sentence")
        precondition(last.copyPayload == nil && !last.isClickable, "A password field row cannot be clicked or copied")
        precondition(last.displayTitle(copied: false, copiedTitle: "上一句：已複製") == "上一句：（密碼欄，不顯示）")
        last.record(text: "下一句")
        precondition(last.title == "上一句：下一句" && last.isClickable && last.copyPayload == "下一句", "A normal sentence replaces the password state")
        last.recordSecure()
        last.clear()
        precondition(last.copyPayload == nil && !last.isClickable, "Cleared: nothing to copy, not clickable")
        precondition(last.title == "上一句：尚無", "Cleared: the title goes back to the placeholder, even after a password field")
        precondition(last.displayTitle(copied: false, copiedTitle: "上一句：已複製") == "上一句：尚無")
        last.record(text: "  \n")
        precondition(!last.isClickable && last.copyPayload == nil, "A whitespace-only result is not a sentence")
        // Slice 3: the cancel row shows only while recording, recognising or waiting to paste.
        precondition(CancelRow.isHidden(isRecording: false, isTranscribing: false, hasPendingPaste: false))
        precondition(!CancelRow.isHidden(isRecording: true, isTranscribing: false, hasPendingPaste: false))
        precondition(!CancelRow.isHidden(isRecording: false, isTranscribing: true, hasPendingPaste: false))
        precondition(!CancelRow.isHidden(isRecording: false, isTranscribing: false, hasPendingPaste: true))
        // Slice 4: the record row names the configurable hotkey and flips to stop while recording.
        precondition(ToggleRow.title(isRecording: false, hotkey: "右 ⌥", start: "開始錄音（%@）", stop: "停止錄音（%@）") == "開始錄音（右 ⌥）")
        precondition(ToggleRow.title(isRecording: true, hotkey: "F5", start: "開始錄音（%@）", stop: "停止錄音（%@）") == "停止錄音（F5）")
        // Slice 5: the top-level menu order, with the settings and troubleshooting submenus.
        let top: [MenuEntry] = [.status, .lastSentence, .separator, .toggle, .cancel, .retry, .separator,
                                .modeClean, .modeAI, .modeRaw, .speak, .translate, .separator,
                                .settings, .troubleshooting, .separator, .quit]
        precondition(MenuLayout.topLevel == top)
        let settings: [MenuEntry] = [.providers, .vocabulary, .hotkeys, .separator, .autoPaste]
        precondition(MenuLayout.settings == settings)
        let trouble: [MenuEntry] = [.version, .latestResult, .testEngine, .accessibility, .clearData, .separator, .reload]
        precondition(MenuLayout.troubleshooting == trouble)
        print("✓ Menu model: status line, last-sentence row, cancel visibility, record row title, menu order")
    }
}
