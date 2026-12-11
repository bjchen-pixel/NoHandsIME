import Cocoa

/// 「自訂（OpenAI 相容）…」 page: address, optional key, model, 測試／儲存／取消.
/// All decisions live in CustomPolish (tested); this only lays out fields and shows what the app returns.
/// It never shows or logs a stored key: the key field starts empty and only hints 「已存金鑰」.
final class CustomPolishWindowController: NSWindowController, NSWindowDelegate {
    /// (baseURL, model, key or nil to omit, done(ok, message))
    var onTest: ((String, String, String?, @escaping (Bool, String) -> Void) -> Void)?
    /// (baseURL, model, key action, done(ok, message)); on ok the app has already switched polish.
    var onSave: ((String, String, CustomPolish.KeyAction, @escaping (Bool, String) -> Void) -> Void)?

    private let urlField = NSTextField()
    private let keyField = NSSecureTextField()
    private let modelField = NSTextField()
    private let resultLabel = NSTextField(wrappingLabelWithString: "")
    private let testButton = NSButton(title: NSLocalizedString("測試", comment: ""), target: nil, action: nil)
    private let saveButton = NSButton(title: NSLocalizedString("儲存", comment: ""), target: nil, action: nil)
    private var cleared = false
    private let hasKey: Bool

    init(state: CustomPolish.State) {
        hasKey = state.hasKey
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 460, height: 340),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = NSLocalizedString("自訂（OpenAI 相容）", comment: "")
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self

        func caption(_ text: String, dim: Bool = false) -> NSTextField {
            let label = NSTextField(wrappingLabelWithString: text)
            label.font = dim ? .systemFont(ofSize: 11) : .boldSystemFont(ofSize: 13)
            if dim { label.textColor = .secondaryLabelColor }
            return label
        }
        urlField.placeholderString = "https://…/v1"
        urlField.stringValue = state.baseURL
        keyField.placeholderString = CustomPolish.keyPlaceholder(hasKey: hasKey, cleared: false)
        modelField.placeholderString = "gpt-4o-mini / llama3"
        modelField.stringValue = state.model
        resultLabel.font = .systemFont(ofSize: 12)
        let clear = NSButton(title: NSLocalizedString("清除金鑰", comment: ""), target: self, action: #selector(clearKey))
        testButton.target = self; testButton.action = #selector(testClicked)
        saveButton.target = self; saveButton.action = #selector(saveClicked)
        saveButton.keyEquivalent = "\r"
        let cancel = NSButton(title: NSLocalizedString("取消", comment: ""), target: self, action: #selector(cancelClicked))
        cancel.keyEquivalent = "\u{1b}"

        let keyRow = NSStackView(views: [keyField, clear])
        keyRow.orientation = .horizontal
        keyRow.spacing = 8
        let buttons = NSStackView(views: [NSView(), testButton, cancel, saveButton])
        buttons.orientation = .horizontal
        buttons.spacing = 8
        let root = NSStackView(views: [
            caption(NSLocalizedString("網址", comment: "")), urlField, caption(CustomPolish.urlNote, dim: true),
            caption(NSLocalizedString("金鑰（可留空）", comment: "")), keyRow,
            caption(NSLocalizedString("模型", comment: "")), modelField,
            resultLabel, caption(CustomPolish.privacyNote, dim: true), buttons])
        root.orientation = .vertical
        root.alignment = .leading
        root.spacing = 6
        root.translatesAutoresizingMaskIntoConstraints = false
        let content = window.contentView!
        content.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 20),
            root.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -20),
            root.topAnchor.constraint(equalTo: content.topAnchor, constant: 20),
            root.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -20),
            content.widthAnchor.constraint(equalToConstant: 460)])
        for view in [urlField, modelField, keyRow, buttons, resultLabel] as [NSView] {
            view.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
        }
        window.center()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) unsupported") }

    func display() {
        showWindow(nil)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc private func clearKey() {
        keyField.stringValue = ""
        cleared = true
        keyField.placeholderString = CustomPolish.keyPlaceholder(hasKey: hasKey, cleared: true)
    }

    @objc private func testClicked() {
        testButton.isEnabled = false
        testButton.title = CustomPolish.testingText
        resultLabel.stringValue = ""
        resultLabel.textColor = .labelColor
        let key = CustomPolish.testKey(typed: keyField.stringValue, cleared: cleared)
        onTest?(urlField.stringValue, modelField.stringValue, key) { [weak self] ok, message in
            guard let self = self else { return }
            self.testButton.isEnabled = true
            self.testButton.title = NSLocalizedString("測試", comment: "")
            self.resultLabel.stringValue = CustomPolish.resultText(ok: ok, message: message)
            self.resultLabel.textColor = ok ? .systemGreen : .systemRed
        }
    }

    @objc private func saveClicked() {
        saveButton.isEnabled = false
        let action = CustomPolish.keyAction(typed: keyField.stringValue, cleared: cleared)
        onSave?(urlField.stringValue, modelField.stringValue, action) { [weak self] ok, message in
            guard let self = self else { return }
            self.saveButton.isEnabled = true
            if ok {
                self.keyField.stringValue = ""
                self.close()
            } else {
                self.resultLabel.stringValue = CustomPolish.resultText(ok: false, message: message)
                self.resultLabel.textColor = .systemRed
            }
        }
    }

    @objc private func cancelClicked() {
        keyField.stringValue = ""
        close()
    }
}
