import Cocoa

/// What the window knows about one vendor's key. Never holds the key itself.
struct ProviderKeyInfo {
    var present = false
    var fromEnv = false
    /// nil = not verified in this run; true = usable; false = rejected.
    var verified: Bool?

    /// Spec §2: 尚未設定／尚未驗證／可以使用／被拒絕.
    var statusText: String {
        guard present else { return NSLocalizedString("尚未設定", comment: "") }
        switch verified {
        case true?: return NSLocalizedString("可以使用 ✓", comment: "")
        case false?: return NSLocalizedString("被拒絕，請到後台重新產生", comment: "")
        case nil: return NSLocalizedString("尚未驗證", comment: "")
        }
    }
}

/// 「服務與金鑰…」 (docs/v2/PROVIDERS-SPEC.md). Choices apply immediately; keys are entered in a
/// separate secure dialog owned by the app delegate, so this window never sees key text.
final class ProvidersWindowController: NSWindowController, NSWindowDelegate {
    /// The vendor rows this window was built with (from the server's /health, or the fixed fallback).
    let options: ProviderOptions

    var onSelectASR: ((String) -> Void)?
    var onSelectPolish: ((String) -> Void)?
    var onSetKey: ((String) -> Void)?
    /// 「設定…」 beside the custom radio.
    var onOpenCustom: (() -> Void)?
    /// 「選模型…」 beside a local (Ollama, LM Studio) radio; the argument is the vendor id.
    var onOpenLocal: ((String) -> Void)?

    private let asrGroq = NSButton(radioButtonWithTitle: NSLocalizedString("Groq（雲端，較準）", comment: ""), target: nil, action: nil)
    private let asrLocal = NSButton(radioButtonWithTitle: NSLocalizedString("本機（不送雲端）", comment: ""), target: nil, action: nil)
    private var polishButtons: [(option: PolishOption, button: NSButton)] = []
    private let asrWarning = NSTextField(labelWithString: "")
    private let polishWarning = NSTextField(labelWithString: "")
    /// Grey text beside the custom radio: the saved model, or 「尚未設定」.
    private let customSide = NSTextField(labelWithString: "")
    /// Grey text beside each local radio: the chosen model, or 「尚未選模型」.
    private var localSides: [String: NSTextField] = [:]
    private var statusLabels: [String: NSTextField] = [:]
    private var keyButtons: [String: NSButton] = [:]
    private var envNotes: [String: NSTextField] = [:]

    private(set) var asr = "groq"
    private(set) var polish = "groq"
    private(set) var keys: [String: ProviderKeyInfo] = [:]
    private(set) var custom = CustomPolish.State(baseURL: "", model: "", hasKey: false)
    private(set) var locals: [String: LocalPolish.State] = [:]

    init(options: ProviderOptions = .fallback) {
        self.options = options
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 480, height: 400),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = NSLocalizedString("服務與金鑰", comment: "")
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.delegate = self

