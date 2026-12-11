import Cocoa
import AVFoundation
import ApplicationServices

/// Reports every edit of the Groq key field; the text itself is only ever sent to the local backend.
final class GroqKeyFieldObserver: NSObject, NSTextFieldDelegate {
    let onChange: (String) -> Void
    init(onChange: @escaping (String) -> Void) { self.onChange = onChange }
    func controlTextDidChange(_ notification: Notification) {
        guard let field = notification.object as? NSTextField else { return }
        onChange(field.stringValue)
    }
}

// MARK: - Floating HUD
class FloatingHUD: NSObject {
    static let shared = FloatingHUD()
    var window: NSWindow!
    var visualEffect: NSVisualEffectView!
    var iconView: NSImageView!
    var label: NSTextField!
    private var pendingHide: DispatchWorkItem?
    private let hudHeight: CGFloat = 42

    override init() {
        super.init()
        let width: CGFloat = 280
        let height: CGFloat = hudHeight

        window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: width, height: height),
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        window.isOpaque = false
        window.backgroundColor = .clear
        window.level = .floating
        window.ignoresMouseEvents = true
        window.collectionBehavior = [.canJoinAllSpaces, .stationary, .fullScreenAuxiliary]
        window.alphaValue = 0.0

        visualEffect = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: width, height: height))
        visualEffect.material = .hudWindow
        visualEffect.blendingMode = .behindWindow
        visualEffect.state = .active
        visualEffect.wantsLayer = true
        visualEffect.layer?.cornerRadius = height / 2
        visualEffect.layer?.masksToBounds = true
        visualEffect.layer?.borderWidth = 0.5

        iconView = NSImageView(frame: NSRect(x: 16, y: 12, width: 18, height: 18))
        iconView.imageScaling = .scaleProportionallyDown
        visualEffect.addSubview(iconView)

        label = NSTextField(frame: NSRect(x: 40, y: 11, width: width - 58, height: 20))
        label.isBezeled = false
        label.drawsBackground = false
        label.isEditable = false
        label.isSelectable = false
        label.textColor = .labelColor
        // Monospaced digits prevent horizontal jitter as 00:01 ticks during recording.
        label.font = NSFont.monospacedDigitSystemFont(ofSize: 13, weight: .medium)
        label.alignment = .left
        label.lineBreakMode = .byTruncatingTail
        label.stringValue = NSLocalizedString("準備就緒", comment: "")
        visualEffect.addSubview(label)

        window.contentView = visualEffect
        updateAppearanceColors()
        reposition()
    }

    private func resolveHUDStyle(_ rawText: String) -> (symbol: String, tint: NSColor, text: String) {
        let prefixes: [(String, String, NSColor)] = [
            ("🔴 ", "mic.fill", .systemRed),
            ("⚡ ", "ellipsis.circle", .secondaryLabelColor),
            ("⏳ ", "ellipsis.circle", .secondaryLabelColor),
            ("⚠️ ", "exclamationmark.triangle.fill", .systemOrange),
            ("✓ ", "checkmark.circle.fill", .systemGreen)
        ]
        for (prefix, symbol, color) in prefixes where rawText.hasPrefix(prefix) {
            return (symbol, color, String(rawText.dropFirst(prefix.count)))
        }
        if rawText.contains(NSLocalizedString("剪貼簿", comment: "")) || rawText.contains("⌘V") {
            return ("doc.on.clipboard", .labelColor, rawText)
        }
        return ("waveform", .secondaryLabelColor, rawText)
    }

    private func updateAppearanceColors() {
        let reduceTrans = NSWorkspace.shared.accessibilityDisplayShouldReduceTransparency
        visualEffect.material = reduceTrans ? .windowBackground : .hudWindow
        visualEffect.layer?.borderWidth = reduceTrans ? 1.0 : 0.5
        window.effectiveAppearance.performAsCurrentDrawingAppearance {
            visualEffect.layer?.borderColor = NSColor.separatorColor.cgColor
        }
    }

    func reposition() {
        if let screen = NSScreen.main {
            let screenFrame = screen.visibleFrame
            let x = screenFrame.midX - window.frame.width / 2
            let y = screenFrame.minY + 65
            window.setFrameOrigin(NSPoint(x: x, y: y))
        }
    }

    func show(text: String, autoHideAfter: TimeInterval? = nil) {
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.pendingHide?.cancel()
            let style = self.resolveHUDStyle(text)
            self.label.stringValue = style.text
            let cfg = NSImage.SymbolConfiguration(pointSize: 13, weight: .semibold)
            self.iconView.image = NSImage(systemSymbolName: style.symbol, accessibilityDescription: nil)?
                .withSymbolConfiguration(cfg)
            self.iconView.contentTintColor = style.tint

            let textWidth = ceil(self.label.intrinsicContentSize.width)
            // Keep a steady 268pt minimum width across recording -> transcribing -> delivered
            // so the HUD pill never twitches horizontally when pressing the hotkey to stop.
            let targetWidth = min(max(textWidth + 58, 268), 520)
            if abs(self.window.frame.width - targetWidth) > 1.5 {
                self.window.setContentSize(NSSize(width: targetWidth, height: self.hudHeight))
                self.visualEffect.frame = NSRect(x: 0, y: 0, width: targetWidth, height: self.hudHeight)
                self.label.frame = NSRect(x: 40, y: 11, width: targetWidth - 58, height: 20)
                self.reposition()
            }
            self.updateAppearanceColors()
            self.window.orderFrontRegardless()
            if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                self.window.alphaValue = 1.0
            } else {
                NSAnimationContext.runAnimationGroup { context in
                    context.duration = 0.15
                    self.window.animator().alphaValue = 1.0
                }
            }

            if let delay = autoHideAfter {
                let work = DispatchWorkItem { [weak self] in self?.hide() }
                self.pendingHide = work
                DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
            }
        }
    }

    func hide() {
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.pendingHide?.cancel()
            if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
                self.window.alphaValue = 0.0
                self.window.orderOut(nil)
            } else {
                NSAnimationContext.runAnimationGroup({ context in
                    context.duration = 0.25
                    self.window.animator().alphaValue = 0.0
                }, completionHandler: { [weak self] in
                    guard let self = self else { return }
                    if self.window.alphaValue == 0.0 {
                        self.window.orderOut(nil)
                    }
                })
            }
        }
    }
}

#if !(PIPELINE_TEST || HOTKEY_ADAPTER_TEST)
private let kAppLogURL = ProjectPaths.preparePersistentLog(named: "app.log", legacyTmpName: "whisper_app.log")
#endif

func appLog(_ msg: String) {
    #if PIPELINE_TEST || HOTKEY_ADAPTER_TEST
    let logURL = URL(fileURLWithPath: "/tmp/whispertyper-tests.log")
    #else
    let logURL = kAppLogURL
    #endif
    let line = "[\(Date())] \(msg)\n"
    if let data = line.data(using: .utf8) {
        if let handle = try? FileHandle(forWritingTo: logURL) {
            handle.seekToEndOfFile()
            handle.write(data)
            try? handle.close()
        } else {
            try? data.write(to: logURL)
        }
    }
}

// MARK: - App Delegate
/// A request to the local backend. It carries the UI language in use (the localization the app actually shows), so the
/// backend words its labels and messages the same way; the header is on every request, GET /health included.
func backendRequest(_ url: URL) -> URLRequest {
    var request = URLRequest(url: url)
    request.setValue(Bundle.main.preferredLocalizations.first ?? "zh-Hant", forHTTPHeaderField: "X-UI-Language")
    return request
}

class AppDelegate: NSObject, NSApplicationDelegate, NSMenuItemValidation, NSMenuDelegate {
    let instanceLock = SingleInstanceLock()
    private var isTerminating = false
    var statusItem: NSStatusItem!
    var audioRecorder: AVAudioRecorder?
    var isRecording = false
    var isTranscribing = false
    var isToggleMode = false
    
    var recordingStartedAt: Date?
    var keyState = RecordingHotkeyState()
    var hardwareKeyDown = false
    var shortcut: KeyBinding = {
        if let data = UserDefaults.standard.data(forKey: "recordingShortcut"),
           let binding = try? JSONDecoder().decode(KeyBinding.self, from: data), binding.isValid { return binding }
        return .defaultBinding
    }()
    var activationMode = ActivationMode(rawValue: UserDefaults.standard.string(forKey: "activationMode") ?? "") ?? .toggle
    var settingsWindow: HotkeySettingsWindowController?
    var providersWindow: ProvidersWindowController?
    var localMonitor: Any?
    
    var eventTap: CFMachPort?
    var runLoopSource: CFRunLoopSource?
    var serverProcess: Process?
    var globalMonitor: Any?
    var editorAccessibilityObservers: [NSObjectProtocol] = []
    var preparedEditorPIDs: Set<pid_t> = []
    var preparingEditorPIDs: [pid_t: UUID] = [:]
    
    var currentMode = ProcessingMode.restored(UserDefaults.standard.string(forKey: "processingMode"))
    var preferences = UserDefaults.standard
    var networkSession = URLSession.shared
    static let pasteEventTag: Int64 = 0x57545950
    var deliveryPasteboard: NSPasteboard { NSPasteboard.general }
    var targetCaptureReason = NSLocalizedString("尚未擷取輸入位置", comment: "")
    var lastRecordingTarget: (pid: pid_t?, element: AXUIElement?, reason: String)?
    
    var audioFileURL = ProjectPaths.recordings.appendingPathComponent(UUID().uuidString + ".wav")
    var lastRecordingURL: URL?
    var transcriptionTask: URLSessionDataTask?
    var gate = SessionGate()
    var meterTimer: Timer?
    var targetPID: pid_t?
    var targetElement: AXUIElement?
    var latestText: String {
        get { lastSentence.text }
        set { lastSentence.record(text: newValue) }
    }
    var latestRawText = ""
    var latestDetail = ""
    var latestRequestID: UUID?
    var pendingPasteRequest: UUID?
    var backendReady = false
    var backendAvailable = false
    var backendVersion = 0
    var backendError: String?
    var healthPollTimer: Timer?
    var clipboardRestore: (() -> Void)?
    lazy var imkBackend: MacIMKBackend = {
        let b = MacIMKBackend()
        b.shouldAbortWait = { [weak self] in
            guard let self = self, let id = self.pendingPasteRequest else { return false }
            return !self.gate.canDeliver(id)
        }
        return b
    }()
    lazy var imkCommitter = IMKCommitter(
        backend: imkBackend,
        ownPrefix: MacIMKConstants.parentID,
        modeID: MacIMKConstants.modeID,
        focusTimeout: 0.45
    )
    lazy var resultWindow = ResultWindowController()
    var fallbackWindow: FallbackResultWindowController?
    var autoPasteItem: NSMenuItem!
    var autoPaste = UserDefaults.standard.object(forKey: "autoPaste") as? Bool ?? true
    var vocabulary = UserDefaults.standard.stringArray(forKey: "vocabulary") ?? []
    let serverURL = URL(string: "http://127.0.0.1:50123/transcribe")!
    let healthURL = URL(string: "http://127.0.0.1:50123/health")!
    let modeURL = URL(string: "http://127.0.0.1:50123/mode")!
    let asrURL = URL(string: "http://127.0.0.1:50123/asr")!
    let groqKeyURL = URL(string: "http://127.0.0.1:50123/groq_key")!
    let groqKeyCheckURL = URL(string: "http://127.0.0.1:50123/groq_key/check")!
    let polishURL = URL(string: "http://127.0.0.1:50123/polish")!
    let deepseekKeyURL = URL(string: "http://127.0.0.1:50123/deepseek_key")!
    let deepseekKeyCheckURL = URL(string: "http://127.0.0.1:50123/deepseek_key/check")!
    let translateURL = URL(string: "http://127.0.0.1:50123/translate")!
    /// translate= from /health: "off" or a language id; the server owns the value (config file).
    var translateSetting = "off"
    var translateLanguages: [(id: String, label: String)] = [("en", NSLocalizedString("英文", comment: "")), ("ja", NSLocalizedString("日文", comment: "")), ("ko", NSLocalizedString("韓文", comment: ""))]
    var translateMenuItem: NSMenuItem!
    let speakURL = URL(string: "http://127.0.0.1:50123/speak")!
    /// speak= from /health: the language the user dictates in; the server owns the value (config file).
    var speakSetting = "zh-TW"
    var speakLanguages: [(id: String, label: String)] = [("zh-TW", NSLocalizedString("繁體中文", comment: "")), ("en", "English")]
    var speakMenuItem: NSMenuItem!
    var asrSetting: String?
    var polishSetting: String?
    /// Vendor rows for the providers window, from /health (Groq + DeepSeek until a newer server says otherwise).
    var providerOptions = ProviderOptions.fallback
    /// Presence flags come from /health; `verified` is only what this run learned. Never the key.
    var keyInfo: [String: ProviderKeyInfo] = [:]
    /// Saved custom-service address/model (never the key), for the radio's side text and the custom page.
    var customState = CustomPolish.State(baseURL: "", model: "", hasKey: false)
    var customWindow: CustomPolishWindowController?
    /// Saved model of each local vendor (Ollama, LM Studio), from /health, for the side text and the local page.
    var localStates: [String: LocalPolish.State] = [:]
    var localWindow: LocalPolishWindowController?
    /// Vendors already alerted as rejected in this run; cleared when that vendor's key is saved.
    var keyRejectionAlerted = Set<String>()
    var localModelName: String?
    var lastSentenceItem: NSMenuItem!
    /// Text and normal title of the last-sentence row (the row briefly says 「已複製」 after a click).
    var lastSentence = LastSentenceState(
        placeholderTitle: NSLocalizedString("上一句：尚無", comment: ""),
        secureTitle: NSLocalizedString("上一句：（密碼欄，不顯示）", comment: ""),
        titleFormat: NSLocalizedString("上一句：%@", comment: ""))
    var lastSentenceCopyFeedback: Timer?
    var cancelMenuItem: NSMenuItem!
    /// The two halves of the grey status line.
    var statusText = NSLocalizedString("正在連接辨識引擎…", comment: "")
    var engineText = NSLocalizedString("確認中…", comment: "")

