import Cocoa

final class ShortcutCaptureView: NSView {
    let label = NSTextField(wrappingLabelWithString: NSLocalizedString("按「錄製自訂快捷鍵」，再按想用的組合鍵或單一左右修飾鍵。", comment: ""))
    var onBinding: ((KeyBinding) -> Void)?
    var onFinish: (() -> Void)?
    private(set) var capturing = false
    private var pendingModifier: UInt16?
    private var multipleModifiers = false
    override var acceptsFirstResponder: Bool { true }
    override var wantsUpdateLayer: Bool { true }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.cornerRadius = 8
        label.font = .systemFont(ofSize: 13)
        label.textColor = .labelColor
        label.translatesAutoresizingMaskIntoConstraints = false
        addSubview(label)
        NSLayoutConstraint.activate([
            label.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 14),
            label.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -14),
            label.centerYAnchor.constraint(equalTo: centerYAnchor)
        ])
        setAccessibilityElement(true)
        setAccessibilityRole(.group)
        setAccessibilityLabel(NSLocalizedString("快捷鍵錄製區", comment: ""))
        needsDisplay = true
    }

    override func updateLayer() {
        layer?.backgroundColor = NSColor.controlBackgroundColor.cgColor
        layer?.borderWidth = capturing ? 2 : 1
        layer?.borderColor = (capturing ? NSColor.controlAccentColor : NSColor.separatorColor).cgColor
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) unsupported") }

    func begin() {
        capturing = true; pendingModifier = nil; multipleModifiers = false
        label.stringValue = NSLocalizedString("請按下快捷鍵… 按 Esc 取消。單獨修飾鍵請按下再放開。", comment: "")
        needsDisplay = true
        window?.makeFirstResponder(self)
    }

    func finish() {
        capturing = false; pendingModifier = nil; multipleModifiers = false
        needsDisplay = true
        onFinish?()
    }

    override func keyDown(with event: NSEvent) {
        guard capturing else { return }
        if event.keyCode == 53 { label.stringValue = NSLocalizedString("已取消錄製，原快捷鍵不變。", comment: ""); finish(); return }
        guard !event.isARepeat else { return }
        let keyName = KeyBinding.functionLabels[event.keyCode]
            ?? KeyBinding.physicalKeyLabels[event.keyCode]
            ?? event.charactersIgnoringModifiers?.uppercased()
            ?? String(format: NSLocalizedString("鍵碼 %d", comment: ""), Int(event.keyCode))
        accept(KeyBinding(
            keyCode: event.keyCode,
            modifiers: UInt64(event.modifierFlags.rawValue) & KeyBinding.standardModifierMask,
            keyLabel: keyName
        ))
    }

    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard capturing else { return super.performKeyEquivalent(with: event) }
        keyDown(with: event)
        return true
    }

    override func flagsChanged(with event: NSEvent) {
        guard capturing, let mask = KeyBinding.physicalModifierMasks[event.keyCode] else { return }
        if UInt64(event.modifierFlags.rawValue) & mask != 0 {
            if let pending = pendingModifier, pending != event.keyCode { multipleModifiers = true }
            else { pendingModifier = event.keyCode }
        } else if pendingModifier == event.keyCode {
            if multipleModifiers {
                label.stringValue = NSLocalizedString("多個修飾鍵請搭配一般鍵，例如 Control＋Option＋Space；也可重新錄製單一修飾鍵。", comment: "")
                pendingModifier = nil; multipleModifiers = false
                return
            }
            accept(KeyBinding(keyCode: event.keyCode, modifiers: 0, keyLabel: KeyBinding.modifierLabels[event.keyCode] ?? NSLocalizedString("修飾鍵", comment: "")))
        }
    }

    private func accept(_ binding: KeyBinding) {
        guard binding.isValid else {
            label.stringValue = NSLocalizedString("請使用 F1–F20、單一修飾鍵，或包含 Control／Option／Command 的組合鍵。Esc 保留作取消。", comment: "")
            return
        }
        label.stringValue = String(format: NSLocalizedString("已錄製：%@（按「儲存設定」後生效）", comment: ""), binding.display)
        onBinding?(binding)
        finish()
    }
}

