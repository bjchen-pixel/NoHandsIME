import Cocoa

private final class FallbackResultPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

/// A result is immediately usable even when the destination cannot be verified.
/// Showing or clicking Copy must not take keyboard focus from the user's app.
final class FallbackResultWindowController: NSWindowController {
    private let status = NSTextField(wrappingLabelWithString: "")
    private let reason = NSTextField(wrappingLabelWithString: "")
    private let transcript = NSTextView(frame: NSRect(x: 0, y: 0, width: 500, height: 180))
    var onCopy: ((String) -> Bool)?

    init() {
        let panel = FallbackResultPanel(
            contentRect: NSRect(x: 0, y: 0, width: 560, height: 370),
            styleMask: [.titled, .closable, .resizable, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.title = NSLocalizedString("辨識文字", comment: "")
        panel.minSize = NSSize(width: 440, height: 320)
        panel.level = .floating
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        super.init(window: panel)

        let content = NSStackView()
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 12
        content.translatesAutoresizingMaskIntoConstraints = false
        panel.contentView!.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: panel.contentView!.leadingAnchor, constant: 20),
            content.trailingAnchor.constraint(equalTo: panel.contentView!.trailingAnchor, constant: -20),
            content.topAnchor.constraint(equalTo: panel.contentView!.topAnchor, constant: 18),
            content.bottomAnchor.constraint(equalTo: panel.contentView!.bottomAnchor, constant: -18)
        ])

        status.font = .systemFont(ofSize: 15, weight: .semibold)
        status.textColor = .labelColor
        content.addArrangedSubview(status)
        status.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        reason.textColor = .secondaryLabelColor
        reason.font = .systemFont(ofSize: 12)
        content.addArrangedSubview(reason)
        reason.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        transcript.isEditable = false
        transcript.isSelectable = true
        transcript.isRichText = false
        transcript.font = .systemFont(ofSize: 15)
        transcript.textColor = .textColor
        transcript.backgroundColor = .textBackgroundColor
        transcript.textContainerInset = NSSize(width: 12, height: 12)
        transcript.autoresizingMask = [.width]
        transcript.textContainer?.widthTracksTextView = true
        transcript.setAccessibilityLabel(NSLocalizedString("辨識文字內容", comment: ""))

        let scroll = NSScrollView()
        scroll.borderType = .bezelBorder
        scroll.hasVerticalScroller = true
        scroll.documentView = transcript
        content.addArrangedSubview(scroll)
        scroll.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 120).isActive = true

        let copy = NSButton(title: NSLocalizedString("複製文字", comment: ""), target: self, action: #selector(copyTranscript))
        copy.bezelColor = .controlAccentColor
        copy.refusesFirstResponder = true
        let close = NSButton(title: NSLocalizedString("關閉", comment: ""), target: self, action: #selector(closePanel))
        close.refusesFirstResponder = true
        let spacer = NSView()
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)

        let actions = NSStackView(views: [copy, close, spacer])
        actions.orientation = .horizontal
        actions.spacing = 12
        content.addArrangedSubview(actions)
        actions.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        let note = NSTextField(wrappingLabelWithString: NSLocalizedString("點回要輸入的位置，按 ⌘V 即可貼上。關閉視窗不會清除剪貼簿。", comment: ""))
        note.font = .systemFont(ofSize: 12)
        note.textColor = .secondaryLabelColor
        content.addArrangedSubview(note)
        note.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) is unsupported") }

    func display(text: String, reason: String, copied: Bool) {
        transcript.string = text
        transcript.scrollToBeginningOfDocument(nil)
        self.reason.stringValue = NSLocalizedString("未自動輸入：", comment: "") + reason
        updateCopyStatus(copied)
        if window?.isVisible != true, let frame = NSScreen.main?.visibleFrame, let window = window {
            window.setFrameOrigin(NSPoint(x: frame.midX - window.frame.width / 2, y: frame.minY + 110))
        }
        window?.orderFrontRegardless()
    }

    private func updateCopyStatus(_ copied: Bool) {
        status.stringValue = copied ? NSLocalizedString("已複製到剪貼簿，可直接貼上", comment: "") : NSLocalizedString("文字已保留，未能複製；請按「複製文字」重試", comment: "")
    }

    func clear() {
        transcript.string = ""
        reason.stringValue = ""
        close()
    }

    @objc private func copyTranscript() { updateCopyStatus(onCopy?(transcript.string) ?? false) }
    @objc private func closePanel() { close() }
}

