import Cocoa

/// Local-model page (Ollama, LM Studio): detection status, model dropdown, 重新偵測, 測試／取消／儲存.
/// All decisions live in LocalPolish (tested); this only lays out the controls and shows what the app returns.
final class LocalPolishWindowController: NSWindowController, NSWindowDelegate {
    let vendor: String
    /// Runs detection in the background; done(nil-safe Detection) on the main thread.
    var onDetect: ((@escaping (LocalPolish.Detection) -> Void) -> Void)?
    /// (model, done(ok, message))
    var onTest: ((String, @escaping (Bool, String) -> Void) -> Void)?
    /// (model, done(ok, message)); on ok the app has already switched polish to this vendor.
    var onSave: ((String, @escaping (Bool, String) -> Void) -> Void)?

    private let statusLabel = NSTextField(wrappingLabelWithString: LocalPolish.detectingText)
    private let popup = NSPopUpButton(frame: .zero, pullsDown: false)
    private let redetect = NSButton(title: LocalPolish.redetectButton, target: nil, action: nil)
    private let resultLabel = NSTextField(wrappingLabelWithString: "")
    private let testButton = NSButton(title: NSLocalizedString("測試", comment: ""), target: nil, action: nil)
    private let saveButton = NSButton(title: NSLocalizedString("儲存", comment: ""), target: nil, action: nil)
    private var modelIDs: [String] = []
    private var saved: String
    private var detectionGeneration = 0
    private var testing = false
    private var saving = false

    init(vendor: String, savedModel: String) {
        self.vendor = vendor
        saved = savedModel
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 460, height: 260),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = LocalPolish.pageTitle(vendor: vendor)
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self

        func caption(_ text: String, dim: Bool = false) -> NSTextField {
            let label = NSTextField(wrappingLabelWithString: text)
            label.font = dim ? .systemFont(ofSize: 11) : .boldSystemFont(ofSize: 13)
            if dim { label.textColor = .secondaryLabelColor }
            return label
        }
        statusLabel.font = .systemFont(ofSize: 12)
        resultLabel.font = .systemFont(ofSize: 12)
        popup.target = self; popup.action = #selector(selectionChanged)
        redetect.target = self; redetect.action = #selector(redetectClicked)
        testButton.target = self; testButton.action = #selector(testClicked)
        saveButton.target = self; saveButton.action = #selector(saveClicked)
        saveButton.keyEquivalent = "\r"
        let cancel = NSButton(title: NSLocalizedString("取消", comment: ""), target: self, action: #selector(cancelClicked))
        cancel.keyEquivalent = "\u{1b}"

        let modelRow = NSStackView(views: [popup, redetect])
        modelRow.orientation = .horizontal
        modelRow.spacing = 8
        let buttons = NSStackView(views: [NSView(), testButton, cancel, saveButton])
        buttons.orientation = .horizontal
        buttons.spacing = 8
        let root = NSStackView(views: [
            statusLabel, caption(NSLocalizedString("模型", comment: "")), modelRow, resultLabel,
            caption(LocalPolish.privacyNote, dim: true), buttons])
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
        for view in [statusLabel, modelRow, buttons, resultLabel] as [NSView] {
            view.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
        }
        popup.setContentHuggingPriority(.defaultLow, for: .horizontal)
        showDetection(nil)
        window.center()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) unsupported") }

    func display() {
        showWindow(nil)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        detect()
    }

    /// Detection runs in the background; a newer run wins over an older one still in flight.
    private func detect() {
        detectionGeneration += 1
        let generation = detectionGeneration
        showDetection(nil)
        onDetect? { [weak self] detection in
            guard let self = self, generation == self.detectionGeneration else { return }
            self.saved = detection.saved
            self.showDetection(detection)
        }
    }

    private func showDetection(_ detection: LocalPolish.Detection?) {
        statusLabel.stringValue = LocalPolish.statusText(vendor: vendor, detection: detection)
        redetect.isEnabled = detection != nil
        popup.removeAllItems()
        modelIDs = []
        if let detection = detection {
            let shown = LocalPolish.modelItems(models: detection.models, saved: saved)
            modelIDs = shown.items.map { $0.id }
            popup.addItems(withTitles: shown.items.map { $0.label })
            if let index = shown.selected { popup.selectItem(at: index) }
        }
        popup.isEnabled = !modelIDs.isEmpty
        updateButtons()
    }

    private var selectedModel: String? {
        let index = popup.indexOfSelectedItem
        return index >= 0 && index < modelIDs.count ? modelIDs[index] : nil
    }

    private func updateButtons() {
        let ready = LocalPolish.canSubmit(model: selectedModel)
        testButton.isEnabled = LocalPolish.canTest(model: selectedModel, testing: testing)
        saveButton.isEnabled = ready && !saving
    }

    @objc private func selectionChanged() { updateButtons() }
    @objc private func redetectClicked() { detect() }

    @objc private func testClicked() {
        guard let model = selectedModel else { return }
        testing = true
        updateButtons()
        testButton.title = CustomPolish.testingText
        resultLabel.stringValue = ""
        resultLabel.textColor = .labelColor
        onTest?(model) { [weak self] ok, message in
            guard let self = self else { return }
            self.testing = false
            self.testButton.title = NSLocalizedString("測試", comment: "")
            self.updateButtons()
            self.resultLabel.stringValue = CustomPolish.resultText(ok: ok, message: message)
            self.resultLabel.textColor = ok ? .systemGreen : .systemRed
        }
    }

    @objc private func saveClicked() {
        guard let model = selectedModel else { return }
        saving = true
        updateButtons()
        onSave?(model) { [weak self] ok, message in
            guard let self = self else { return }
            self.saving = false
            self.updateButtons()
            if ok {
                self.close()
            } else {
                self.resultLabel.stringValue = CustomPolish.resultText(ok: false, message: message)
                self.resultLabel.textColor = .systemRed
            }
        }
    }

    @objc private func cancelClicked() { close() }
}