        let root = NSStackView()
        root.orientation = .vertical
        root.alignment = .leading
        root.spacing = 8
        root.translatesAutoresizingMaskIntoConstraints = false
        let content = window.contentView!
        content.addSubview(root)
        NSLayoutConstraint.activate([
            root.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 20),
            root.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -20),
            root.topAnchor.constraint(equalTo: content.topAnchor, constant: 20),
            root.bottomAnchor.constraint(lessThanOrEqualTo: content.bottomAnchor, constant: -20)
        ])

        func header(_ title: String) -> NSTextField {
            let label = NSTextField(labelWithString: title)
            label.font = .boldSystemFont(ofSize: 13)
            return label
        }
        func note(_ text: String) -> NSTextField {
            let label = NSTextField(wrappingLabelWithString: text)
            label.font = .systemFont(ofSize: 11)
            label.textColor = .secondaryLabelColor
            return label
        }
        func indented(_ views: [NSView]) -> NSStackView {
            let row = NSStackView(views: views)
            row.orientation = .horizontal
            row.spacing = 10
            row.edgeInsets = NSEdgeInsets(top: 0, left: 16, bottom: 0, right: 0)
            return row
        }

        polishButtons = options.polish.map { ($0, NSButton(radioButtonWithTitle: $0.label, target: nil, action: nil)) }
        var radios = [(asrGroq, #selector(asrChanged(_:))), (asrLocal, #selector(asrChanged(_:)))]
        radios += polishButtons.map { ($0.button, #selector(polishChanged(_:))) }
        for (button, action) in radios {
            button.target = self
            button.action = action
        }
        for warning in [asrWarning, polishWarning] {
            warning.textColor = .systemOrange
            warning.font = .systemFont(ofSize: 12)
        }
        customSide.textColor = .secondaryLabelColor
        customSide.font = .systemFont(ofSize: 12)
        let customSettings = NSButton(title: NSLocalizedString("設定…", comment: ""), target: self, action: #selector(openCustomClicked))
        customSettings.controlSize = .small
        customSettings.bezelStyle = .rounded

        root.addArrangedSubview(header(NSLocalizedString("語音辨識", comment: "")))
        root.addArrangedSubview(indented([asrGroq, asrWarning]))
        root.addArrangedSubview(indented([asrLocal]))
        root.setCustomSpacing(16, after: root.arrangedSubviews.last!)

        root.addArrangedSubview(header(NSLocalizedString("AI 整理用哪一家", comment: "")))
        root.addArrangedSubview(note(NSLocalizedString("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。", comment: "")))
        for (index, entry) in polishButtons.enumerated() {
            if entry.option.id == "custom" {
                root.addArrangedSubview(indented([entry.button, customSide, customSettings]))
            } else if LocalPolish.isLocal(entry.option.id) {
                let side = NSTextField(labelWithString: "")
                side.textColor = .secondaryLabelColor
                side.font = .systemFont(ofSize: 12)
                localSides[entry.option.id] = side
                let pick = NSButton(title: LocalPolish.pickButton, target: self, action: #selector(openLocalClicked(_:)))
                pick.controlSize = .small
                pick.bezelStyle = .rounded
                pick.identifier = NSUserInterfaceItemIdentifier(entry.option.id)
                root.addArrangedSubview(indented([entry.button, side, pick]))
            } else {
                root.addArrangedSubview(indented(index == 0 ? [entry.button, polishWarning] : [entry.button]))
            }
        }
        root.setCustomSpacing(16, after: root.arrangedSubviews.last!)

        root.addArrangedSubview(header(NSLocalizedString("金鑰", comment: "")))
        root.addArrangedSubview(note(NSLocalizedString("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。只存在這台電腦（~/.config/whispertyper/，權限 600），不會顯示或寫進紀錄。", comment: "")))
        for vendor in options.keys {
            let name = NSTextField(labelWithString: vendor.label)
            name.widthAnchor.constraint(equalToConstant: 80).isActive = true
            let status = NSTextField(labelWithString: NSLocalizedString("尚未設定", comment: ""))
            status.widthAnchor.constraint(equalToConstant: 200).isActive = true
            let button = NSButton(title: NSLocalizedString("設定…", comment: ""), target: self, action: #selector(setKeyClicked(_:)))
            button.identifier = NSUserInterfaceItemIdentifier(vendor.id)
            button.setAccessibilityLabel(String(format: NSLocalizedString("設定 %@ 金鑰", comment: ""), vendor.label))
            statusLabels[vendor.id] = status
            keyButtons[vendor.id] = button
            root.addArrangedSubview(indented([name, status, button]))
            let env = note("")
            env.isHidden = true
            envNotes[vendor.id] = env
            root.addArrangedSubview(indented([env]))
        }

        let close = NSButton(title: NSLocalizedString("關閉", comment: ""), target: self, action: #selector(closeClicked))
        close.keyEquivalent = "\r"
        let bottom = NSStackView(views: [NSView(), close])
        bottom.orientation = .horizontal
        root.addArrangedSubview(bottom)
        bottom.widthAnchor.constraint(equalTo: root.widthAnchor).isActive = true
        window.center()
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) unsupported") }

    func display() {
        showWindow(nil)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    /// Re-render from the app's current knowledge (health response + verification results).
    func update(asr: String, polish: String, keys: [String: ProviderKeyInfo], custom: CustomPolish.State? = nil,
                locals: [String: LocalPolish.State]? = nil) {
        if let custom = custom { self.custom = custom }
        if let locals = locals { self.locals = locals }
        for (vendor, side) in localSides {
            let state = self.locals[vendor] ?? LocalPolish.State(configured: false, model: "")
            side.stringValue = LocalPolish.sideText(configured: state.configured, model: state.model)
        }
        customSide.stringValue = CustomPolish.sideText(configured: self.custom.configured, model: self.custom.model)
        self.asr = asr
        self.polish = polish
        self.keys = keys
        asrGroq.state = asr == "groq" ? .on : .off
        asrLocal.state = asr == "local" ? .on : .off
        let groq = keys["groq"] ?? ProviderKeyInfo()
        asrWarning.stringValue = groq.present ? "" : NSLocalizedString("⚠ 尚未設定金鑰，會改用本機辨識", comment: "")
        for (index, entry) in polishButtons.enumerated() {
            let present = (keys[entry.option.id] ?? ProviderKeyInfo()).present
            entry.button.state = polish == entry.option.id ? .on : .off
            if entry.option.id == "custom" || LocalPolish.isLocal(entry.option.id) {
                continue  // its side text is the saved model, not a key warning
            }
            if index == 0 {
                polishWarning.stringValue = entry.option.sideWarning(keyPresent: present)
            } else {
                entry.button.title = entry.option.rowTitle(keyPresent: present)
            }
        }
        for vendor in options.keys {
            let info = keys[vendor.id] ?? ProviderKeyInfo()
            statusLabels[vendor.id]?.stringValue = info.statusText
            statusLabels[vendor.id]?.textColor = info.verified == false ? .systemRed : .labelColor
            keyButtons[vendor.id]?.title = info.present ? NSLocalizedString("更換…", comment: "") : NSLocalizedString("設定…", comment: "")
            envNotes[vendor.id]?.isHidden = !info.fromEnv
            envNotes[vendor.id]?.stringValue = String(format: NSLocalizedString("目前使用環境變數的 %@ 金鑰，在這裡更換不會生效。", comment: ""), vendor.label)
        }
    }

    @objc private func asrChanged(_ sender: NSButton) {
        let wanted = sender === asrLocal ? "local" : "groq"
        guard wanted != asr else { return }
        onSelectASR?(wanted)
    }

    @objc private func polishChanged(_ sender: NSButton) {
        guard let wanted = polishButtons.first(where: { $0.button === sender })?.option.id else { return }
        guard wanted != polish else { return }
        onSelectPolish?(wanted)
    }

    @objc private func setKeyClicked(_ sender: NSButton) {
        guard let id = sender.identifier?.rawValue else { return }
        onSetKey?(id)
    }

    @objc private func openCustomClicked() { onOpenCustom?() }

    @objc private func openLocalClicked(_ sender: NSButton) {
        if let vendor = sender.identifier?.rawValue { onOpenLocal?(vendor) }
    }

    @objc private func closeClicked() { close() }
}
