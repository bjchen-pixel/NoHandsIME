import Foundation

/// Colour of the dot at the start of the menu's status line.
enum StatusDot: Equatable {
    case green, red, yellow

    /// The status icon the app already passes to `updateStatus`: recording is red, work in progress or a warning is
    /// yellow, everything else (ready, done) is green.
    init(icon: String) {
        switch icon {
        case "🔴": self = .red
        case "⚡", "⏳", "⚠️": self = .yellow
        default: self = .green
        }
    }
}

enum MenuStatusLine {
    /// "● 待命 · Groq（雲端）": status and engine on one line. The dot's colour is applied by the caller.
    static func title(status: String, engine: String) -> String {
        engine.isEmpty ? "● \(status)" : "● \(status) · \(engine)"
    }
}

/// The 「上一句」 row: click to copy the whole last result.
enum LastSentenceRow {
    static func isClickable(latestText: String) -> Bool {
        !latestText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    static func textToCopy(latestText: String) -> String { latestText }
}

/// What the 「上一句」 row knows: the full last result (what a click copies) and its one-line title.
/// The title is the start of the sentence itself; a sentence refused by a password field is hidden and cannot be copied.
struct LastSentenceState {
    static let previewLength = 24

    let placeholderTitle: String
    let secureTitle: String
    /// Localized "上一句：%@".
    let titleFormat: String
    private(set) var text = ""
    private(set) var isSecure = false
    private var hasSentence = false

    init(placeholderTitle: String, secureTitle: String, titleFormat: String) {
        self.placeholderTitle = placeholderTitle
        self.secureTitle = secureTitle
        self.titleFormat = titleFormat
    }

    var title: String {
        if isSecure { return secureTitle }
        guard hasSentence else { return placeholderTitle }
        return String(format: titleFormat, LastSentenceState.preview(text))
    }

    var isClickable: Bool { !isSecure && LastSentenceRow.isClickable(latestText: text) }
    /// The clipboard payload: the sentence itself, or nil when the row is not clickable.
    var copyPayload: String? { isClickable ? LastSentenceRow.textToCopy(latestText: text) : nil }

    /// Line breaks and runs of blanks become one space; at most 24 characters, then an ellipsis.
    static func preview(_ text: String) -> String {
        let flat = text.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        return flat.count > previewLength ? String(flat.prefix(previewLength)) + "…" : flat
    }

    mutating func record(text: String) {
        self.text = text
        isSecure = false
        hasSentence = true
    }

    /// The sentence was not sent because the focus is a password field: the row hides it and cannot copy it.
    /// `text` stays (the 「最近結果」 window still reads it); only the menu row is locked.
    mutating func recordSecure() {
        isSecure = true
        hasSentence = true
    }

    mutating func clear() {
        text = ""
        isSecure = false
        hasSentence = false
    }

    func displayTitle(copied: Bool, copiedTitle: String) -> String { copied ? copiedTitle : title }
}

/// 「取消本次輸入」 is only shown while there is something to cancel.
enum CancelRow {
    static func isHidden(isRecording: Bool, isTranscribing: Bool, hasPendingPaste: Bool) -> Bool {
        !(isRecording || isTranscribing || hasPendingPaste)
    }
}

/// 「開始錄音（右 ⌥）」 / 「停止錄音（右 ⌥）」. The caller passes the localized format strings.
enum ToggleRow {
    static func title(isRecording: Bool, hotkey: String, start: String, stop: String) -> String {
        String(format: isRecording ? stop : start, hotkey)
    }
}

/// One row of the status-bar menu. `separator` may repeat; every other entry appears once.
enum MenuEntry: Equatable {
    case separator
    case status, lastSentence, toggle, cancel, retry
    case modeClean, modeAI, modeRaw, speak, translate
    case settings, troubleshooting, quit
    // 設定 submenu
    case providers, vocabulary, hotkeys, autoPaste
    // 疑難排解 submenu
    case version, latestResult, testEngine, accessibility, clearData, reload
}

/// Order of the status-bar menu, top to bottom; `main.swift` builds the real NSMenu by walking these lists.
enum MenuLayout {
    static let topLevel: [MenuEntry] = [
        .status, .lastSentence, .separator,
        .toggle, .cancel, .retry, .separator,
        .modeClean, .modeAI, .modeRaw, .speak, .translate, .separator,
        .settings, .troubleshooting, .separator,
        .quit,
    ]
    static let settings: [MenuEntry] = [.providers, .vocabulary, .hotkeys, .separator, .autoPaste]
    static let troubleshooting: [MenuEntry] = [.version, .latestResult, .testEngine, .accessibility, .clearData, .separator, .reload]
}