final class ResultWindowController: NSWindowController {
    private let rawView = NSTextView()
    private let resultView = NSTextView()
    private let summary = NSTextField(wrappingLabelWithString: "")
    var onCopy: ((String) -> Void)?
    var onPaste: ((String) -> Void)?
    var onRetry: (() -> Void)?

    init() {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 660, height: 600),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        window.title = NSLocalizedString("最近結果", comment: "")
        window.minSize = NSSize(width: 540, height: 460)
        window.isReleasedWhenClosed = false
        super.init(window: window)

        let content = NSStackView()
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 12
        content.translatesAutoresizingMaskIntoConstraints = false
        let host = window.contentView!
        host.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: host.leadingAnchor, constant: 20),
            content.trailingAnchor.constraint(equalTo: host.trailingAnchor, constant: -20),
            content.topAnchor.constraint(equalTo: host.topAnchor, constant: 20),
            content.bottomAnchor.constraint(equalTo: host.bottomAnchor, constant: -20)
        ])

        summary.font = .systemFont(ofSize: 13)
        summary.textColor = .secondaryLabelColor
        content.addArrangedSubview(summary)
        summary.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        var firstScroll: NSScrollView?
        for (title, view, editable) in [(NSLocalizedString("辨識原文（保留供對照）", comment: ""), rawView, false), (NSLocalizedString("整理結果（可編輯）", comment: ""), resultView, true)] {
            let label = NSTextField(labelWithString: title)
            label.font = .systemFont(ofSize: 13, weight: .semibold)
            label.textColor = .labelColor
            content.addArrangedSubview(label)

            view.isEditable = editable
            view.allowsUndo = editable
            view.isSelectable = true
            view.isRichText = false
            view.font = .systemFont(ofSize: 15)
            view.textColor = .textColor
            view.backgroundColor = .textBackgroundColor
            view.textContainerInset = NSSize(width: 12, height: 12)
            view.autoresizingMask = [.width]
            view.textContainer?.widthTracksTextView = true
            view.setAccessibilityLabel(title)

            let scroll = NSScrollView()
            scroll.hasVerticalScroller = true
            scroll.borderType = .bezelBorder
            scroll.documentView = view
            content.addArrangedSubview(scroll)
            scroll.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true
            scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 110).isActive = true
            if let first = firstScroll {
                scroll.heightAnchor.constraint(equalTo: first.heightAnchor).isActive = true
            } else {
                firstScroll = scroll
            }
        }

        let copyRawBtn = NSButton(title: NSLocalizedString("複製原文", comment: ""), target: self, action: #selector(copyRaw))
        let copyResultBtn = NSButton(title: NSLocalizedString("複製結果", comment: ""), target: self, action: #selector(copyResult))
        let retryBtn = NSButton(title: NSLocalizedString("重試最後錄音", comment: ""), target: self, action: #selector(retry))
        let spacer = NSView()
        spacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let pasteBtn = NSButton(title: NSLocalizedString("貼到游標位置", comment: ""), target: self, action: #selector(pasteResult))
        pasteBtn.bezelColor = .controlAccentColor
        pasteBtn.keyEquivalent = "\r"
        pasteBtn.keyEquivalentModifierMask = [.command]

        let actions = NSStackView(views: [copyRawBtn, copyResultBtn, retryBtn, spacer, pasteBtn])
        actions.orientation = .horizontal
        actions.spacing = 12
        content.addArrangedSubview(actions)
        actions.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        let footnote = NSTextField(wrappingLabelWithString: NSLocalizedString("只保留本次開啟期間的最近結果。可直接修改整理結果後按 ⌘↩ 送出，或複製到剪貼簿。", comment: ""))
        footnote.font = .systemFont(ofSize: 12)
        footnote.textColor = .secondaryLabelColor
        content.addArrangedSubview(footnote)
        footnote.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true

        window.center()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) is unsupported") }

    func display(raw: String, result: String, detail: String) {
        rawView.string = raw
        resultView.string = result
        resultView.undoManager?.removeAllActions()
        summary.stringValue = detail
        showWindow(nil)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func copyRaw() { onCopy?(rawView.string) }
    @objc private func copyResult() { onCopy?(resultView.string) }
    @objc private func pasteResult() { onPaste?(resultView.string) }
    @objc private func retry() { onRetry?() }
}
