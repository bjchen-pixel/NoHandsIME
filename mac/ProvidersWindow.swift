import Cocoa

/// What the window knows about one vendor's key. Never holds the key itself.
struct ProviderKeyInfo {
    var present = false
    var fromEnv = false
    /// nil = not verified in this run; true = usable; false = rejected.
    var verified: Bool?

    /// Spec §2: 尚未設定／尚未驗證／可以使用／被拒絕.
    var statusText: String {
        guard present else { return "尚未設定" }
        switch verified {
        case true?: return "可以使用 ✓"
        case false?: return "被拒絕，請到後台重新產生"
        case nil: return "尚未驗證"
        }
    }
}

struct ProviderVendor {
    let id: String
    let label: String
}

/// 「服務與金鑰…」 (docs/v2/PROVIDERS-SPEC.md). Choices apply immediately; keys are entered in a
/// separate secure dialog owned by the app delegate, so this window never sees key text.
final class ProvidersWindowController: NSWindowController, NSWindowDelegate {
    static let keyVendors = [ProviderVendor(id: "groq", label: "Groq"),
                             ProviderVendor(id: "deepseek", label: "DeepSeek")]

    var onSelectASR: ((String) -> Void)?
    var onSelectPolish: ((String) -> Void)?
    var onSetKey: ((String) -> Void)?

    private let asrGroq = NSButton(radioButtonWithTitle: "Groq（雲端，較準）", target: nil, action: nil)
    private let asrLocal = NSButton(radioButtonWithTitle: "本機（不送雲端）", target: nil, action: nil)
    private let polishGroq = NSButton(radioButtonWithTitle: "Groq Qwen", target: nil, action: nil)
    private let polishDeepSeek = NSButton(radioButtonWithTitle: "DeepSeek", target: nil, action: nil)
    private let asrWarning = NSTextField(labelWithString: "")
    private let polishWarning = NSTextField(labelWithString: "")
    private var statusLabels: [String: NSTextField] = [:]
    private var keyButtons: [String: NSButton] = [:]
    private var envNotes: [String: NSTextField] = [:]

    private(set) var asr = "groq"
    private(set) var polish = "groq"
    private(set) var keys: [String: ProviderKeyInfo] = [:]

    init() {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 480, height: 400),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.title = "服務與金鑰"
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

        for (button, action) in [(asrGroq, #selector(asrChanged(_:))), (asrLocal, #selector(asrChanged(_:))),
                                 (polishGroq, #selector(polishChanged(_:))), (polishDeepSeek, #selector(polishChanged(_:)))] {
            button.target = self
            button.action = action
        }
        for warning in [asrWarning, polishWarning] {
            warning.textColor = .systemOrange
            warning.font = .systemFont(ofSize: 12)
        }

        root.addArrangedSubview(header("語音辨識"))
        root.addArrangedSubview(indented([asrGroq, asrWarning]))
        root.addArrangedSubview(indented([asrLocal]))
        root.setCustomSpacing(16, after: root.arrangedSubviews.last!)

        root.addArrangedSubview(header("AI 整理用哪一家"))
        root.addArrangedSubview(note("只在潤飾模式選「AI 整理」時使用；要不要用 AI 仍由選單的潤飾模式決定。"))
        root.addArrangedSubview(indented([polishGroq, polishWarning]))
        root.addArrangedSubview(indented([polishDeepSeek]))
        root.setCustomSpacing(16, after: root.arrangedSubviews.last!)

        root.addArrangedSubview(header("金鑰"))
        root.addArrangedSubview(note("金鑰依廠商存放：Groq 一把同時給辨識與 AI 整理用。只存在這台電腦（~/.config/whispertyper/，權限 600），不會顯示或寫進紀錄。"))
        for vendor in Self.keyVendors {
            let name = NSTextField(labelWithString: vendor.label)
            name.widthAnchor.constraint(equalToConstant: 80).isActive = true
            let status = NSTextField(labelWithString: "尚未設定")
            status.widthAnchor.constraint(equalToConstant: 200).isActive = true
            let button = NSButton(title: "設定…", target: self, action: #selector(setKeyClicked(_:)))
            button.identifier = NSUserInterfaceItemIdentifier(vendor.id)
            button.setAccessibilityLabel("設定 \(vendor.label) 金鑰")
            statusLabels[vendor.id] = status
            keyButtons[vendor.id] = button
            root.addArrangedSubview(indented([name, status, button]))
            let env = note("")
            env.isHidden = true
            envNotes[vendor.id] = env
            root.addArrangedSubview(indented([env]))
        }

        let close = NSButton(title: "關閉", target: self, action: #selector(closeClicked))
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
    func update(asr: String, polish: String, keys: [String: ProviderKeyInfo]) {
        self.asr = asr
        self.polish = polish
        self.keys = keys
        asrGroq.state = asr == "groq" ? .on : .off
        asrLocal.state = asr == "local" ? .on : .off
        polishGroq.state = polish == "groq" ? .on : .off
        polishDeepSeek.state = polish == "deepseek" ? .on : .off
        let groq = keys["groq"] ?? ProviderKeyInfo()
        let deepseek = keys["deepseek"] ?? ProviderKeyInfo()
        asrWarning.stringValue = groq.present ? "" : "⚠ 尚未設定金鑰，會改用本機辨識"
        polishWarning.stringValue = groq.present ? "" : "⚠ 尚未設定金鑰"
        polishDeepSeek.title = "DeepSeek" + (deepseek.present ? "" : "　⚠ 尚未設定金鑰")
        for vendor in Self.keyVendors {
            let info = keys[vendor.id] ?? ProviderKeyInfo()
            statusLabels[vendor.id]?.stringValue = info.statusText
            statusLabels[vendor.id]?.textColor = info.verified == false ? .systemRed : .labelColor
            keyButtons[vendor.id]?.title = info.present ? "更換…" : "設定…"
            envNotes[vendor.id]?.isHidden = !info.fromEnv
            envNotes[vendor.id]?.stringValue = "目前使用環境變數的 \(vendor.label) 金鑰，在這裡更換不會生效。"
        }
    }

    @objc private func asrChanged(_ sender: NSButton) {
        let wanted = sender === asrLocal ? "local" : "groq"
        guard wanted != asr else { return }
        onSelectASR?(wanted)
    }

    @objc private func polishChanged(_ sender: NSButton) {
        let wanted = sender === polishDeepSeek ? "deepseek" : "groq"
        guard wanted != polish else { return }
        onSelectPolish?(wanted)
    }

    @objc private func setKeyClicked(_ sender: NSButton) {
        guard let id = sender.identifier?.rawValue else { return }
        onSetKey?(id)
    }

    @objc private func closeClicked() { close() }
}