    // Status menu items
    var statusMenuItem: NSMenuItem!
    var toggleMenuItem: NSMenuItem!
    var rawModeItem: NSMenuItem!
    var cleanModeItem: NSMenuItem!
    var aiModeItem: NSMenuItem!
    var permissionTimer: Timer?
    
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Also recognize older builds which do not hold the new advisory lock.
        let duplicate = Bundle.main.bundleIdentifier.map { identifier in
            NSRunningApplication.runningApplications(withBundleIdentifier: identifier)
                .contains { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }
        } ?? false
        guard !duplicate, instanceLock.acquire(at: ProjectPaths.instanceLock) else {
            appLog("Duplicate instance prevented before keyboard/server initialization")
            NSApp.terminate(nil); return
        }
        if let files = try? FileManager.default.contentsOfDirectory(at: ProjectPaths.recordings, includingPropertiesForKeys: [.contentModificationDateKey]) {
            for file in files where file.pathExtension == "wav" {
                if let date = try? file.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate, date < Date().addingTimeInterval(-86400) { try? FileManager.default.removeItem(at: file) }
            }
        }
        appLog("WhisperTyper \(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "development") launching. AXIsProcessTrusted: \(AXIsProcessTrusted()) mode=\(currentMode)")
        setupStatusItem()
        checkPermissions()
        imkBackend.ensureRegisteredAndRunning()
        imkBackend.restoreIfStuckOnOwnSource()
        ensureServerRunning()
        setupEventTap()
        setupGlobalNSEventMonitor()
        setupEditorAccessibility()
        resultWindow.onCopy = { [weak self] text in _ = self?.copyText(text) }
        resultWindow.onPaste = { [weak self] text in self?.pasteManually(text) }
        resultWindow.onRetry = { [weak self] in self?.retryLastRecording() }
        