final class HotkeySettingsWindowController: NSWindowController, NSWindowDelegate {
    private let shortcuts = NSPopUpButton()
    private let modes = NSPopUpButton()
    private let selection = NSTextField(labelWithString: "")
    private let help = NSTextField(wrappingLabelWithString: "")
    private let captureView = ShortcutCaptureView(frame: .zero)
    // No trailing ellipsis: activates inline capture within this window rather than opening another view (HIG buttons.md).
    private let captureButton = NSButton(title: NSLocalizedString("錄製自訂快捷鍵", comment: ""), target: nil, action: nil)
    private let saveButton = NSButton(title: NSLocalizedString("儲存設定", comment: ""), target: nil, action: nil)
    private var customBinding: KeyBinding?
    private var selectedBinding = KeyBinding.defaultBinding
    var onSave: ((KeyBinding, ActivationMode) -> Bool)?
    var isCapturing: Bool { captureView.capturing && window?.isVisible == true }

    init() {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 560, height: 390),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        window.title = NSLocalizedString("快捷鍵與錄音方式", comment: "")
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self

        let root = NSStackView()
        root.orientation = .vertical
        root.alignment = .leading
        root.spacing = 14
        root.translatesAutoresizingMaskIntoConstraints = false
        let contentView = window.contentView!
        contentView.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: contentView.leadingAnchor, constant: 20),
            root.trailingAnchor.constraint(equalTo: contentView.trailingAnchor, constant: -20),
            root.topAnchor.constraint(equalTo: contentView.topAnchor, constant: 20),
            root.bottomAnchor.constraint(equalTo: contentView.bottomAnchor, constant: -20)
        ])

        func sectionHeader(_ title: String) -> NSTextField {
            let label = NSTextField(labelWithString: title)
            label.font = .systemFont(ofSize: 13, weight: .semibold)
            label.textColor = .labelColor
            return label
        }

        root.addArrangedSubview(sectionHeader(NSLocalizedString("啟動快捷鍵", comment: "")))

        shortcuts.target = self
        shortcuts.action = #selector(presetChanged)
        shortcuts.setAccessibilityLabel(NSLocalizedString("預設快捷鍵清單", comment: ""))
        shortcuts.setContentHuggingPriority(.defaultLow, for: .horizontal)

        captureButton.target = self
        captureButton.action = #selector(beginCapture)
        captureButton.controlSize = .regular

        let shortcutRow = NSStackView(views: [shortcuts, captureButton])
        shortcutRow.orientation = .horizontal
        shortcutRow.spacing = 12
        shortcutRow.alignment = .centerY
        root.addArrangedSubview(shortcutRow)
        shortcutRow.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true

        captureView.translatesAutoresizingMaskIntoConstraints = false
        root.addArrangedSubview(captureView)
        NSLayoutConstraint.activate([
            captureView.widthAnchor.constraint(equalTo: root.widthAnchor),
            captureView.heightAnchor.constraint(greaterThanOrEqualToConstant: 58)
        ])

        selection.font = .systemFont(ofSize: 13, weight: .medium)
        selection.textColor = .labelColor
        root.addArrangedSubview(selection)

        let divider = NSBox()
        divider.boxType = .separator
        root.addArrangedSubview(divider)
        divider.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true

        root.addArrangedSubview(sectionHeader(NSLocalizedString("錄音啟動方式", comment: "")))

        modes.addItems(withTitles: ActivationMode.allCases.map { $0.title })
        modes.target = self
        modes.action = #selector(modeChanged)
        modes.setAccessibilityLabel(NSLocalizedString("錄音啟動方式", comment: ""))
        root.addArrangedSubview(modes)
        modes.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true

        help.font = .systemFont(ofSize: 12)
        help.textColor = .secondaryLabelColor
        root.addArrangedSubview(help)
        help.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true

        let spacer = NSView()
        spacer.setContentHuggingPriority(.defaultLow, for: .vertical)
        root.addArrangedSubview(spacer)

        let cancelButton = NSButton(title: NSLocalizedString("取消", comment: ""), target: self, action: #selector(cancelSettings))
        cancelButton.keyEquivalent = "\u{1b}"
        saveButton.keyEquivalent = "\r"
        saveButton.target = self
        saveButton.action = #selector(saveSettings)

        let buttonSpacer = NSView()
        buttonSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let actionRow = NSStackView(views: [buttonSpacer, cancelButton, saveButton])
        actionRow.orientation = .horizontal
        actionRow.spacing = 12
        root.addArrangedSubview(actionRow)
        actionRow.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
        cancelButton.widthAnchor.constraint(greaterThanOrEqualToConstant: 84).isActive = true
        saveButton.widthAnchor.constraint(greaterThanOrEqualToConstant: 96).isActive = true

        captureView.onBinding = { [weak self] binding in
            self?.customBinding = KeyBinding.presets.contains(binding) ? nil : binding
            self?.selectedBinding = binding
            self?.reloadPresets()
            self?.updateHelp()
        }
        captureView.onFinish = { [weak self] in
            self?.saveButton.isEnabled = true
            self?.captureButton.title = NSLocalizedString("錄製自訂快捷鍵", comment: "")
        }
        window.center()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) unsupported") }

    func display(binding: KeyBinding, mode: ActivationMode) {
        captureView.finish()
        selectedBinding = binding
        captureView.label.stringValue = NSLocalizedString("按「錄製自訂快捷鍵」可設定其他組合；按「儲存設定」後生效。", comment: "")
        customBinding = KeyBinding.presets.contains(binding) ? nil : binding
        reloadPresets()
        modes.selectItem(at: ActivationMode.allCases.firstIndex(of: mode) ?? 0)
        updateHelp()
        showWindow(nil)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func reloadPresets() {
        shortcuts.removeAllItems()
        shortcuts.addItems(withTitles: KeyBinding.presets.map { $0.display })
        if let custom = customBinding { shortcuts.addItem(withTitle: NSLocalizedString("自訂：", comment: "") + custom.display) }
        shortcuts.selectItem(at: KeyBinding.presets.firstIndex(of: selectedBinding) ?? KeyBinding.presets.count)
    }

    private func updateHelp() {
        selection.stringValue = String(format: NSLocalizedString("目前選擇：%@", comment: ""), selectedBinding.display)
        let mode = ActivationMode.allCases[max(0, modes.indexOfSelectedItem)]
        help.stringValue = (mode == .toggle ? NSLocalizedString("按一下後會持續錄音，放開按鍵不會送出；下一次按下才停止並送出。", comment: "") : NSLocalizedString("按下開始錄音，放開同一按鍵就停止並送出。", comment: ""))
            + NSLocalizedString("\n按 Esc 可隨時取消本次輸入。部分鍵盤的 F 鍵需搭配 Fn；若與其他工具衝突請改選其他按鍵。", comment: "")
    }

    @objc private func presetChanged() {
        captureView.finish()
        let index = shortcuts.indexOfSelectedItem
        if KeyBinding.presets.indices.contains(index) { selectedBinding = KeyBinding.presets[index] }
        else if let custom = customBinding { selectedBinding = custom }
        captureView.label.stringValue = String(format: NSLocalizedString("已選取 %@（按「儲存設定」後生效）。", comment: ""), selectedBinding.display)
        updateHelp()
    }

    @objc private func modeChanged() { updateHelp() }
    @objc private func beginCapture() { saveButton.isEnabled = false; captureButton.title = NSLocalizedString("等待按鍵…", comment: ""); captureView.begin() }

    @objc private func saveSettings() {
        guard !isCapturing, selectedBinding.isValid else { return }
        if onSave?(selectedBinding, ActivationMode.allCases[max(0, modes.indexOfSelectedItem)]) == false { return }
        close()
    }

    @objc private func cancelSettings() { captureView.finish(); close() }
    func windowWillClose(_ notification: Notification) { captureView.finish() }
}