        healthPollTimer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            self?.pollBackendHealth()
        }
        // Polling timer to automatically activate hotkey if needed
        permissionTimer = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            if self.eventTap == nil {
                self.setupEventTap()
            }
        }
    }
    
    func applicationWillTerminate(_ notification: Notification) {
        isTerminating = true
        for observer in editorAccessibilityObservers { NSWorkspace.shared.notificationCenter.removeObserver(observer) }
        editorAccessibilityObservers.removeAll()
        permissionTimer?.invalidate()
        healthPollTimer?.invalidate()
        meterTimer?.invalidate()
        transcriptionTask?.cancel()
        finishAudioRecording()
        clipboardRestore?()
        imkBackend.restoreIfStuckOnOwnSource(preferred: imkCommitter.lastRealSource)
        if let id = gate.active { cancelBackend(id) }
        if let url = lastRecordingURL { ProjectPaths.removeTemporaryRecording(url) }
        ProjectPaths.removeTemporaryRecording(audioFileURL)
        if let mon = globalMonitor {
            NSEvent.removeMonitor(mon)
        }
        if let monitor = localMonitor { NSEvent.removeMonitor(monitor) }
        if let proc = serverProcess, proc.isRunning {
            proc.terminate()
        }
    }
    
    // MARK: - Status Bar Setup
    private var lastStatusIcon = "🎙️"
    private func applyStatusIcon(_ icon: String) {
        lastStatusIcon = icon
        guard let button = statusItem?.button else { return }
        let symbolName: String
        let accessibilityLabel: String
        switch icon {
        case "🔴":
            symbolName = "waveform"
            accessibilityLabel = NSLocalizedString("WhisperTyper 錄音中", comment: "")
        case "⏳", "⚡":
            symbolName = "ellipsis.circle"
            accessibilityLabel = NSLocalizedString("WhisperTyper 處理中", comment: "")
        case "⚠️":
            symbolName = "exclamationmark.triangle"
            accessibilityLabel = NSLocalizedString("WhisperTyper 注意事項", comment: "")
        case "📄":
            symbolName = "doc.on.clipboard"
            accessibilityLabel = NSLocalizedString("WhisperTyper 已複製到剪貼簿", comment: "")
        default:
            symbolName = "mic"
            accessibilityLabel = NSLocalizedString("WhisperTyper 語音輸入", comment: "")
        }
        if let image = NSImage(systemSymbolName: symbolName, accessibilityDescription: accessibilityLabel) {
            image.isTemplate = true
            button.image = image
            button.imagePosition = .imageLeading
            // Translate mode shows its language next to the mic, so it is never left on unnoticed.
            // Translation only applies when speaking zh-TW; for another spoken language the badge shows that language.
            if speakSetting != "zh-TW" {
                button.title = " " + (speakSetting.split(separator: "-").first.map(String.init) ?? speakSetting).uppercased()
            } else {
                button.title = translateSetting == "off" ? "" : " " + translateSetting.uppercased()
            }
        } else {
            button.image = nil
            button.title = icon
        }
    }

    func setupStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        applyStatusIcon("🎙️")
        if let button = statusItem.button {
            button.toolTip = "WhisperTyper · \(shortcut.display) · \(activationMode.title)"
        }
        
        let menu = NSMenu()
        for entry in MenuLayout.topLevel {
            menu.addItem(makeMenuItem(entry))
        }
        menu.delegate = self
        statusItem.menu = menu
        refreshStatusLine()
        refreshToggleTitle()
        refreshLastSentenceRow()
        refreshShortcutUI()
    }

    /// Builds one row of the status-bar menu; the order lives in `MenuLayout` (MenuModel.swift).
    private func makeMenuItem(_ entry: MenuEntry) -> NSMenuItem {
        switch entry {
        case .separator:
            return NSMenuItem.separator()
        case .status:
            // One grey line: dot + state + engine (refreshStatusLine fills it in).
            statusMenuItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
            statusMenuItem.isEnabled = false
            return statusMenuItem
        case .lastSentence:
            lastSentenceItem = NSMenuItem(title: lastSentence.title, action: #selector(copyLastSentence), keyEquivalent: "")
            return lastSentenceItem
        case .toggle:
            toggleMenuItem = NSMenuItem(title: "", action: #selector(toggleRecordingFromMenu), keyEquivalent: "r")
            toggleMenuItem.keyEquivalentModifierMask = [.control, .option]
            return toggleMenuItem
        case .cancel:
            cancelMenuItem = NSMenuItem(title: NSLocalizedString("取消本次輸入", comment: ""), action: #selector(cancelCurrent), keyEquivalent: "\u{1b}")
            cancelMenuItem.keyEquivalentModifierMask = []
            cancelMenuItem.isHidden = true
            return cancelMenuItem
        case .retry:
            return NSMenuItem(title: NSLocalizedString("重試最後一段錄音", comment: ""), action: #selector(retryLastRecording), keyEquivalent: "t")
        case .modeClean:
            cleanModeItem = NSMenuItem(title: NSLocalizedString("去贅字", comment: ""), action: #selector(setCleanMode), keyEquivalent: "1")
            cleanModeItem.state = currentMode == "clean" ? .on : .off
            return cleanModeItem
        case .modeAI:
            aiModeItem = NSMenuItem(title: NSLocalizedString("AI 整理", comment: ""), action: #selector(setAiMode), keyEquivalent: "2")
            aiModeItem.state = currentMode == "ai" ? .on : .off
            return aiModeItem
        case .modeRaw:
            rawModeItem = NSMenuItem(title: NSLocalizedString("原文", comment: ""), action: #selector(setRawMode), keyEquivalent: "3")
            rawModeItem.state = currentMode == "raw" ? .on : .off
            return rawModeItem
        case .speak:
            speakMenuItem = NSMenuItem(title: NSLocalizedString("說話語言", comment: ""), action: nil, keyEquivalent: "")
            speakMenuItem.submenu = NSMenu()
            refreshSpeakUI()
            return speakMenuItem
        case .translate:
            translateMenuItem = NSMenuItem(title: NSLocalizedString("翻譯輸出", comment: ""), action: nil, keyEquivalent: "")
            translateMenuItem.submenu = NSMenu()
            refreshTranslateUI()
            return translateMenuItem
        case .settings:
            return submenuItem(NSLocalizedString("設定", comment: ""), MenuLayout.settings)
        case .troubleshooting:
            return submenuItem(NSLocalizedString("疑難排解", comment: ""), MenuLayout.troubleshooting)
        case .quit:
            return NSMenuItem(title: NSLocalizedString("結束 WhisperTyper", comment: ""), action: #selector(quitApp), keyEquivalent: "q")
        case .providers:
            return NSMenuItem(title: NSLocalizedString("服務與金鑰…", comment: ""), action: #selector(showProviders), keyEquivalent: "")
        case .vocabulary:
            return NSMenuItem(title: NSLocalizedString("自訂詞彙…", comment: ""), action: #selector(editVocabulary), keyEquivalent: "")
        case .hotkeys:
            return NSMenuItem(title: NSLocalizedString("快捷鍵與錄音方式…", comment: ""), action: #selector(showHotkeySettings), keyEquivalent: ",")
        case .autoPaste:
            autoPasteItem = NSMenuItem(title: NSLocalizedString("自動輸入到游標位置", comment: ""), action: #selector(toggleAutoPaste), keyEquivalent: "")
            autoPasteItem.state = autoPaste ? .on : .off
            return autoPasteItem
        case .version:
            let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? NSLocalizedString("開發版", comment: "")
            let item = NSMenuItem(title: "WhisperTyper \(version)", action: nil, keyEquivalent: "")
            item.isEnabled = false
            return item
        case .latestResult:
            return NSMenuItem(title: NSLocalizedString("最近結果…", comment: ""), action: #selector(showLatestResult), keyEquivalent: "l")
        case .testEngine:
            return NSMenuItem(title: NSLocalizedString("檢查辨識引擎", comment: ""), action: #selector(testTranscription), keyEquivalent: "")
        case .accessibility:
            return NSMenuItem(title: NSLocalizedString("開啟「輔助使用」設定…", comment: ""), action: #selector(openAccessibilitySettings), keyEquivalent: "")
        case .clearData:
            return NSMenuItem(title: NSLocalizedString("清除最近結果與暫存錄音", comment: ""), action: #selector(clearRecentData), keyEquivalent: "")
        case .reload:
            return NSMenuItem(title: NSLocalizedString("重啟並載入程式", comment: ""), action: #selector(reloadApp), keyEquivalent: "")
        }
    }

    private func submenuItem(_ title: String, _ entries: [MenuEntry]) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        let submenu = NSMenu(title: title)
        for entry in entries { submenu.addItem(makeMenuItem(entry)) }
        item.submenu = submenu
        return item
    }

    /// The grey line at the top: coloured dot, current state, recognition engine.
    func refreshStatusLine() {
        guard let item = statusMenuItem else { return }
        let line = MenuStatusLine.title(status: statusText, engine: engineText)
        let grey = NSColor.secondaryLabelColor
        let dotColor: NSColor
        switch StatusDot(icon: lastStatusIcon) {
        case .green: dotColor = .systemGreen
        case .red: dotColor = .systemRed
        case .yellow: dotColor = .systemYellow
        }
        let attributed = NSMutableAttributedString(string: line, attributes: [.foregroundColor: grey, .font: NSFont.menuFont(ofSize: 0)])
        attributed.addAttribute(.foregroundColor, value: dotColor, range: NSRange(location: 0, length: 1))
        item.title = line
        item.attributedTitle = attributed
    }

    /// 「開始錄音（右 ⌥）」 / 「停止錄音（右 ⌥）」; the hotkey name is the configurable one.
    func refreshToggleTitle() {
        toggleMenuItem?.title = ToggleRow.title(isRecording: isRecording, hotkey: shortcut.display,
                                                start: NSLocalizedString("開始錄音（%@）", comment: ""),
                                                stop: NSLocalizedString("停止錄音（%@）", comment: ""))
    }

    func refreshCancelRow() {
        cancelMenuItem?.isHidden = CancelRow.isHidden(isRecording: isRecording, isTranscribing: isTranscribing, hasPendingPaste: pendingPasteRequest != nil)
    }

    /// Opening the menu always shows the current state, whatever changed since the last status update.
    func menuNeedsUpdate(_ menu: NSMenu) {
        refreshCancelRow()
        refreshToggleTitle()
    }

    func refreshLastSentenceRow(copied: Bool = false) {
        lastSentenceItem?.title = lastSentence.displayTitle(copied: copied, copiedTitle: NSLocalizedString("上一句：已複製", comment: ""))
    }

    /// Click on 「上一句」: the whole last result goes to the clipboard; the row says so for a moment.
    @objc func copyLastSentence() {
        guard let payload = lastSentence.copyPayload else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(payload, forType: .string)
        appLog("Last sentence copied from the menu")
        refreshLastSentenceRow(copied: true)
        lastSentenceCopyFeedback?.invalidate()
        lastSentenceCopyFeedback = Timer.scheduledTimer(withTimeInterval: 1.5, repeats: false) { [weak self] _ in
            self?.refreshLastSentenceRow()
        }
    }

    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        let busy = isRecording || isTranscribing || pendingPasteRequest != nil
        switch menuItem.action {
        case #selector(cancelCurrent):
            return busy
        case #selector(copyLastSentence):
            return lastSentence.isClickable
        case #selector(retryLastRecording):
            guard !busy, let url = lastRecordingURL else { return false }
            return FileManager.default.fileExists(atPath: url.path)
        case #selector(showLatestResult):
            return !latestText.isEmpty
        case #selector(showHotkeySettings), #selector(clearRecentData), #selector(reloadApp):
            return !busy
        default:
            return true
        }
    }

    func refreshEngineUI() {
        guard let asr = asrSetting else {
            // Older backend without the "asr" field: leave the toggle usable, say nothing false.
            engineText = backendAvailable ? NSLocalizedString("引擎已連線", comment: "") : NSLocalizedString("引擎未連線", comment: "")
            refreshStatusLine()
            return
        }
        engineText = asr == "groq" ? NSLocalizedString("Groq（雲端）", comment: "") : String(format: NSLocalizedString("本機 %@", comment: ""), localModelName.map { ($0 as NSString).lastPathComponent } ?? "Whisper")
        refreshStatusLine()
        aiModeItem?.title = String(format: NSLocalizedString("AI 整理（%@）", comment: ""), providerOptions.polish.label(for: polishSetting))
        providersWindow?.update(asr: asr, polish: polishSetting ?? "groq", keys: keyInfo, custom: customState, locals: localStates)
    }

    /// The 「翻譯輸出」 submenu: 關閉 + one row per language, checkmark on the saved value.
    /// Translation rides on AI polishing, so outside 「AI 整理」 the menu is greyed and says why.
    func refreshTranslateUI() {
        guard let item = translateMenuItem, let submenu = item.submenu else { return }
        let label = translateLanguages.first { $0.id == translateSetting }?.label
        let speakLabel = speakLanguages.first { $0.id == speakSetting }?.label ?? speakSetting
        let usable = currentMode == "ai" && speakSetting == "zh-TW"
        item.title = speakSetting != "zh-TW" ? String(format: NSLocalizedString("翻譯輸出（說%@時不適用）", comment: ""), speakLabel)
            : usable ? String(format: NSLocalizedString("翻譯輸出：%@", comment: ""), label.map { String(format: NSLocalizedString("翻成%@", comment: ""), $0) } ?? NSLocalizedString("關閉", tableName: "State", comment: ""))
            : NSLocalizedString("翻譯輸出（需選「AI 整理」）", comment: "")
        item.isEnabled = usable
        submenu.removeAllItems()
        for (id, title) in [("off", NSLocalizedString("關閉", tableName: "State", comment: ""))] + translateLanguages.map({ ($0.id, String(format: NSLocalizedString("翻成%@", comment: ""), $0.label)) }) {
            let row = NSMenuItem(title: title, action: #selector(selectTranslate(_:)), keyEquivalent: "")
            row.representedObject = id
            row.target = self
            row.state = id == translateSetting ? .on : .off
            submenu.addItem(row)
        }
        applyStatusIcon(lastStatusIcon)
    }

    /// The 「說話語言」 submenu: one row per language in the server's table, checkmark on the saved value.
    func refreshSpeakUI() {
        guard let item = speakMenuItem, let submenu = item.submenu else { return }
        let label = speakLanguages.first { $0.id == speakSetting }?.label ?? speakSetting
        item.title = String(format: NSLocalizedString("說話語言：%@", comment: ""), label)
        submenu.removeAllItems()
        for language in speakLanguages {
            let row = NSMenuItem(title: language.label, action: #selector(selectSpeak(_:)), keyEquivalent: "")
            row.representedObject = language.id
            row.target = self
            row.state = language.id == speakSetting ? .on : .off
            submenu.addItem(row)
        }
        refreshTranslateUI()
    }

    @objc func selectSpeak(_ sender: NSMenuItem) {
        guard let id = sender.representedObject as? String else { return }
        postJSON(speakURL, ["speak": id]) { [weak self] status, json in
            guard let self = self else { return }
            if status == 200, let applied = json?["speak"] as? String {
                self.speakSetting = applied
                appLog("speak setting changed: \(applied)")
                let label = self.speakLanguages.first { $0.id == applied }?.label ?? applied
                self.showHUD(String(format: NSLocalizedString("下一句起：說%@", comment: ""), label), autoHideAfter: 1.5)
            } else {
                self.showHUD("⚠️ " + (json?["error"] as? String ?? NSLocalizedString("切換失敗，辨識引擎未回應", comment: "")), autoHideAfter: 2.5)
            }
            self.refreshSpeakUI()
        }
    }

    @objc func selectTranslate(_ sender: NSMenuItem) {
        guard let id = sender.representedObject as? String else { return }
        postJSON(translateURL, ["translate": id]) { [weak self] status, json in
            guard let self = self else { return }
            if status == 200, let applied = json?["translate"] as? String {
                self.translateSetting = applied
                appLog("translate setting changed: \(applied)")
                let label = self.translateLanguages.first { $0.id == applied }?.label
                self.showHUD(label.map { String(format: NSLocalizedString("下一句起：翻成%@", comment: ""), $0) } ?? NSLocalizedString("翻譯輸出：關閉", comment: ""), autoHideAfter: 1.5)
            } else {
                self.showHUD("⚠️ " + (json?["error"] as? String ?? NSLocalizedString("切換失敗，辨識引擎未回應", comment: "")), autoHideAfter: 2.5)
            }
            self.refreshTranslateUI()
        }
    }

    func postJSON(_ url: URL, _ body: [String: String], timeout: TimeInterval = 15,
                  completion: @escaping (Int, [String: Any]?) -> Void) {
        var req = backendRequest(url)
        req.httpMethod = "POST"
        req.timeoutInterval = timeout
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        networkSession.dataTask(with: req) { data, response, _ in
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async { completion(status, json) }
        }.resume()
    }

    @objc func showProviders() {
        if providersWindow == nil || providersWindow?.options != providerOptions {
            providersWindow?.close()
            let window = ProvidersWindowController(options: providerOptions)
            window.onSelectASR = { [weak self] engine in self?.selectSetting(url: self?.asrURL, field: "asr", value: engine) }
            window.onSelectPolish = { [weak self] engine in self?.choosePolish(engine) }
            window.onOpenCustom = { [weak self] in self?.openCustomPage() }
            window.onOpenLocal = { [weak self] vendor in self?.openLocalPage(vendor) }
            window.onSetKey = { [weak self] vendor in self?.setKey(vendor: vendor) }
            providersWindow = window
        }
        providersWindow?.update(asr: asrSetting ?? "groq", polish: polishSetting ?? "groq", keys: keyInfo, custom: customState, locals: localStates)
        providersWindow?.display()
        checkServerHealth { _ in }  // refresh key presence; the window re-renders via refreshEngineUI
        refreshCustomState()
    }

    /// Radio click on the polish list. Custom opens its page first unless it is already set up.
    func choosePolish(_ engine: String) {
        if engine == "custom", CustomPolish.choiceAction(configured: customState.configured) == .openPage {
            // Keep the previous vendor selected until a save succeeds.
            providersWindow?.update(asr: asrSetting ?? "groq", polish: polishSetting ?? "groq", keys: keyInfo, custom: customState, locals: localStates)
            openCustomPage()
            return
        }
        if LocalPolish.isLocal(engine),
           LocalPolish.choiceAction(configured: localStates[engine]?.configured ?? false) == .openPage {
            providersWindow?.update(asr: asrSetting ?? "groq", polish: polishSetting ?? "groq", keys: keyInfo, custom: customState, locals: localStates)
            openLocalPage(engine)
            return
        }
        selectSetting(url: polishURL, field: "polish", value: engine)
    }

    /// GET a JSON object from the local server; (status, json) on the main thread, (0, nil) when unreachable.
    func getJSON(_ url: URL, timeout: TimeInterval, completion: @escaping (Int, [String: Any]?) -> Void) {
        var request = backendRequest(url)
        request.timeoutInterval = timeout
        networkSession.dataTask(with: request) { data, response, _ in
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
            DispatchQueue.main.async { completion(status, json) }
        }.resume()
    }

    /// The local-model page of one vendor: detection, test, and 「儲存」 (save the model, then select the vendor).
    func openLocalPage(_ vendor: String) {
        if let existing = localWindow, existing.vendor == vendor, existing.window?.isVisible == true { existing.display(); return }
        localWindow?.close()
        let base = "http://127.0.0.1:50123/local_models/" + vendor
        let window = LocalPolishWindowController(vendor: vendor, savedModel: localStates[vendor]?.model ?? "")
        window.onDetect = { [weak self] done in
            // Detection asks every model about itself; allow it more than the server's per-request second.
            self?.getJSON(URL(string: base)!, timeout: 30) { status, json in
                done(status == 200 ? LocalPolish.Detection.parse(json) : LocalPolish.Detection.parse(nil))
            }
        }
        window.onTest = { [weak self] model, done in
            self?.postJSON(URL(string: base + "/test")!, ["model": model], timeout: 45) { status, json in
                let outcome = CustomPolish.testOutcome(status: status, json: json)
                done(outcome.ok, outcome.message)
            }
        }
        window.onSave = { [weak self] model, done in
            // Close the page only after the model is saved AND the switch is confirmed; a failed
            // switch keeps the page open with the error (the model stays saved).
            SaveFlow.run([
                { step in
                    self?.postJSON(URL(string: base)!, ["model": model]) { status, json in
                        let outcome = CustomPolish.saveOutcome(status: status, json: json)
                        if outcome.ok { self?.localStates[vendor] = LocalPolish.State(configured: true, model: model) }
                        step(outcome.ok, outcome.message)
                    }
                },
                { step in
                    guard let self = self else { step(false, CustomPolish.unreachable); return }
                    self.selectSetting(url: self.polishURL, field: "polish", value: vendor, completion: step)
                },
            ]) { ok, message in
                self?.checkServerHealth { _ in }
                done(ok, message)
            }
        }
        localWindow = window
        window.display()
    }

    /// GET /custom_polish: the saved address and model, for the side text and the page.
    func refreshCustomState(then done: (() -> Void)? = nil) {
        var request = backendRequest(URL(string: "http://127.0.0.1:50123/custom_polish")!)
        request.timeoutInterval = 3
        networkSession.dataTask(with: request) { [weak self] data, response, _ in
            let ok = (response as? HTTPURLResponse)?.statusCode == 200
            let json = ok ? data.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } : nil
            DispatchQueue.main.async {
                guard let self = self else { return }
                if json != nil { self.customState = CustomPolish.State.parse(json) }
                self.providersWindow?.update(asr: self.asrSetting ?? "groq", polish: self.polishSetting ?? "groq",
                                             keys: self.keyInfo, custom: self.customState, locals: self.localStates)
                done?()
            }
        }.resume()
    }

    func openCustomPage() {
        if let existing = customWindow, existing.window?.isVisible == true { existing.display(); return }
        refreshCustomState { [weak self] in
            guard let self = self else { return }
            let window = CustomPolishWindowController(state: self.customState)
            let base = "http://127.0.0.1:50123"
            window.onTest = { [weak self] url, model, key, done in
                var body = ["base_url": url, "model": model]
                if let key = key { body["key"] = key }
                // The server may wait ~15 s for the service; give it more than that.
                self?.postJSON(URL(string: base + "/custom_polish/test")!, body, timeout: 25) { status, json in
                    let outcome = CustomPolish.testOutcome(status: status, json: json)
                    done(outcome.ok, outcome.message)
                }
            }
            window.onSave = { [weak self] url, model, action, done in
                self?.saveCustom(url: url, model: model, keyAction: action, done: done)
            }
            self.customWindow = window
            window.display()
        }
    }

    /// 「儲存」: validate everything first (key format, then address+model with check_only), then write
    /// the key change, then the address, then select custom as polish vendor. A failure stops the chain,
    /// so nothing after it changes; the message goes back to the page.
    func saveCustom(url: String, model: String, keyAction: CustomPolish.KeyAction,
                    done: @escaping (Bool, String) -> Void) {
        let base = "http://127.0.0.1:50123"
        let address = ["base_url": url, "model": model]
        func finish() {
            // Close the page only after the switch is confirmed; on failure it stays open with the error
            // (address and key stay saved).
            SaveFlow.run([
                { step in self.refreshCustomState { step(true, "") } },
                { step in self.selectSetting(url: self.polishURL, field: "polish", value: "custom", completion: step) },
            ]) { ok, message in
                self.checkServerHealth { _ in }
                done(ok, message)
            }
        }
        func writeAddress() {
            postJSON(URL(string: base + "/custom_polish")!, address) { status, json in
                let outcome = CustomPolish.saveOutcome(status: status, json: json)
                if outcome.ok { finish() } else { done(false, outcome.message) }
            }
        }
        func writeKey(_ raw: String) {
            postJSON(URL(string: base + "/provider_key/custom")!, ["key": raw]) { status, json in
                let outcome = CustomPolish.saveOutcome(status: status, json: json)
                if outcome.ok { writeAddress() } else { done(false, outcome.message) }
            }
        }
        func afterValidation() {
            switch keyAction {
            case .keep: writeAddress()
            case .set(let key): writeKey(key)
            case .clear: writeKey("")
            }
        }
        func validateAddress() {
            postJSON(URL(string: base + "/custom_polish")!, address.merging(["check_only": "1"]) { $1 }) { status, json in
                let outcome = CustomPolish.saveOutcome(status: status, json: json)
                if outcome.ok { afterValidation() } else { done(false, outcome.message) }
            }
        }
        if case .set(let key) = keyAction {
            postJSON(URL(string: base + "/provider_key/custom/check")!, ["key": key]) { _, json in
                if json?["valid"] as? Bool == true { validateAddress() }
                else { done(false, json?["message"] as? String ?? CustomPolish.unreachable) }
            }
        } else {
            validateAddress()
        }
    }

    /// POST one setting (asr= / polish=) and re-render; on failure the window snaps back to the old value.
    func selectSetting(url: URL?, field: String, value: String, completion: ((Bool, String) -> Void)? = nil) {
        guard let url = url else { completion?(false, NSLocalizedString("切換失敗", comment: "")); return }
        postJSON(url, [field: value]) { [weak self] status, json in
            guard let self = self else { return }
            if status == 200, let applied = json?[field] as? String {
                if field == "asr" { self.asrSetting = applied } else { self.polishSetting = applied }
                appLog("\(field) setting changed: \(applied)")
                let name = field == "asr" ? ["groq": NSLocalizedString("Groq 雲端辨識", comment: ""), "local": NSLocalizedString("本機辨識（不送雲端）", comment: "")][applied]
                    : self.providerOptions.polish.first { $0.id == applied }?.label
                self.showHUD(String(format: NSLocalizedString("下一句起：%@", comment: ""), name ?? applied), autoHideAfter: 1.5)
                completion?(true, "")
            } else {
                let message = json?["error"] as? String ?? NSLocalizedString("切換失敗，辨識引擎未回應", comment: "")
                self.showHUD("⚠️ " + message, autoHideAfter: 2.5)
                completion?(false, message)
            }
            self.refreshEngineUI()
            // Also re-render when refreshEngineUI bailed out (older backend), so a failed click snaps back.
            self.providersWindow?.update(asr: self.asrSetting ?? "groq", polish: self.polishSetting ?? "groq", keys: self.keyInfo, custom: self.customState, locals: self.localStates)
        }
    }

    @objc func setKey(vendor: String) {
        let name = providerOptions.keys.first { $0.id == vendor }?.label ?? vendor
        // Groq and DeepSeek keep their own endpoints; any other table vendor uses the generic one.
        let checkURL: URL, saveURL: URL
        switch vendor {
        case "groq": (checkURL, saveURL) = (groqKeyCheckURL, groqKeyURL)
        case "deepseek": (checkURL, saveURL) = (deepseekKeyCheckURL, deepseekKeyURL)
        default:
            checkURL = URL(string: "http://127.0.0.1:50123/provider_key/\(vendor)/check")!
            saveURL = URL(string: "http://127.0.0.1:50123/provider_key/\(vendor)")!
        }
        let alert = NSAlert()
        alert.messageText = String(format: NSLocalizedString("設定 %@ 金鑰", comment: ""), name)
        alert.informativeText = providerOptions.keyDialogMessage(vendor: vendor, name: name)
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 26, width: 420, height: 24))
        field.placeholderString = providerOptions.keyDialogPlaceholder(vendor: vendor)
        let hint = NSTextField(labelWithString: NSLocalizedString("尚未輸入", comment: ""))
        hint.frame = NSRect(x: 0, y: 0, width: 420, height: 20)
        hint.textColor = .secondaryLabelColor
        let box = NSView(frame: NSRect(x: 0, y: 0, width: 420, height: 52))
        box.addSubview(field); box.addSubview(hint)
        alert.accessoryView = box
        alert.addButton(withTitle: NSLocalizedString("儲存", comment: "")); alert.addButton(withTitle: NSLocalizedString("取消", comment: ""))
        let save = alert.buttons[0]
        save.isEnabled = false
        let observer = GroqKeyFieldObserver { [weak self] raw in
            guard let self = self else { return }
            self.postJSON(checkURL, ["key": raw]) { _, json in
                guard field.stringValue == raw else { return }  // stale reply for older text
                hint.stringValue = json?["message"] as? String ?? NSLocalizedString("辨識引擎未回應，無法檢查", comment: "")
                save.isEnabled = json?["valid"] as? Bool == true
            }
        }
        field.delegate = observer
        alert.window.initialFirstResponder = field
        NSApp.activate(ignoringOtherApps: true)
        let response = withExtendedLifetime(observer) { alert.runModal() }
        field.delegate = nil
        let raw = field.stringValue
        field.stringValue = ""
        guard response == .alertFirstButtonReturn, !raw.isEmpty else { return }
        showHUD(NSLocalizedString("正在儲存並驗證金鑰…", comment: ""))
        postJSON(saveURL, ["key": raw]) { [weak self] status, json in
            let done = NSAlert()
            if status == 200, json?["success"] as? Bool == true {
                // verified: true = usable, false = rejected by the vendor, null = unreachable (saved, not yet checked).
                let verified = json?["verified"] as? Bool
                appLog("\(name) key saved: verified=\(verified.map { String($0) } ?? "unknown")")
                var info = self?.keyInfo[vendor] ?? ProviderKeyInfo()
                info.present = true
                info.verified = verified
                self?.keyInfo[vendor] = info
                self?.keyRejectionAlerted.remove(vendor)  // a new key gets a fresh warning if it fails too
                switch verified {
                case true?: done.messageText = NSLocalizedString("金鑰已儲存，可以使用", comment: "")
                case false?: done.messageText = String(format: NSLocalizedString("金鑰已儲存，但 %@ 拒絕了這把金鑰", comment: ""), name)
                case nil: done.messageText = String(format: NSLocalizedString("金鑰已儲存，但暫時連不上 %@，尚未驗證", comment: ""), name)
                }
                done.informativeText = (json?["message"] as? String ?? "") + NSLocalizedString("\n下一句起生效。", comment: "")
            } else {
                appLog("\(name) key save rejected: status=\(status)")
                done.messageText = NSLocalizedString("金鑰沒有儲存", comment: "")
                done.informativeText = json?["error"] as? String ?? NSLocalizedString("辨識引擎未回應，請稍後再試。", comment: "")
            }
            FloatingHUD.shared.hide()
            self?.refreshEngineUI()
            NSApp.activate(ignoringOtherApps: true)
            done.runModal()
        }
    }

    func refreshShortcutUI() {
        refreshToggleTitle()
        statusItem.button?.toolTip = "WhisperTyper · \(shortcut.display) · \(activationMode.title)"
    }

    @objc func showHotkeySettings() {
        guard !isRecording && !isTranscribing && pendingPasteRequest == nil else {
            self.showHUD(NSLocalizedString("請先結束或取消本次輸入，再調整設定", comment: ""), autoHideAfter: 2); return
        }
        if settingsWindow == nil { settingsWindow = HotkeySettingsWindowController() }
        settingsWindow?.onSave = { [weak self] binding, mode in
            self?.applyHotkeySettings(binding, mode: mode) ?? false
        }
        settingsWindow?.display(binding: shortcut, mode: activationMode)
    }

    @discardableResult
    func applyHotkeySettings(_ binding: KeyBinding, mode: ActivationMode) -> Bool {
        guard binding.isValid else { return false }
        guard !isRecording && !isTranscribing && pendingPasteRequest == nil else {
            showHUD(NSLocalizedString("請先結束或取消本次輸入，再儲存快捷鍵", comment: ""), autoHideAfter: 2)
            return false
        }
        shortcut = binding; activationMode = mode; keyState.reset(); hardwareKeyDown = false
        preferences.set(try? JSONEncoder().encode(binding), forKey: "recordingShortcut")
        preferences.set(mode.rawValue, forKey: "activationMode")
        refreshShortcutUI()
        showHUD(String(format: NSLocalizedString("已設定 %@ · %@", comment: ""), binding.display, mode == .toggle ? NSLocalizedString("按一下切換", comment: "") : NSLocalizedString("按住說話", comment: "")), autoHideAfter: 2)
        return true
    }
    
    @objc func setCleanMode() { switchMode("clean") }
    @objc func setAiMode() { switchMode("ai") }
    @objc func setRawMode() { switchMode("raw") }
    
    func switchMode(_ mode: String) {
        guard ProcessingMode.isValid(mode) else { return }
        currentMode = mode
        preferences.set(mode, forKey: "processingMode")
        appLog("Processing mode selected: \(mode)")
        cleanModeItem.state = (mode == "clean") ? .on : .off
        aiModeItem.state = (mode == "ai") ? .on : .off
        rawModeItem.state = (mode == "raw") ? .on : .off
        refreshTranslateUI()
        
        var req = backendRequest(modeURL)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let body = ["mode": mode]
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        networkSession.dataTask(with: req).resume()
        
        NSSound(named: "Pop")?.play()
        let desc = mode == "ai" ? NSLocalizedString("AI 整理", comment: "") : (mode == "clean" ? NSLocalizedString("去贅字", comment: "") : NSLocalizedString("原文", comment: ""))
        updateStatus(icon: "🎙️", text: String(format: NSLocalizedString("已切換：%@", comment: ""), desc))
        self.showHUD(String(format: NSLocalizedString("已切換：%@", comment: ""), desc), autoHideAfter: 1.2)
    }
    
    func updateStatus(icon: String, text: String) {
        DispatchQueue.main.async {
            self.applyStatusIcon(icon)
            self.statusText = text
            self.refreshStatusLine()
            self.refreshToggleTitle()
            self.refreshCancelRow()
        }
    }

    func showHUD(_ text: String, autoHideAfter: TimeInterval? = nil) {
        FloatingHUD.shared.show(text: text, autoHideAfter: autoHideAfter)
    }

    func pasteShortcutEvents() -> [CGEvent]? {
        guard let source = CGEventSource(stateID: .combinedSessionState),
              let commandDown = CGEvent(keyboardEventSource: source, virtualKey: 55, keyDown: true),
              let down = CGEvent(keyboardEventSource: source, virtualKey: 9, keyDown: true),
              let up = CGEvent(keyboardEventSource: source, virtualKey: 9, keyDown: false),
              let commandUp = CGEvent(keyboardEventSource: source, virtualKey: 55, keyDown: false) else { return nil }
        commandDown.flags = .maskCommand
        down.flags = .maskCommand; up.flags = .maskCommand
        commandUp.flags = []
        let events = [commandDown, down, up, commandUp]
        for event in events { event.setIntegerValueField(.eventSourceUserData, value: Self.pasteEventTag) }
        return events
    }

    func postPasteShortcut() -> Bool {
        guard let events = pasteShortcutEvents() else { return false }
        for event in events { event.post(tap: .cghidEventTap) }
        return true
    }
    
    // MARK: - Server Management
    func pollBackendHealth() {
        guard !isRecording, !isTranscribing else { return }
        ensureServerRunning(quietWhenAlreadyReady: backendReady)
    }

    func ensureServerRunning(quietWhenAlreadyReady: Bool = false) {
        checkServerHealth { [weak self] ready in
            DispatchQueue.main.async {
                guard let self = self else { return }
                if ready {
                    if !quietWhenAlreadyReady {
                        self.updateStatus(icon: "🎙️", text: NSLocalizedString("待命", comment: ""))
                    }
                } else if self.backendAvailable && self.backendVersion < 2 {
                    self.updateStatus(icon: "⚠️", text: NSLocalizedString("舊版引擎仍在執行，請先結束舊版再啟動", comment: ""))
                } else if let error = self.backendError, self.backendAvailable {
                    self.updateStatus(icon: "⚠️", text: error)
                } else if self.backendAvailable || self.serverProcess?.isRunning == true {
                    self.updateStatus(icon: "⏳", text: NSLocalizedString("模型準備中，請稍候", comment: ""))
                } else {
                    self.updateStatus(icon: "⏳", text: NSLocalizedString("正在啟動辨識引擎", comment: ""))
                    self.launchServer()
                }
            }
        }
    }

    func checkServerHealth(completion: @escaping (Bool) -> Void) {
        var request = backendRequest(healthURL)
        request.timeoutInterval = 2
        networkSession.dataTask(with: request) { [weak self] data, response, error in
            guard let data = data,
                  let http = response as? HTTPURLResponse, http.statusCode == 200,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                DispatchQueue.main.async {
                    self?.backendAvailable = false; self?.backendReady = false
                    completion(false)
                }
                return
            }
            let version = json["api_version"] as? Int ?? 1
            let ready = json["status"] as? String == "ready" && version >= 2
            DispatchQueue.main.async {
                self?.backendReady = ready
                self?.backendAvailable = true
                self?.backendVersion = version
                self?.backendError = json["error"] as? String
                self?.asrSetting = json["asr"] as? String
                self?.polishSetting = json["polish"] as? String
                if let translate = json["translate"] as? String { self?.translateSetting = translate }
                if let rows = json["translate_languages"] as? [[String: Any]] {
                    let parsed = rows.compactMap { row -> (id: String, label: String)? in
                        guard let id = row["id"] as? String, let label = row["label"] as? String else { return nil }
                        return (id, label)
                    }
                    if !parsed.isEmpty { self?.translateLanguages = parsed }
                }
                if let speak = json["speak"] as? String { self?.speakSetting = speak }
                if let rows = json["speak_languages"] as? [[String: Any]] {
                    let parsed = rows.compactMap { row -> (id: String, label: String)? in
                        guard let id = row["id"] as? String, let label = row["label"] as? String else { return nil }
                        return (id, label)
                    }
                    if !parsed.isEmpty { self?.speakLanguages = parsed }
                }
                self?.refreshSpeakUI()
                self?.providerOptions = ProviderOptions.parse(health: json)
                if let configured = (json["custom"] as? [String: Any])?["configured"] as? Bool,
                   configured != self?.customState.configured {
                    self?.refreshCustomState()
                }
                for vendor in LocalPolish.vendors {
                    if let row = json[vendor] as? [String: Any] { self?.localStates[vendor] = LocalPolish.State.parse(row) }
                }
                if let keys = json["keys"] as? [String: [String: Any]], let me = self {
                    for (vendor, flags) in keys {
                        var info = me.keyInfo[vendor] ?? ProviderKeyInfo()
                        info.present = flags["present"] as? Bool ?? false
                        info.fromEnv = flags["from_env"] as? Bool ?? false
                        if !info.present { info.verified = nil }
                        me.keyInfo[vendor] = info
                    }
                }
                self?.localModelName = json["model"] as? String
                self?.refreshEngineUI()
                // Health is server state, never an authority for the user's
                // selection: an older response may arrive after a mode switch.
                completion(ready)
            }
        }.resume()
    }

    func launchServer() {
        guard serverProcess?.isRunning != true else { return }
        let projectDir = ProjectPaths.root
        let pythonBin = projectDir.appendingPathComponent("venv/bin/python").path
        let scriptPath = projectDir.appendingPathComponent("whisper_server.py").path
        
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonBin)
        proc.arguments = [scriptPath]
        proc.currentDirectoryURL = projectDir
        
        let logURL = ProjectPaths.preparePersistentLog(named: "server.log", legacyTmpName: "whisper_server.log")
        if let logHandle = try? FileHandle(forWritingTo: logURL) {
            logHandle.seekToEndOfFile()
            proc.standardOutput = logHandle
            proc.standardError = logHandle
        }

        proc.terminationHandler = { [weak self] terminated in
            DispatchQueue.main.async {
                guard let self = self, !self.isTerminating, self.serverProcess === terminated else { return }
                self.serverProcess = nil
                self.backendReady = false
                appLog("whisper_server terminated unexpectedly (status=\(terminated.terminationStatus)); scheduling restart")
                self.updateStatus(icon: "⏳", text: NSLocalizedString("辨識引擎中斷，正在重新啟動…", comment: ""))
                self.ensureServerRunning()
            }
        }
        
        do {
            try proc.run()
            self.serverProcess = proc
            DispatchQueue.global().async {
                for _ in 0..<90 {
                    Thread.sleep(forTimeInterval: 1.0)
                    var alive = false
                    let sem = DispatchSemaphore(value: 0)
                    self.checkServerHealth { isAlive in
                        alive = isAlive
                        sem.signal()
                    }
                    sem.wait()
                    if alive {
                        DispatchQueue.main.async {
                            self.updateStatus(icon: "🎙️", text: NSLocalizedString("待命", comment: ""))
                        }
                        return
                    }
                }
                DispatchQueue.main.async {
                    self.updateStatus(icon: "⚠️", text: NSLocalizedString("後台啟動超時", comment: ""))
                }
            }
        } catch {
            print("Failed to launch server: \(error)")
            updateStatus(icon: "⚠️", text: NSLocalizedString("無法啟動後台服務", comment: ""))
        }
    }
    
    // MARK: - Permissions Check
    func checkPermissions() {
        let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        let axTrusted = AXIsProcessTrustedWithOptions(options)
        if !axTrusted {
            print("Notice: Accessibility permission not granted yet.")
        }
        
        if #available(macOS 10.14, *) {
            switch AVCaptureDevice.authorizationStatus(for: .audio) {
            case .notDetermined:
                AVCaptureDevice.requestAccess(for: .audio) { granted in
                    print("Microphone access response: \(granted)")
                }
            case .denied, .restricted:
                print("Microphone access denied.")
            case .authorized:
                print("Microphone access authorized.")
            @unknown default:
                break
            }
        }
    }
    
    // MARK: - Recording lifecycle
    func setupEditorAccessibility() {
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.didLaunchApplicationNotification, NSWorkspace.didActivateApplicationNotification] {
            editorAccessibilityObservers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] notification in
                guard let self = self, !self.imkDeliveryAvailable() else { return }
                guard let app = notification.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
                self.prepareEditorAccessibility(pid: app.processIdentifier, bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL)
            })
        }
        editorAccessibilityObservers.append(center.addObserver(forName: NSWorkspace.didTerminateApplicationNotification, object: nil, queue: .main) { [weak self] notification in
            guard let app = notification.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
            self?.forgetEditorAccessibility(pid: app.processIdentifier)
        })
        if !imkDeliveryAvailable() {
            for app in NSWorkspace.shared.runningApplications {
                prepareEditorAccessibility(pid: app.processIdentifier, bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL)
            }
        }
    }

    func forgetEditorAccessibility(pid: pid_t) {
        preparedEditorPIDs.remove(pid)
        preparingEditorPIDs.removeValue(forKey: pid)
    }

    func requestEditorAccessibility(pid: pid_t, bundleIdentifier: String?) -> AXError {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.4)
        // Chromium exposes its renderer accessibility tree through this AX attribute.
        if EditorAccessibilityPolicy.usesChromiumAccessibility(bundleIdentifier) {
            return AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
        }
        // Electron documents this attribute for third-party assistive tools:
        // https://github.com/electron/electron/blob/main/docs/tutorial/accessibility.md
        let manualError = AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        guard manualError != .success,
              let bundleURL = NSWorkspace.shared.runningApplications.first(where: { $0.processIdentifier == pid })?.bundleURL,
              EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: bundleIdentifier, bundleURL: bundleURL) else {
            return manualError
        }
        return AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
    }

    func prepareEditorAccessibility(pid: pid_t, bundleIdentifier: String?, bundleURL: URL? = nil) {
        guard EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: bundleIdentifier, bundleURL: bundleURL),
              !preparedEditorPIDs.contains(pid), preparingEditorPIDs[pid] == nil else { return }
        let token = UUID()
        preparingEditorPIDs[pid] = token
        // Never wait for another app inside the keyboard event tap/main loop.
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let error = self.requestEditorAccessibility(pid: pid, bundleIdentifier: bundleIdentifier)
            DispatchQueue.main.async { [weak self] in
                guard let self = self, self.preparingEditorPIDs[pid] == token else { return }
                self.preparingEditorPIDs.removeValue(forKey: pid)
                if error == .success { self.preparedEditorPIDs.insert(pid) }
                appLog("Editor accessibility initialization: pid=\(pid) ax=\(error.rawValue)")
            }
        }
    }

    func readFocusedAttribute(_ element: AXUIElement) -> (AXError, AXUIElement?) {
        var value: CFTypeRef?
        let error = AXUIElementCopyAttributeValue(element, kAXFocusedUIElementAttribute as CFString, &value)
        guard error == .success, let value = value,
              CFGetTypeID(value) == AXUIElementGetTypeID() else { return (error == .success ? .noValue : error, nil) }
        return (.success, unsafeBitCast(value, to: AXUIElement.self))
    }

    func focusedElement(for pid: pid_t) -> (error: AXError, element: AXUIElement?, source: String) {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.2)
        let direct = readFocusedAttribute(app)
        if let element = direct.1 { return (direct.0, element, "app") }
        // Some embedded editors do not expose the app-level focus immediately.
        // A system-level focus is usable only if it belongs to the same app.
        let system = AXUIElementCreateSystemWide()
        AXUIElementSetMessagingTimeout(system, 0.2)
        let fallback = readFocusedAttribute(system)
        if let element = fallback.1 {
            var observedPID: pid_t = 0
            if AXUIElementGetPid(element, &observedPID) == .success, observedPID == pid {
                return (fallback.0, element, "system")
            }
        }
        return (direct.0, nil, "unavailable")
    }

    func inspectFocusedElement(_ element: AXUIElement) -> (problem: String?, role: String?) {
        AXUIElementSetMessagingTimeout(element, 0.2)
        var role: CFTypeRef?
        var subrole: CFTypeRef?
        AXUIElementCopyAttributeValue(element, kAXRoleAttribute as CFString, &role)
        AXUIElementCopyAttributeValue(element, kAXSubroleAttribute as CFString, &subrole)
        let roleName = role as? String
        let subroleName = subrole as? String
        if subroleName == "AXSecureTextField" || roleName == "AXSecureTextField" || roleName == "AXStaticText" || InputTargetPolicy.isWebShell(roleName) {
            return (InputTargetPolicy.blockReason(role: roleName, subrole: subroleName, supportsTextSelection: false), roleName)
        }
        // A standard text role is confirmed only when its value can be changed.
        // An explicit "not settable" result is a readonly field.
        if InputTargetPolicy.textRoles.contains(roleName ?? "") {
            var settable = DarwinBoolean(false)
            let setError = AXUIElementIsAttributeSettable(element, kAXValueAttribute as CFString, &settable)
            let valueSettable: Bool? = setError == .success ? settable.boolValue : nil
            return (InputTargetPolicy.blockReason(role: roleName, subrole: subroleName, supportsTextSelection: false, valueSettable: valueSettable), roleName)
        }
        // Custom editors may expose a selected text range on a generic element.
        // A web document is already excluded above and is never treated as one.
        var selection: CFTypeRef?
        let error = AXUIElementCopyAttributeValue(element, kAXSelectedTextRangeAttribute as CFString, &selection)
        let supportsSelection = error == .success && selection.map { CFGetTypeID($0) == AXValueGetTypeID() } == true
        return (InputTargetPolicy.blockReason(role: roleName, subrole: subroleName, supportsTextSelection: supportsSelection), roleName)
    }

    func inputTargetProblem(_ element: AXUIElement) -> String? {
        inspectFocusedElement(element).problem
    }

    /// Bundle id of the frontmost app, read without any Accessibility query.
    func frontmostBundleIdentifier() -> String? {
        NSWorkspace.shared.frontmostApplication?.bundleIdentifier
    }

    func imkDeliveryAvailable() -> Bool {
        (try? imkBackend.available()) == true
    }

    func attemptIMKDelivery(_ text: String) -> IMKCommitResult {
        imkCommitter.deliver(text)
    }

    func captureTarget() {
        clipboardRestore?(); clipboardRestore = nil
        let frontmost = NSWorkspace.shared.frontmostApplication
        targetPID = frontmost?.processIdentifier
        targetElement = nil
        if imkDeliveryAvailable() {
            targetCaptureReason = ""
            appLog("Target captured (IMK active, skipping early AX scan): frontmost=\(frontmost?.bundleIdentifier ?? "unknown") pid=\(targetPID ?? 0)")
            return
        }
        if let app = frontmost { prepareEditorAccessibility(pid: app.processIdentifier, bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL) }
        targetCaptureReason = NSLocalizedString("錄音開始時沒有原 App 的輸入位置", comment: "")
        guard let pid = targetPID, pid != ProcessInfo.processInfo.processIdentifier else {
            appLog("Target captured: frontmost=\(frontmost?.bundleIdentifier ?? "unknown") pid=\(targetPID ?? 0) focus=false usable=false"); return
        }
        let focus = focusedElement(for: pid)
        if focus.element == nil, preparedEditorPIDs.remove(pid) != nil, let app = frontmost {
            // A renderer may restart without changing the editor's main PID.
            // Reinitialize for later observations. Capture is diagnostic only;
            // delivery always observes the current focus again.
            prepareEditorAccessibility(pid: pid, bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL)
        }
        if let element = focus.element {
            if let reason = inputTargetProblem(element) {
                targetCaptureReason = reason
            } else {
                targetElement = element; targetCaptureReason = ""
            }
        }
        appLog("Target captured: frontmost=\(frontmost?.bundleIdentifier ?? "unknown") pid=\(pid) focus=\(focus.element != nil) ax=\(focus.error.rawValue) source=\(focus.source) usable=\(targetElement != nil) reason=\(targetCaptureReason)")
    }

    /// Observe the current destination only; the start-of-recording target is diagnostic.
    func currentDeliveryFocus() -> DeliveryFocus {
        let app = NSWorkspace.shared.frontmostApplication
        guard let app = app else {
            return DeliveryFocus(bundleIdentifier: nil, pid: nil, axError: AXError.noValue.rawValue,
                                 focusAvailable: false, problem: NSLocalizedString("無法取得目前焦點", comment: ""),
                                 opaqueEditor: false, webShell: false)
        }
        let opaque = EditorAccessibilityPolicy.axOpaqueEditor(bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL)
        prepareEditorAccessibility(pid: app.processIdentifier, bundleIdentifier: app.bundleIdentifier, bundleURL: app.bundleURL)
        let focus = focusedElement(for: app.processIdentifier)
        guard let element = focus.element else {
            // No focused element is not a confirmed text field. Electron and
            // browser composers often look like this; do not paste into them.
            return DeliveryFocus(bundleIdentifier: app.bundleIdentifier, pid: app.processIdentifier,
                                 axError: focus.error.rawValue, focusAvailable: false,
                                 problem: NSLocalizedString("無法確認目前輸入位置", comment: ""), opaqueEditor: opaque, webShell: false)
        }
        let inspected = inspectFocusedElement(element)
        let webShell = opaque && inspected.problem != nil && InputTargetPolicy.isWebShell(inspected.role)
        return DeliveryFocus(bundleIdentifier: app.bundleIdentifier, pid: app.processIdentifier,
                             axError: focus.error.rawValue, focusAvailable: true,
                             problem: inspected.problem, opaqueEditor: opaque, webShell: webShell)
    }

    func startRecording() {
        guard !isRecording && !isTranscribing else { return }
        guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            self.showHUD(NSLocalizedString("請先允許麥克風權限", comment: ""), autoHideAfter: 2); return
        }
        guard backendReady else {
            ensureServerRunning()
            self.showHUD(NSLocalizedString("引擎尚未就緒，請稍後再試", comment: ""), autoHideAfter: 2); return
        }
        fallbackWindow?.close()
        gate.cancel()
        pendingPasteRequest = nil
        captureTarget()
        do {
            audioFileURL = try WAVRecordingStore(directory: ProjectPaths.voiceSamples).reserve()
        } catch {
            appLog("Recording file creation failed: \(error.localizedDescription)")
            showFailure(NSLocalizedString("無法儲存聲音樣本，未開始錄音", comment: "")); return
        }
        do {
            // Capture the high-resolution sample first. The server resamples only its
            // in-memory ASR input, leaving this archived WAV untouched.
            var preparationError: Error?
            for (rate, bits) in [(48000.0, 24), (48000.0, 16), (44100.0, 24), (44100.0, 16)] {
                do {
                    let recorder = try AVAudioRecorder(url: audioFileURL, settings: [
                        AVFormatIDKey: Int(kAudioFormatLinearPCM), AVSampleRateKey: rate,
                        AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: bits,
                        AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false
                    ])
                    recorder.isMeteringEnabled = true
                    guard recorder.prepareToRecord() else {
                        recorder.stop()
                        throw NSError(domain: "WhisperTyper", code: 2, userInfo: [NSLocalizedDescriptionKey: NSLocalizedString("錄音格式不支援", comment: "")])
                    }
                    audioRecorder = recorder
                    appLog("Recording format selected: rate=\(Int(rate)) bits=\(bits) channels=1 PCM")
                    break
                } catch { preparationError = error }
            }
            guard audioRecorder != nil else {
                throw preparationError ?? NSError(domain: "WhisperTyper", code: 2)
            }
            guard audioRecorder?.record() == true else {
                throw NSError(domain: "WhisperTyper", code: 1, userInfo: [NSLocalizedDescriptionKey: NSLocalizedString("無法開始錄音", comment: "")])
            }
        } catch {
            audioRecorder?.stop(); audioRecorder = nil
            // Remove only an empty reservation when recording never started.
            if (try? FileManager.default.attributesOfItem(atPath: audioFileURL.path)[.size] as? NSNumber)?.intValue == 0 {
                try? FileManager.default.removeItem(at: audioFileURL)
            }
            updateStatus(icon: "⚠️", text: NSLocalizedString("麥克風啟動失敗", comment: ""))
            self.showHUD(NSLocalizedString("錄音失敗，請檢查麥克風", comment: ""), autoHideAfter: 2); return
        }
        isRecording = true
        isToggleMode = false
        recordingStartedAt = Date()
        NSSound(named: "Tink")?.play()
        updateStatus(icon: "🔴", text: String(format: activationMode == .toggle ? NSLocalizedString("錄音中 · 再按 %@ 送出／Esc 取消", comment: "") : NSLocalizedString("錄音中 · 放開 %@ 送出／Esc 取消", comment: ""), shortcut.display))
        meterTimer?.invalidate()
        meterTimer = Timer.scheduledTimer(withTimeInterval: 0.15, repeats: true) { [weak self] _ in
            guard let self = self, self.isRecording else { return }
            self.audioRecorder?.updateMeters()
            let elapsed = Int(Date().timeIntervalSince(self.recordingStartedAt ?? Date()))
            let power = self.audioRecorder?.averagePower(forChannel: 0) ?? -60
            let level = max(0, min(6, Int((power + 55) / 8)))
            let meter = String(repeating: "▰", count: level) + String(repeating: "▱", count: 6 - level)
            self.showHUD(String(format: NSLocalizedString("🔴 %02d:%02d  %@  Esc 取消", comment: ""), elapsed / 60, elapsed % 60, meter))
            if elapsed >= 300 { self.stopRecordingAndTranscribe() }
        }
        self.showHUD(String(format: activationMode == .toggle ? NSLocalizedString("🔴 正在錄音 · 再按 %@ 送出", comment: "") : NSLocalizedString("🔴 正在錄音 · 放開 %@ 送出", comment: ""), shortcut.display))
    }

    @discardableResult
    func finishAudioRecording() -> TimeInterval {
        guard let recorder = audioRecorder else { return 0 }
        let duration = recorder.currentTime
        recorder.stop(); audioRecorder = nil
        appLog("Recording saved: file=\(audioFileURL.lastPathComponent) duration=\(String(format: "%.2f", duration))s")
        if let file = try? AVAudioFile(forReading: audioFileURL) {
            let format = file.fileFormat.streamDescription.pointee
            appLog("Saved WAV format: rate=\(Int(format.mSampleRate)) bits=\(format.mBitsPerChannel) channels=\(format.mChannelsPerFrame) frames=\(file.length)")
        }
        return duration
    }

    func stopRecordingAndTranscribe() {
        guard isRecording else { return }
        isRecording = false; isToggleMode = false
        meterTimer?.invalidate(); meterTimer = nil
        let duration = finishAudioRecording()
        if duration < 0.25 {
            ProjectPaths.removeTemporaryRecording(audioFileURL)
            updateStatus(icon: "🎙️", text: NSLocalizedString("錄音過短，已取消", comment: ""))
            self.showHUD(NSLocalizedString("錄音過短，已取消", comment: ""), autoHideAfter: 1); return
        }
        if let previous = lastRecordingURL, previous != audioFileURL { ProjectPaths.removeTemporaryRecording(previous) }
        lastRecordingURL = audioFileURL
        lastRecordingTarget = (targetPID, targetElement, targetCaptureReason)
        NSSound(named: "Pop")?.play()
        performTranscription()
    }

    @objc func toggleRecordingFromMenu() {
        if isRecording { stopRecordingAndTranscribe() }
        else { startRecording(); isToggleMode = isRecording }
    }

    @objc func cancelCurrent() {
        guard isRecording || isTranscribing || pendingPasteRequest != nil else { return }
        let wasRecording = isRecording
        if let id = gate.active { cancelBackend(id) }
        gate.cancel(); pendingPasteRequest = nil; transcriptionTask?.cancel(); transcriptionTask = nil
        finishAudioRecording()
        meterTimer?.invalidate(); meterTimer = nil
        isRecording = false; isTranscribing = false; isToggleMode = false; keyState.reset()
        if wasRecording { ProjectPaths.removeTemporaryRecording(audioFileURL) }
        updateStatus(icon: "🎙️", text: NSLocalizedString("本次輸入已取消", comment: ""))
        self.showHUD(NSLocalizedString("已取消，不會貼出文字", comment: ""), autoHideAfter: 1.5)
    }

    func cancelBackend(_ id: UUID) {
        var request = backendRequest(serverURL.deletingLastPathComponent().appendingPathComponent("cancel"))
        request.httpMethod = "POST"; request.timeoutInterval = 3
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: ["request_id": id.uuidString])
        networkSession.dataTask(with: request).resume()
    }

    func performTranscription() {
        guard !isRecording && !isTranscribing, let recording = lastRecordingURL else { return }
        if let target = lastRecordingTarget {
            targetPID = target.pid; targetElement = target.element; targetCaptureReason = target.reason
        }
        let id = gate.begin()
        let requestedMode = currentMode
        appLog("Transcription started: request=\(id) mode=\(requestedMode)")
        isTranscribing = true
        updateStatus(icon: "⚡", text: NSLocalizedString("辨識／整理中 · Esc 取消", comment: ""))
        self.showHUD(NSLocalizedString("⚡ 正在辨識／整理 · Esc 取消", comment: ""))
        var request = backendRequest(serverURL)
        request.httpMethod = "POST"; request.timeoutInterval = 120
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try? JSONSerialization.data(withJSONObject: [
            "wav_path": recording.path, "mode": requestedMode,
            "request_id": id.uuidString, "vocabulary": vocabulary
        ])
        transcriptionTask = networkSession.dataTask(with: request) { [weak self] data, response, error in
            DispatchQueue.main.async {
                guard let self = self, self.gate.accept(id) else { return }
                self.transcriptionTask = nil; self.isTranscribing = false
                guard error == nil, let data = data,
                      let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    self.showFailure(NSLocalizedString("連線失敗或逾時，錄音已保留可重試", comment: "")); return
                }
                guard (response as? HTTPURLResponse)?.statusCode == 200, json["success"] as? Bool == true else {
                    self.showFailure(json["error"] as? String ?? NSLocalizedString("辨識失敗，錄音可重試", comment: ""))
                    // A rejected key can be the root cause of a failed fallback; still tell the user.
                    self.noticeKeyRejected(json["key_rejected"] as? [String] ?? [], asrEngine: "local", polishEngine: "rules")
                    return
                }
                let text = json["text"] as? String ?? ""
                guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    self.showFailure(NSLocalizedString("未偵測到可辨識語音", comment: "")); return
                }
                self.latestRawText = json["raw_text"] as? String ?? text
                self.latestRequestID = id
                let latency = json["latency"] as? Double ?? 0
                let warning = json["refinement_warning"] as? String
                let asrEngine = json["asr_engine"] as? String ?? ""
                let rejected = json["key_rejected"] as? [String] ?? []
                let fallbackReason = rejected.contains("groq") ? NSLocalizedString("Groq 金鑰失效", comment: "") : NSLocalizedString("Groq 未回應", comment: "")
                let asrLabel = asrEngine.hasPrefix("groq") ? "Groq" : (asrEngine == "local(fallback)" ? String(format: NSLocalizedString("本機（%@）", comment: ""), fallbackReason) : (asrEngine == "local" ? NSLocalizedString("本機", comment: "") : ""))
                let polishEngine = json["polish_engine"] as? String ?? "none"
                let polishLabel = CustomPolish.engineLabel(polishEngine) ?? (polishEngine.hasPrefix("groq") ? "Groq Qwen" : (polishEngine == "deepseek" ? "DeepSeek" : (polishEngine == "rules" ? NSLocalizedString("規則", comment: "") : "")))
                let translateRequested = json["translate"] as? String
                let translated = json["translated"] as? Bool ?? false
                let translateLabel = translateRequested.flatMap { id in self.translateLanguages.first { $0.id == id }?.label }
                let translateFailed = translateRequested != nil && !translated && requestedMode == "ai"
                let engines = (asrLabel.isEmpty ? "" : String(format: NSLocalizedString("辨識 %@ · ", comment: ""), asrLabel)) + (polishLabel.isEmpty ? "" : String(format: NSLocalizedString("整理 %@ · ", comment: ""), polishLabel))
                    + (translated ? String(format: NSLocalizedString("翻成%@ · ", comment: ""), translateLabel ?? translateRequested ?? "") : "")
                self.latestDetail = engines + String(format: NSLocalizedString("%.2f 秒。", comment: ""), latency) + (warning ?? NSLocalizedString("原文與結果均已保留。", comment: ""))
                self.lastSentence.record(text: text)
                self.refreshLastSentenceRow()
                appLog("Engines: asr=\(asrEngine) polish=\(polishEngine) latency=\(latency)")
                appLog("Transcription accepted: request=\(id) mode=\(requestedMode) autoPaste=\(self.autoPaste)")
                if self.autoPaste {
                    self.deliver(text, requestID: id)
                } else {
                    self.showDeliveryFallback(text, requestID: id, reason: NSLocalizedString("自動輸入已關閉", comment: ""))
                }
                if translateFailed {  // after delivery: the HUD never takes focus from the target field
                    appLog("Translation failed; delivered Chinese: request=\(id)")
                    self.showHUD(NSLocalizedString("⚠️ 翻譯失敗，已送出中文", comment: ""), autoHideAfter: 3)
                }
                self.noticeKeyRejected(rejected, asrEngine: asrEngine, polishEngine: polishEngine)
            }
        }
        transcriptionTask?.resume()
    }

    /// Spec §4: a rejected key (401/403) must be told to the user, once per vendor per run.
    /// Shown after delivery so the modal alert never steals focus from the target text field.
    func noticeKeyRejected(_ vendors: [String], asrEngine: String, polishEngine: String) {
        let fresh = vendors.filter { !keyRejectionAlerted.contains($0) }
        for vendor in vendors {
            var info = keyInfo[vendor] ?? ProviderKeyInfo()
            info.present = true
            info.verified = false
            keyInfo[vendor] = info
        }
        if !vendors.isEmpty { refreshEngineUI() }  // window shows 被拒絕 even when not alerting again
        guard !fresh.isEmpty else { return }
        keyRejectionAlerted.formUnion(fresh)
        let lines = fresh.map { vendor -> String in
            let name = providerOptions.keys.first { $0.id == vendor }?.label ?? vendor
            let usedLocalASR = vendor == "groq" && asrEngine.hasPrefix("local")
            return String(format: NSLocalizedString("%@ 金鑰失效，", comment: ""), name) + (usedLocalASR ? NSLocalizedString("已改用本機辨識。", comment: "") : NSLocalizedString("已改用規則整理。", comment: ""))
        }
        appLog("Key rejected: \(fresh.joined(separator: ","))")
        showKeyRejectedAlert(lines.joined(separator: "\n"), attempt: 0)
    }

    func showKeyRejectedAlert(_ body: String, attempt: Int) {
        // Wait until delivery and any new recording are over; give up quietly after ~30 s.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { [weak self] in
            guard let self = self else { return }
            if self.isRecording || self.isTranscribing || self.pendingPasteRequest != nil {
                if attempt < 20 { self.showKeyRejectedAlert(body, attempt: attempt + 1) }
                return
            }
            let alert = NSAlert()
            alert.alertStyle = .warning
            alert.messageText = NSLocalizedString("金鑰失效", comment: "")
            alert.informativeText = body + NSLocalizedString("\n請到「服務與金鑰…」更換。", comment: "")
            alert.addButton(withTitle: NSLocalizedString("開啟服務與金鑰…", comment: ""))
            alert.addButton(withTitle: NSLocalizedString("稍後", comment: ""))
            NSApp.activate(ignoringOtherApps: true)
            if alert.runModal() == .alertFirstButtonReturn { self.showProviders() }
        }
    }

    func showFailure(_ message: String) {
        updateStatus(icon: "⚠️", text: message)
        self.showHUD("⚠️ " + String(message.prefix(28)), autoHideAfter: 3)
    }

    // MARK: - Results, vocabulary and recovery
    @objc func retryLastRecording() {
        guard !isRecording && !isTranscribing else { return }
        guard let url = lastRecordingURL, FileManager.default.fileExists(atPath: url.path) else {
            showFailure(NSLocalizedString("沒有可重試的錄音", comment: "")); return
        }
        // Keep recording diagnostics; delivery observes the current focus independently.
        performTranscription()
    }

    @objc func showLatestResult() {
        guard !latestText.isEmpty else { showFailure(String(format: NSLocalizedString("尚無辨識結果，可先按 %@ 錄音", comment: ""), shortcut.display)); return }
        resultWindow.display(raw: latestRawText, result: latestText, detail: latestDetail)
    }

    @objc func toggleAutoPaste() {
        let previous = autoPaste
        autoPaste.toggle()
        appLog("Auto paste toggled: \(previous ? "on" : "off")→\(autoPaste ? "on" : "off")")
        autoPasteItem.state = autoPaste ? .on : .off
        preferences.set(autoPaste, forKey: "autoPaste")
    }

    @objc func editVocabulary() {
        let alert = NSAlert()
        alert.messageText = NSLocalizedString("自訂詞彙", comment: "")
        alert.informativeText = NSLocalizedString("輸入人名或專有名詞，以逗號分隔（最多 100 個，每個 80 字）。這些詞排在詞彙檔（~/.config/whispertyper/vocabulary.txt）之前：最前面約 16 個詞當辨識提示，全部交給 AI 整理參考。結果仍需核對。", comment: "")
        let field = NSTextField(string: vocabulary.joined(separator: NSLocalizedString("、", comment: "")))
        field.frame = NSRect(x: 0, y: 0, width: 470, height: 55)
        alert.accessoryView = field
        alert.addButton(withTitle: NSLocalizedString("儲存", comment: "")); alert.addButton(withTitle: NSLocalizedString("取消", comment: ""))
        NSApp.activate(ignoringOtherApps: true)
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        // Separators accepted in every UI language: ASCII comma, fullwidth comma, ideographic comma, newline.
        vocabulary = Array(field.stringValue.components(separatedBy: CharacterSet(charactersIn: ",\u{FF0C}\u{3001}\n")).map { String($0.trimmingCharacters(in: .whitespacesAndNewlines).prefix(80)) }.filter { !$0.isEmpty }.prefix(100))
        UserDefaults.standard.set(vocabulary, forKey: "vocabulary")
    }

    @objc func clearRecentData() {
        guard !isRecording && !isTranscribing else { return }
        if let url = lastRecordingURL { ProjectPaths.removeTemporaryRecording(url) }
        lastRecordingURL = nil; lastRecordingTarget = nil; lastSentence.clear(); latestRawText = ""; latestDetail = ""; latestRequestID = nil
        targetPID = nil; targetElement = nil; gate.cancel(); pendingPasteRequest = nil
        resultWindow.close()
        fallbackWindow?.clear()
        refreshLastSentenceRow()
        updateStatus(icon: "🎙️", text: NSLocalizedString("最近結果與暫存錄音已清除", comment: ""))
    }

    func setClipboardText(_ text: String) -> Bool {
        deliveryPasteboard.setString(text, forType: .string)
    }

    @discardableResult
    func copyText(_ text: String) -> Bool {
        clipboardRestore?(); clipboardRestore = nil
        let pb = deliveryPasteboard
        // clearContents() empties the pasteboard before the new text is written.
        // A shortcut already posted would then race that gap, so an unchanged
        // result is left in place.
        if pb.string(forType: .string) == text {
            self.showHUD(NSLocalizedString("已複製，可直接按 ⌘V 貼上", comment: ""), autoHideAfter: 2)
            return true
        }
        let saved = (pb.pasteboardItems ?? []).map { item -> NSPasteboardItem in
            let copy = NSPasteboardItem()
            for type in item.types { if let data = item.data(forType: type) { copy.setData(data, forType: type) } }
            return copy
        }
        pb.clearContents()
        let copied = setClipboardText(text)
        if !copied {
            pb.clearContents()
            if !saved.isEmpty { pb.writeObjects(saved) }
        }
        self.showHUD(copied ? NSLocalizedString("已複製，可直接按 ⌘V 貼上", comment: "") : NSLocalizedString("未能複製，請在文字視窗重試", comment: ""), autoHideAfter: 2)
        return copied
    }

    func presentDeliveryFallback(text: String, reason: String, copied: Bool) {
        if fallbackWindow == nil {
            fallbackWindow = FallbackResultWindowController()
            fallbackWindow?.onCopy = { [weak self] text in self?.copyText(text) ?? false }
        }
        fallbackWindow?.display(text: text, reason: reason, copied: copied)
    }

    func showDeliveryFallback(_ text: String, requestID: UUID, reason: String, pasteDispatched: Bool = false, focus: DeliveryFocus? = nil) {
        guard gate.canDeliver(requestID) else { return }
        if pendingPasteRequest == requestID { pendingPasteRequest = nil }
        if focus?.isSecure == true { lastSentence.recordSecure(); refreshLastSentenceRow() }  // password field: the menu row hides it
        let copied = copyText(text)
        latestDetail += String(format: pasteDispatched ? NSLocalizedString(" 已送出貼上，但無法確認輸入欄位：%@。%@", comment: "") : NSLocalizedString(" 自動輸入未送出：%@。%@", comment: ""), reason, copied ? NSLocalizedString("已複製到剪貼簿。", comment: "") : NSLocalizedString("未能複製。", comment: ""))
        updateStatus(icon: "📄", text: copied ? NSLocalizedString("已複製到剪貼簿 · 可直接貼上", comment: "") : NSLocalizedString("辨識文字已顯示 · 請按複製重試", comment: ""))
        presentDeliveryFallback(text: text, reason: reason, copied: copied)
        appLog("Delivery fallback: request=\(requestID) \((focus ?? currentDeliveryFocus()).logIdentity) dispatched=\(pasteDispatched) fallback=true copied=\(copied) reason=\(reason)")
    }

    func pasteManually(_ text: String) {
        guard !isRecording && !isTranscribing, let id = latestRequestID else {
            showFailure(NSLocalizedString("沒有可貼上的結果，請使用複製", comment: "")); return
        }
        resultWindow.window?.orderOut(nil)
        NSApp.hide(nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in
            self?.deliver(text, requestID: id)
        }
    }

    /// Handles a committed or secure IMK outcome. Returns false when the caller must keep falling back.
    private func finishIMKDelivery(_ outcome: IMKCommitResult, text: String, requestID: UUID) -> Bool {
        if outcome == .committed {
            if pendingPasteRequest == requestID { pendingPasteRequest = nil }
            appLog("IMK delivery committed: request=\(requestID)")
            updateStatus(icon: "🎙️", text: NSLocalizedString("已由系統輸入法送出 · 最近結果可找回", comment: ""))
            showHUD(NSLocalizedString("✓ 已送出文字", comment: ""), autoHideAfter: 1.3)
            return true
        }
        if outcome == .secure {
            if pendingPasteRequest == requestID { pendingPasteRequest = nil }
            let front = NSWorkspace.shared.frontmostApplication
            let secureFocus = DeliveryFocus(
                bundleIdentifier: front?.bundleIdentifier,
                pid: front?.processIdentifier,
                axError: 0,
                focusAvailable: true,
                problem: InputTargetPolicy.secureReason,
                opaqueEditor: false,
                webShell: false
            )
            showDeliveryFallback(text, requestID: requestID, reason: InputTargetPolicy.secureReason, focus: secureFocus)
            return true
        }
        return false
    }

    // MARK: - Current-focus delivery (clipboard keeps the result; restore only when a request is cancelled before paste)
    func deliver(_ text: String, requestID: UUID) {
        guard gate.canDeliver(requestID) else { return }
        pendingPasteRequest = requestID
        clipboardRestore?(); clipboardRestore = nil

        let bundle = frontmostBundleIdentifier()
        let route = DeliveryRoute.firstChoice(bundleIdentifier: bundle)
        appLog("Delivery route=\(route == .pasteFirst ? "pasteFirst" : "imkFirst") bundle=\(bundle ?? "unknown")")
        if route == .imkFirst {
            let imkOutcome = attemptIMKDelivery(text)
            guard gate.canDeliver(requestID) else {
                if pendingPasteRequest == requestID { pendingPasteRequest = nil }
                return
            }
            if finishIMKDelivery(imkOutcome, text: text, requestID: requestID) { return }
            appLog("IMK delivery outcome=\(imkOutcome.rawValue): request=\(requestID), falling back to AX+paste")
        }

        let pb = deliveryPasteboard
        let saved = (pb.pasteboardItems ?? []).map { item -> NSPasteboardItem in
            let copy = NSPasteboardItem()
            for type in item.types { if let data = item.data(forType: type) { copy.setData(data, forType: type) } }
            return copy
        }
        pb.clearContents()
        guard setClipboardText(text) else {
            if !saved.isEmpty { pb.writeObjects(saved) }
            showDeliveryFallback(text, requestID: requestID, reason: NSLocalizedString("無法準備貼上剪貼簿", comment: "")); return
        }
        let changeCount = pb.changeCount
        let restore: () -> Void = {
            guard pb.changeCount == changeCount else { return }
            pb.clearContents()
            if !saved.isEmpty { pb.writeObjects(saved) }
        }
        clipboardRestore = restore
        // Let the pasteboard publish before other apps read it. The destination
        // is whatever has focus after this wait, not the app focused at start.
        // After a shortcut is posted the pasteboard must stay untouched: a later
        // clearContents() can win the race and the target pastes nothing.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.08) { [weak self] in
            guard let self = self else { restore(); return }
            guard self.gate.canDeliver(requestID) else {
                restore()
                if self.pendingPasteRequest == requestID { self.pendingPasteRequest = nil }
                return
            }
            let focus = self.currentDeliveryFocus()
            if self.pendingPasteRequest == requestID { self.pendingPasteRequest = nil }
            switch DeliveryPolicy.action(for: focus) {
            case .fallback:
                self.clipboardRestore = nil
                if route == .pasteFirst {
                    // Paste-first app but the field is not verifiable: give the clipboard back and let IMK try.
                    restore()
                    let imkOutcome = self.attemptIMKDelivery(text)
                    guard self.gate.canDeliver(requestID) else { return }
                    if self.finishIMKDelivery(imkOutcome, text: text, requestID: requestID) { return }
                    appLog("IMK delivery outcome=\(imkOutcome.rawValue) after paste-first fallback: request=\(requestID)")
                }
                self.showDeliveryFallback(text, requestID: requestID, reason: focus.problem ?? NSLocalizedString("無法確認可編輯欄位", comment: ""), focus: focus)
            case .pasteVerified:
                guard self.postPasteShortcut() else {
                    self.clipboardRestore = nil
                    self.showDeliveryFallback(text, requestID: requestID, reason: NSLocalizedString("無法送出貼上按鍵", comment: ""), focus: focus)
                    return
                }
                // Keep the result. Do not restore the previous clipboard and do not
                // clear it to "confirm" the copy; either one races the shortcut.
                self.clipboardRestore = nil
                appLog("Paste shortcut dispatched: request=\(requestID) \(focus.logIdentity) dispatched=true fallback=false verified=true")
                self.updateStatus(icon: "🎙️", text: NSLocalizedString("已送出貼上 · 最近結果可找回", comment: ""))
                self.showHUD(NSLocalizedString("已送出貼上，最近結果可找回", comment: ""), autoHideAfter: 1.5)
            }
        }
    }

    @objc func testTranscription() {
        checkServerHealth { [weak self] ready in
            DispatchQueue.main.async {
                self?.updateStatus(icon: ready ? "🎙️" : "⏳", text: ready ? NSLocalizedString("引擎已就緒", comment: "") : NSLocalizedString("引擎尚未就緒，請稍後再試", comment: ""))
                self?.showHUD(ready ? NSLocalizedString("✓ 引擎已就緒", comment: "") : NSLocalizedString("引擎尚未就緒", comment: ""), autoHideAfter: 2)
            }
        }
    }

    @objc func openAccessibilitySettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
    }
    
    /// Hand off to reload.sh (own session, so launchd's cleanup of this job cannot kill it),
    /// then quit; the script stops the server, rebuilds if mac/ changed, and reopens the app.
    @objc func reloadApp() {
        guard !isRecording && !isTranscribing else { NSSound.beep(); return }
        let script = ProjectPaths.root.appendingPathComponent("reload.sh").path
        guard FileManager.default.isExecutableFile(atPath: script) else {
            showFailure(NSLocalizedString("找不到 reload.sh，無法重啟", comment: "")); return
        }
        var attr: posix_spawnattr_t? = nil
        posix_spawnattr_init(&attr)
        posix_spawnattr_setflags(&attr, Int16(POSIX_SPAWN_SETSID))
        var pid: pid_t = 0
        var argv: [UnsafeMutablePointer<CChar>?] = [strdup(script), strdup(String(getpid())), nil]
        let rc = posix_spawn(&pid, script, nil, &attr, &argv, environ)
        posix_spawnattr_destroy(&attr)
        argv.forEach { free($0) }
        guard rc == 0 else {
            appLog("Reload helper failed to start: errno=\(rc)")
            showFailure(NSLocalizedString("無法啟動重啟程序", comment: "")); return
        }
        appLog("Reload requested: helper pid=\(pid)")
        quitApp()
    }

    @objc func quitApp() {
        isTerminating = true
        if let proc = serverProcess, proc.isRunning {
            proc.terminationHandler = nil
            proc.terminate()
        }
        NSApplication.shared.terminate(nil)
    }
    
    // MARK: - Configurable keyboard input
    func setupGlobalNSEventMonitor() {
        let types: NSEvent.EventTypeMask = [.keyDown, .keyUp, .flagsChanged]
        if globalMonitor == nil {
            globalMonitor = NSEvent.addGlobalMonitorForEvents(matching: types) { [weak self] event in
                guard let self = self, self.eventTap == nil, let cgEvent = event.cgEvent else { return }
                _ = self.handleKeyEvent(type: cgEvent.type, event: cgEvent)
            }
        }
        if localMonitor == nil {
            localMonitor = NSEvent.addLocalMonitorForEvents(matching: types) { [weak self] event in
                guard let self = self, self.eventTap == nil, let cgEvent = event.cgEvent else { return event }
                return self.handleKeyEvent(type: cgEvent.type, event: cgEvent) ? nil : event
            }
        }
    }

    func setupEventTap() {
        guard eventTap == nil else { return }
        let eventMask = (1 << CGEventType.keyDown.rawValue) | (1 << CGEventType.keyUp.rawValue) | (1 << CGEventType.flagsChanged.rawValue)
        let pointer = Unmanaged.passUnretained(self).toOpaque()
        guard let tap = CGEvent.tapCreate(tap:.cghidEventTap,place:.headInsertEventTap,options:.defaultTap,eventsOfInterest:CGEventMask(eventMask),callback: { _, type, event, refcon in
            guard let refcon = refcon else { return Unmanaged.passUnretained(event) }
            let app = Unmanaged<AppDelegate>.fromOpaque(refcon).takeUnretainedValue()
            if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
                if let tap = app.eventTap { CGEvent.tapEnable(tap:tap,enable:true) }
                DispatchQueue.main.async {
                    app.keyState.reset()
                    app.hardwareKeyDown = false
                    if app.activationMode == .hold && app.isRecording { app.cancelCurrent() }
                }
                return Unmanaged.passUnretained(event)
            }
            return app.handleKeyEvent(type:type,event:event) ? nil : Unmanaged.passUnretained(event)
        },userInfo:pointer) else {
            appLog("Keyboard event tap unavailable; checking permissions")
            return
        }
        eventTap = tap
        let source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault,tap,0)
        runLoopSource = source
        CFRunLoopAddSource(CFRunLoopGetCurrent(),source,.commonModes)
        CGEvent.tapEnable(tap:tap,enable:true)
        appLog("Configured keyboard event tap active")
        self.showHUD(String(format: NSLocalizedString("快捷鍵已啟用：%@", comment: ""), shortcut.display),autoHideAfter:2)
    }

    func handleKeyEvent(type:CGEventType,event:CGEvent) -> Bool {
        guard event.getIntegerValueField(.eventSourceUserData) != Self.pasteEventTag else { return false }
        guard settingsWindow?.isCapturing != true else { return false }
        let code = UInt16(event.getIntegerValueField(.keyboardEventKeycode))
        let flags = event.flags.rawValue
        if code == 53 && type == .keyDown && (isRecording || isTranscribing || pendingPasteRequest != nil) {
            DispatchQueue.main.async { [weak self] in self?.cancelCurrent() }
            return true
        }
        guard code == shortcut.keyCode else { return false }
        if shortcut.isModifierOnly {
            guard type == .flagsChanged else { return false }
            let down = shortcut.isPhysicallyDown(flags:flags)
            if down && !shortcut.matchesPress(keyCode:code,flags:flags) { return false }
            guard down != hardwareKeyDown else { return false }
            hardwareKeyDown = down
            queueHotkey(down:down,repeated:false)
            // Preserve modifier state for the OS and other applications.
            return false
        }
        guard type == .keyDown || type == .keyUp else { return false }
        if type == .keyDown {
            if hardwareKeyDown { return true }
            guard shortcut.matchesPress(keyCode:code,flags:flags) else { return false }
            hardwareKeyDown = true
        } else {
            guard hardwareKeyDown else { return false }
            hardwareKeyDown = false
        }
        queueHotkey(down:type == .keyDown,repeated:event.getIntegerValueField(.keyboardEventAutorepeat) != 0)
        return true
    }

    func queueHotkey(down:Bool,repeated:Bool) {
        let binding = shortcut
        DispatchQueue.main.async { [weak self] in
            guard let self = self, self.shortcut == binding, self.settingsWindow?.isCapturing != true else { return }
            let action = self.keyState.handle(down:down,repeated:repeated,recording:self.isRecording,busy:self.isTranscribing || self.pendingPasteRequest != nil,mode:self.activationMode)
            if action == .start { self.startRecording() }
            else if action == .stop { self.stopRecordingAndTranscribe() }
        }
    }
}

// AppKit routes standard text-editing shortcuts through the main menu even
// for an accessory/menu-bar app. Without it, result fields can accept typing
// while Command+A/V/Z silently do nothing.
func installApplicationMenu() {
    let menu = NSMenu()
    let application = NSMenuItem()
    let applicationMenu = NSMenu(title: "WhisperTyper")
    applicationMenu.addItem(withTitle: NSLocalizedString("結束 WhisperTyper", comment: ""), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
    application.submenu = applicationMenu
    menu.addItem(application)
    let edit = NSMenuItem(title: NSLocalizedString("編輯", comment: ""), action: nil, keyEquivalent: "")
    let editMenu = NSMenu(title: NSLocalizedString("編輯", comment: ""))
    editMenu.addItem(withTitle: NSLocalizedString("復原", comment: ""), action: Selector(("undo:")), keyEquivalent: "z")
    let redo = editMenu.addItem(withTitle: NSLocalizedString("重做", comment: ""), action: Selector(("redo:")), keyEquivalent: "z")
    redo.keyEquivalentModifierMask = [.command, .shift]
    editMenu.addItem(.separator())
    editMenu.addItem(withTitle: NSLocalizedString("剪下", comment: ""), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
    editMenu.addItem(withTitle: NSLocalizedString("複製", comment: ""), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
    editMenu.addItem(withTitle: NSLocalizedString("貼上", comment: ""), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
    editMenu.addItem(withTitle: NSLocalizedString("全選", comment: ""), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
    edit.submenu = editMenu
    menu.addItem(edit)
    NSApp.mainMenu = menu
}

// Entry Point
#if HOTKEY_ADAPTER_TEST
runHotkeyAdapterTests()
#elseif PIPELINE_TEST
runPipelineTests()
#else
let app = NSApplication.shared
installApplicationMenu()
let delegate = AppDelegate()
app.delegate = delegate
app.run()

#endif
