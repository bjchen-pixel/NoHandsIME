import Cocoa

// Exercises production networking callbacks and delivery scheduling. No global
// keyboard events are posted; only a private test pasteboard is used.
private final class StubHTTP: URLProtocol {
    static var handler: (URLRequest) -> (Double, Int, [String: Any]) = { _ in (0, 200, [:]) }
    static var transportError: Error?
    static var rawBody: Data?
    private var pending: DispatchWorkItem?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    static func body(_ request: URLRequest) -> [String: Any] {
        var data = request.httpBody ?? Data()
        if let stream = request.httpBodyStream {
            stream.open(); defer { stream.close() }
            var buffer = [UInt8](repeating: 0, count: 1024)
            while stream.hasBytesAvailable {
                let count = stream.read(&buffer, maxLength: buffer.count)
                if count <= 0 { break }
                data.append(buffer, count: count)
            }
        }
        return (try? JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }
    override func startLoading() {
        let (delay, status, body) = Self.handler(request)
        let error = Self.transportError
        let rawBody = Self.rawBody
        let task = DispatchWorkItem { [weak self] in
            guard let self = self else { return }
            if let error = error { self.client?.urlProtocol(self, didFailWithError: error); return }
            self.client?.urlProtocol(self, didReceive: HTTPURLResponse(url: self.request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
            self.client?.urlProtocol(self, didLoad: rawBody ?? (try! JSONSerialization.data(withJSONObject: body)))
            self.client?.urlProtocolDidFinishLoading(self)
        }
        pending = task
        DispatchQueue.global().asyncAfter(deadline: .now() + delay, execute: task)
    }
    override func stopLoading() { pending?.cancel() }
}

private final class PipelineApp: AppDelegate {
    let board = NSPasteboard(name: .init("WhisperTyper-Audit-" + UUID().uuidString))
    var blockReason: String?
    var statuses: [String] = []
    var pasted: [String] = []
    var simulatePasteFailure = false
    var simulateClipboardFailure = false
    var fallbackPresentations: [(text: String, reason: String, copied: Bool)] = []
    override var deliveryPasteboard: NSPasteboard { board }
    override func presentDeliveryFallback(text: String, reason: String, copied: Bool) {
        fallbackPresentations.append((text, reason, copied))
    }
    var currentPID: pid_t = 222
    var currentBundle = "org.example.current"
    var pastedPIDs: [pid_t] = []
    var opaqueEditor = false
    var webShell = false
    /// nil keeps the default: an element was found. Set false when Accessibility returned no element.
    var focusAvailableOverride: Bool?
    var clipboardWrites = 0
    var changeCountAtDispatch: Int?
    var focusQueries = 0
    var serverLaunches = 0
    override func launchServer() { serverLaunches += 1 }
    var imkAvailableStub = false
    var imkResultStub: IMKCommitResult = .unavailable
    var imkCommittedTexts: [String] = []
    var imkAttempts = 0
    /// Runs inside attemptIMKDelivery, e.g. to cancel the request mid-attempt.
    var imkAttemptHook: (() -> Void)?
    var frontmostBundleStub: String? = "org.example.current"
    override func frontmostBundleIdentifier() -> String? { frontmostBundleStub }
    override func imkDeliveryAvailable() -> Bool { imkAvailableStub }
    override func attemptIMKDelivery(_ text: String) -> IMKCommitResult {
        imkAttempts += 1
        imkAttemptHook?()
        if imkResultStub == .committed { imkCommittedTexts.append(text) }
        return imkResultStub
    }
    override func currentDeliveryFocus() -> DeliveryFocus {
        focusQueries += 1
        return DeliveryFocus(bundleIdentifier: currentBundle, pid: currentPID, axError: blockReason == nil ? 0 : -25212,
                             focusAvailable: focusAvailableOverride ?? true, problem: blockReason,
                             opaqueEditor: opaqueEditor, webShell: webShell)
    }
    override func updateStatus(icon: String, text: String) { statuses.append(text) }
    override func showHUD(_ text: String, autoHideAfter: TimeInterval? = nil) {}
    override func refreshShortcutUI() {}
    override func setClipboardText(_ text: String) -> Bool {
        clipboardWrites += 1
        return simulateClipboardFailure ? false : super.setClipboardText(text)
    }
    override func postPasteShortcut() -> Bool {
        guard !simulatePasteFailure else { return false }
        changeCountAtDispatch = board.changeCount
        pasted.append(board.string(forType: .string) ?? "")
        pastedPIDs.append(currentPID)
        return true
    }
}

private final class FocusProbeApp: AppDelegate {
    var responses: [(AXError, AXUIElement?)] = []
    var calls = 0
    override func readFocusedAttribute(_ element: AXUIElement) -> (AXError, AXUIElement?) {
        let response = responses[calls]; calls += 1; return response
    }
}

private final class EditorAccessibilityProbe: AppDelegate {
    let probeLock = NSLock()
    var requests: [(pid_t, Bool)] = []
    var response: AXError = .success
    var delay: TimeInterval = 0
    override func requestEditorAccessibility(pid: pid_t, bundleIdentifier: String?) -> AXError {
        probeLock.lock()
        requests.append((pid, Thread.isMainThread))
        let error = response; let pause = delay
        probeLock.unlock()
        if pause > 0 { Thread.sleep(forTimeInterval: pause) }
        return error
    }
    func observedRequests() -> [(pid_t, Bool)] {
        probeLock.lock(); defer { probeLock.unlock() }
        return requests
    }
}

func runPipelineTests() {
    _ = NSApplication.shared
    var passed = 0
    func drain(_ seconds: Double = 0.15) { RunLoop.main.run(until: Date().addingTimeInterval(seconds)) }
    func waitFor(_ predicate: () -> Bool) {
        let deadline = Date().addingTimeInterval(3)
        while !predicate() && Date() < deadline { drain(0.01) }
        precondition(predicate(), "Asynchronous operation timed out")
    }
    func check(_ name: String, _ body: () -> Void) { body(); passed += 1; print("✓ \(name)") }
    let suite = "WhisperTyper-Audit-" + UUID().uuidString
    let prefs = UserDefaults(suiteName: suite)!
    defer { prefs.removePersistentDomain(forName: suite) }
    func makeApp() -> PipelineApp {
        let app = PipelineApp()
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [StubHTTP.self]
        app.networkSession = URLSession(configuration: config)
        app.preferences = prefs
        app.currentMode = "clean"; app.autoPaste = true
        app.shortcut = .defaultBinding; app.activationMode = .toggle
        app.cleanModeItem = NSMenuItem(); app.aiModeItem = NSMenuItem(); app.rawModeItem = NSMenuItem()
        app.lastRecordingURL = URL(fileURLWithPath: "/tmp/whispertyper-synthetic-test.wav")
        app.board.clearContents(); app.board.setString("原剪貼簿", forType: .string)
        StubHTTP.transportError = nil; StubHTTP.rawBody = nil
        StubHTTP.handler = { request in
            let body = StubHTTP.body(request)
            return (0, 200, ["success": true, "text": "測試 API 123。", "raw_text": "嗯，測試 API 123。", "mode": body["mode"] ?? "clean"])
        }
        return app
    }
    for mode in ["clean", "ai", "raw"] {
        check("\(mode): first request delivers automatically without switching modes") {
            let app = makeApp(); app.currentMode = mode
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.pasted == ["測試 API 123。"])
            precondition(app.latestRawText == "嗯，測試 API 123。" && app.fallbackPresentations.isEmpty)
            precondition(app.board.string(forType: .string) == "測試 API 123。", "result must stay on the system clipboard")
        }
    }
    check("Delayed health response cannot overwrite selected mode; selection persists") {
        let app = makeApp(); var completed = false
        StubHTTP.handler = { _ in (0.12, 200, ["status": "ready", "api_version": 2, "mode": "raw"]) }
        app.checkServerHealth { ready in precondition(ready && app.backendReady); completed = true }
        app.switchMode("ai")
        waitFor { completed }
        precondition(app.currentMode == "ai" && app.aiModeItem.state == .on)
        precondition(ProcessingMode.restored(prefs.string(forKey: "processingMode")) == "ai")
        app.switchMode("invalid"); precondition(app.currentMode == "ai")
    }
    check("Switching mode during decode affects the next request only") {
        let app = makeApp(); var received: String?
        StubHTTP.handler = { request in
            if request.url!.path == "/transcribe" {
                let body = StubHTTP.body(request)
                received = body["mode"] as? String
                return (0.08, 200, ["success": true, "text": "原模式結果", "raw_text": "原模式結果"])
            }
            return (0, 200, ["success": true])
        }
        app.performTranscription(); app.switchMode("ai")
        waitFor { !app.isTranscribing }; drain()
        precondition(received == "clean" && app.currentMode == "ai" && app.pasted == ["原模式結果"])
        app.clipboardRestore?()
    }
    for reason in ["輸入框焦點已改變", "無法取得焦點（AX -25212）"] {
        check("Unconfirmed native focus does not paste and keeps a copied fallback: \(reason)") {
            let app = makeApp(); app.blockReason = reason; app.focusAvailableOverride = false
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.pasted.isEmpty && app.latestDetail.contains(reason))
            precondition(app.board.string(forType: .string) == app.latestText)
            precondition(app.fallbackPresentations.count == 1 && app.fallbackPresentations[0].copied)
            precondition(app.clipboardWrites == 1, "Fallback must not clear and rewrite an already published result")
        }
    }
    check("Known secure field never receives a paste and gets a copy instead") {
        let app = makeApp(); app.blockReason = InputTargetPolicy.secureReason
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
        precondition(app.lastSentence.isSecure && app.lastSentence.copyPayload == nil && !app.lastSentence.isClickable, "Menu row: password field is hidden and not copyable")
        precondition(app.lastSentence.title == "上一句：（密碼欄，不顯示）")
    }
    check("Auto input disabled preserves result without posting") {
        let app = makeApp(); app.autoPaste = false
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(!app.lastSentence.isSecure && app.lastSentence.copyPayload == app.latestText && app.lastSentence.title == "上一句：" + LastSentenceState.preview(app.latestText), "Non-password fallback: the row shows the text and copies it")
        precondition(app.pasted.isEmpty && app.latestDetail.contains("自動輸入已關閉"))
        precondition(app.board.string(forType: .string) == app.latestText && app.fallbackPresentations.count == 1)
    }
    check("Confirmed non-editor acquired during the clipboard delay does not paste") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("不可送出", requestID: id)
        app.blockReason = "目前焦點不是可確認的文字輸入框"
        app.focusAvailableOverride = true
        drain()
        precondition(app.pasted.isEmpty && app.pendingPasteRequest == nil)
        precondition(app.board.string(forType: .string) == "不可送出" && app.fallbackPresentations.count == 1)
        precondition(app.clipboardWrites == 1)
    }
    check("Cancel during clipboard delay cannot paste late text") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("不可送出", requestID: id); app.cancelCurrent(); drain()
        precondition(app.pasted.isEmpty && app.board.string(forType: .string) == "原剪貼簿")
    }
    check("Cancel during HTTP response suppresses result and paste") {
        let app = makeApp()
        StubHTTP.handler = { _ in (0.1, 200, ["success": true, "text": "晚到結果"]) }
        app.performTranscription(); app.cancelCurrent(); drain(0.3)
        precondition(!app.isTranscribing && app.latestText.isEmpty && app.pasted.isEmpty)
    }
    check("New recording generation invalidates a queued paste") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("舊結果", requestID: id); _ = app.gate.begin(); drain()
        precondition(app.pasted.isEmpty && app.board.string(forType: .string) == "原剪貼簿")
    }
    check("An old paste callback cannot disarm cancellation of a newer pending paste") {
        let app = makeApp(); let old = app.gate.begin(); precondition(app.gate.accept(old))
        app.deliver("舊結果", requestID: old); drain(0.04)
        let newer = app.gate.begin(); precondition(app.gate.accept(newer))
        app.deliver("新結果", requestID: newer); drain(0.055)
        precondition(app.pendingPasteRequest == newer, "Old callback erased newer pending paste")
        app.cancelCurrent(); drain()
        precondition(app.pasted.isEmpty && app.board.string(forType: .string) == "原剪貼簿")
    }
    check("Delivered result stays on the system clipboard (no restore of the old clipboard)") {
        let app = makeApp(); let html = Data("<b>原文</b>".utf8)
        app.board.setData(html, forType: .html)
        let id = app.gate.begin(); precondition(app.gate.accept(id)); app.deliver("新文", requestID: id)
        drain(1.7)
        precondition(app.pasted == ["新文"] && app.board.string(forType: .string) == "新文")
        precondition(app.clipboardRestore == nil)
    }
    check("Delivered editable result stays on the clipboard and does not open a fallback window") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("已貼上的結果", requestID: id); drain(1.7)
        precondition(app.pasted == ["已貼上的結果"] && app.fallbackPresentations.isEmpty)
        precondition(app.board.string(forType: .string) == "已貼上的結果" && app.clipboardRestore == nil)
        precondition(app.clipboardWrites == 1 && app.changeCountAtDispatch == app.board.changeCount)
    }
    check("Clipboard copied by another app after delivery is never touched") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("新文", requestID: id); drain()
        app.board.clearContents(); app.board.setString("稍後複製的內容", forType: .string)
        drain(1.6); precondition(app.board.string(forType: .string) == "稍後複製的內容")
    }
    check("Paste dispatch failure copies the result and displays it immediately") {
        let app = makeApp(); app.simulatePasteFailure = true
        let id = app.gate.begin(); precondition(app.gate.accept(id)); app.deliver("新文", requestID: id); drain()
        precondition(app.pasted.isEmpty && app.fallbackPresentations.last!.reason.contains("無法送出貼上"))
        precondition(app.board.string(forType: .string) == "新文" && app.fallbackPresentations.last!.copied)
    }
    for response: [String: Any] in [["success": false, "error": "模型測試錯誤"], ["success": true, "text": "  "], [:]] {
        check("Error/empty/invalid response recovers without delivery") {
            let app = makeApp(); StubHTTP.handler = { _ in (0, 200, response) }
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.pasted.isEmpty && app.latestText.isEmpty)
            precondition(app.lastRecordingURL != nil)
        }
    }
    check("HTTP failure cannot deliver text even with a success-shaped body") {
        let app = makeApp(); StubHTTP.handler = { _ in (0, 503, ["success": true, "text": "不應貼出的錯誤回應"]) }
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty && app.latestText.isEmpty)
    }
    check("Connection timeout recovers and retains audio for retry") {
        let app = makeApp(); StubHTTP.transportError = URLError(.timedOut)
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty && app.latestText.isEmpty && app.lastRecordingURL != nil)
        precondition(app.statuses.last!.contains("連線失敗或逾時"))
    }
    check("Malformed JSON never reaches the paste path") {
        let app = makeApp(); StubHTTP.rawBody = Data("not JSON".utf8)
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty && app.latestText.isEmpty)
    }
    check("Repeated submission while busy creates only one request and one paste") {
        let app = makeApp(); var requests = 0
        StubHTTP.handler = { _ in requests += 1; return (0.08, 200, ["success": true, "text": "單次結果"]) }
        app.performTranscription(); app.performTranscription(); app.performTranscription()
        waitFor { !app.isTranscribing }; drain()
        precondition(requests == 1 && app.pasted == ["單次結果"])
        app.clipboardRestore?()
    }
    check("Health failure and legacy API never mark backend ready") {
        for body: [String: Any] in [["status": "warming", "api_version": 2], ["status": "ready", "api_version": 1]] {
            let app = makeApp(); var completed = false
            StubHTTP.handler = { _ in (0, 200, body) }
            app.checkServerHealth { ready in precondition(!ready && !app.backendReady); completed = true }
            waitFor { completed }
        }
        let app = makeApp(); var completed = false; app.backendReady = true
        StubHTTP.transportError = URLError(.cannotConnectToHost)
        app.checkServerHealth { ready in precondition(!ready && !app.backendReady && !app.backendAvailable); completed = true }
        waitFor { completed }
    }
    check("Retry after failure gets a new request ID and uses the newly selected mode") {
        let app = makeApp()
        let audio = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".wav")
        try! Data().write(to: audio)
        defer { try? FileManager.default.removeItem(at: audio) }
        app.lastRecordingURL = audio
        var ids: [String] = []; var modes: [String] = []
        StubHTTP.handler = { request in
            let body = StubHTTP.body(request)
            ids.append(body["request_id"] as! String); modes.append(body["mode"] as! String)
            return ids.count == 1 ? (0, 503, ["success": false, "error": "暫時失敗"]) : (0, 200, ["success": true, "text": "重試成功"])
        }
        app.performTranscription(); waitFor { !app.isTranscribing }
        app.currentMode = "ai"; app.retryLastRecording(); waitFor { !app.isTranscribing }; drain()
        precondition(ids.count == 2 && ids[0] != ids[1] && modes == ["clean", "ai"])
        precondition(app.pasted == ["重試成功"])
        app.clipboardRestore?()
    }
    check("Retry restores capture diagnostics without using them as the delivery destination") {
        let app = makeApp(); app.targetPID = 222
        app.lastRecordingTarget = (111, nil, "原錄音位置")
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.targetPID == 111 && app.targetCaptureReason == "原錄音位置")
        app.clipboardRestore?()
    }
    check("Generated paste events cannot trigger a Command-only or Command+V recording shortcut") {
        let app = makeApp(); let events = app.pasteShortcutEvents()!
        precondition(events.map { $0.getIntegerValueField(.keyboardEventKeycode) } == [55, 9, 9, 55])
        precondition(events.map { $0.type } == [.flagsChanged, .keyDown, .keyUp, .flagsChanged])
        precondition(events.map { $0.flags.contains(.maskCommand) } == [true, true, true, false])
        for binding in [KeyBinding(keyCode: 55, modifiers: 0, keyLabel: "左 Command"), KeyBinding(keyCode: 9, modifiers: 0x100000, keyLabel: "V")] {
            app.shortcut = binding
            for event in events {
                precondition(event.getIntegerValueField(.eventSourceUserData) == AppDelegate.pasteEventTag)
                precondition(!app.handleKeyEvent(type: event.type, event: event))
            }
            drain(); precondition(!app.hardwareKeyDown && !app.keyState.isDown && !app.isRecording)
        }
    }
    check("Invalid saved modes fall back to clean") {
        precondition(ProcessingMode.restored(nil) == "clean")
        precondition(ProcessingMode.restored("invalid") == "clean")
    }
    check("Saved shortcut and activation mode round-trip through isolated preferences") {
        let app = makeApp()
        let binding = KeyBinding(keyCode: 40, modifiers: 0xC0000, keyLabel: "K")
        precondition(app.applyHotkeySettings(binding, mode: .hold))
        precondition(app.shortcut == binding && app.activationMode == .hold)
        let restored = try! JSONDecoder().decode(KeyBinding.self, from: prefs.data(forKey: "recordingShortcut")!)
        precondition(restored == binding && ActivationMode(rawValue: prefs.string(forKey: "activationMode")!) == .hold)
    }
    check("Settings opened while idle cannot change a shortcut once a recording has started") {
        let app = makeApp(); app.isRecording = true
        precondition(!app.applyHotkeySettings(KeyBinding.presets[1], mode: .hold))
        precondition(app.shortcut == .defaultBinding && app.activationMode == .toggle)
        app.isRecording = false
        let id = app.gate.begin(); precondition(app.gate.accept(id)); app.pendingPasteRequest = id
        precondition(!app.applyHotkeySettings(KeyBinding.presets[1], mode: .hold))
        app.pendingPasteRequest = nil; app.isTranscribing = true
        precondition(!app.applyHotkeySettings(KeyBinding.presets[1], mode: .hold))
    }
    check("App focus is preferred; system focus fallback must match the original app PID") {
        let pid = ProcessInfo.processInfo.processIdentifier
        let element = AXUIElementCreateApplication(pid)
        let app = FocusProbeApp(); app.responses = [(.success, element)]
        precondition(app.focusedElement(for: pid).source == "app" && app.calls == 1)
        let fallback = FocusProbeApp(); fallback.responses = [(.noValue, nil), (.success, element)]
        precondition(fallback.focusedElement(for: pid).source == "system" && fallback.calls == 2)
        let wrongApp = FocusProbeApp(); wrongApp.responses = [(.noValue, nil), (.success, element)]
        precondition(wrongApp.focusedElement(for: pid + 1).element == nil)
        let unavailable = FocusProbeApp(); unavailable.responses = [(.cannotComplete, nil), (.noValue, nil)]
        precondition(unavailable.focusedElement(for: pid).error == .cannotComplete)
    }
    check("Permanent WAV survives short recording, cancellation and clearing recent data") {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-permanent-test-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = WAVRecordingStore(directory: directory)
        let saved = try! store.reserve()
        let bytes = Data("saved sample".utf8)
        try! bytes.write(to: saved)
        let app = makeApp(); app.audioFileURL = saved; app.lastRecordingURL = saved
        app.isRecording = true
        app.stopRecordingAndTranscribe() // no recorder: exercises the too-short cleanup branch
        precondition(try! Data(contentsOf: saved) == bytes)
        app.isRecording = true; app.cancelCurrent()
        precondition(try! Data(contentsOf: saved) == bytes)
        app.clearRecentData()
        precondition(app.lastRecordingURL == nil && (try! Data(contentsOf: saved)) == bytes)
    }
    check("Editor accessibility initialization is scoped to VS Code and runs off the main thread") {
        let app = EditorAccessibilityProbe()
        app.prepareEditorAccessibility(pid: 100, bundleIdentifier: "com.apple.TextEdit")
        app.prepareEditorAccessibility(pid: 101, bundleIdentifier: "now.typeless.desktop")
        app.prepareEditorAccessibility(pid: 102, bundleIdentifier: nil)
        precondition(app.observedRequests().isEmpty && app.preparingEditorPIDs.isEmpty)
        app.prepareEditorAccessibility(pid: 103, bundleIdentifier: "com.microsoft.VSCode")
        app.prepareEditorAccessibility(pid: 103, bundleIdentifier: "com.microsoft.VSCode")
        waitFor { app.preparedEditorPIDs.contains(103) }
        app.prepareEditorAccessibility(pid: 103, bundleIdentifier: "com.microsoft.VSCode")
        precondition(app.observedRequests().count == 1)
        precondition(app.observedRequests().allSatisfy { !$0.1 })
    }
    check("Restarted editor gets fresh accessibility initialization; terminated PID is forgotten") {
        let app = EditorAccessibilityProbe()
        app.prepareEditorAccessibility(pid: 110, bundleIdentifier: "com.microsoft.VSCode")
        waitFor { app.preparedEditorPIDs.contains(110) }
        app.forgetEditorAccessibility(pid: 110)
        app.prepareEditorAccessibility(pid: 111, bundleIdentifier: "com.microsoft.VSCode")
        waitFor { app.preparedEditorPIDs.contains(111) }
        precondition(!app.preparedEditorPIDs.contains(110) && app.observedRequests().map { $0.0 } == [110, 111])
    }
    check("Failed accessibility initialization can retry, including VS Code Insiders") {
        let app = EditorAccessibilityProbe(); app.response = .cannotComplete
        app.prepareEditorAccessibility(pid: 120, bundleIdentifier: "com.microsoft.VSCodeInsiders")
        waitFor { app.preparingEditorPIDs[120] == nil }
        precondition(!app.preparedEditorPIDs.contains(120))
        app.response = .success
        app.prepareEditorAccessibility(pid: 120, bundleIdentifier: "com.microsoft.VSCodeInsiders")
        waitFor { app.preparedEditorPIDs.contains(120) }
        precondition(app.observedRequests().count == 2)
    }
    check("Late initialization result cannot resurrect a terminated editor PID") {
        let app = EditorAccessibilityProbe(); app.delay = 0.1
        app.prepareEditorAccessibility(pid: 130, bundleIdentifier: "com.microsoft.VSCode")
        waitFor { !app.observedRequests().isEmpty }
        app.forgetEditorAccessibility(pid: 130)
        drain(0.2)
        precondition(!app.preparedEditorPIDs.contains(130) && app.preparingEditorPIDs[130] == nil)
    }
    check("Fallback remains copied after old automatic clipboard restoration fires") {
        let app = makeApp(); let old = app.gate.begin(); precondition(app.gate.accept(old))
        app.deliver("舊自動貼上", requestID: old); drain()
        let newer = app.gate.begin(); precondition(app.gate.accept(newer))
        app.showDeliveryFallback("保留的新結果", requestID: newer, reason: "找不到輸入框")
        drain(1.7)
        precondition(app.board.string(forType: .string) == "保留的新結果")
        precondition(app.fallbackPresentations.count == 1 && app.fallbackPresentations[0].text == "保留的新結果")
    }
    check("Cancelled or superseded result cannot copy text or display a fallback") {
        let app = makeApp(); let old = app.gate.begin(); precondition(app.gate.accept(old))
        app.gate.cancel()
        app.showDeliveryFallback("已取消", requestID: old, reason: "焦點遺失")
        let newer = app.gate.begin(); precondition(app.gate.accept(newer))
        app.showDeliveryFallback("過期", requestID: old, reason: "焦點遺失")
        precondition(app.board.string(forType: .string) == "原剪貼簿" && app.fallbackPresentations.isEmpty)
    }
    check("Clipboard failure still displays full text without claiming it was copied") {
        let app = makeApp(); app.simulateClipboardFailure = true
        let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.showDeliveryFallback("需要手動複製的完整結果", requestID: id, reason: "找不到輸入框")
        precondition(app.fallbackPresentations.last!.text == "需要手動複製的完整結果" && !app.fallbackPresentations.last!.copied)
        precondition(app.board.string(forType: .string) == "原剪貼簿")
        app.simulateClipboardFailure = false
        precondition(app.copyText("需要手動複製的完整結果"))
        precondition(app.board.string(forType: .string) == "需要手動複製的完整結果")
    }
    check("Clipboard preparation failure cannot dispatch an unrelated paste") {
        let app = makeApp(); app.simulateClipboardFailure = true
        let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("新文字", requestID: id); drain()
        precondition(app.pasted.isEmpty && app.pendingPasteRequest == nil)
        precondition(app.fallbackPresentations.count == 1 && !app.fallbackPresentations[0].copied)
        precondition(app.board.string(forType: .string) == "原剪貼簿")
    }
    check("Fallback panel cannot become key/main, so it preserves the destination's typing focus") {
        let panel = FallbackResultWindowController()
        precondition(!panel.window!.canBecomeKey && !panel.window!.canBecomeMain)
        precondition(!panel.window!.isVisible)
        panel.clear()
    }
    check("Other Electron apps initialize accessibility without changing Typeless") {
        let bundle = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-Electron-test-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: bundle) }
        try! FileManager.default.createDirectory(at: bundle.appendingPathComponent("Contents/Frameworks/Electron Framework.framework"), withIntermediateDirectories: true)
        let app = EditorAccessibilityProbe()
        app.prepareEditorAccessibility(pid: 140, bundleIdentifier: "org.example.electron", bundleURL: bundle)
        waitFor { app.preparedEditorPIDs.contains(140) }
        app.prepareEditorAccessibility(pid: 141, bundleIdentifier: "now.typeless.desktop", bundleURL: bundle)
        precondition(app.observedRequests().count == 1)
        precondition(!EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.apple.TextEdit", bundleURL: nil))
    }
    check("Electron plist metadata detects renamed frameworks and preserves exclusions") {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-Bundles-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        func bundle(_ name: String, electron: Bool) -> URL {
            let url = root.appendingPathComponent(name + ".app")
            try! FileManager.default.createDirectory(at: url.appendingPathComponent("Contents/Frameworks/Codex Framework.framework"), withIntermediateDirectories: true)
            var info: [String: Any] = ["CFBundleIdentifier": "org.example." + name]
            if electron { info["ElectronAsarIntegrity"] = [:] as [String: Any] }
            let data = try! PropertyListSerialization.data(fromPropertyList: info, format: .xml, options: 0)
            try! data.write(to: url.appendingPathComponent("Contents/Info.plist"))
            return url
        }
        let electron = bundle("RenamedElectron", electron: true)
        let native = bundle("Native", electron: false)
        precondition(EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.openai.codex", bundleURL: electron), "Renamed Electron framework must initialize via plist key")
        precondition(!EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.apple.TextEdit", bundleURL: native))
        for id in ["now.typeless.desktop", "com.local.whispertyper"] {
            precondition(!EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: id, bundleURL: electron))
        }
        for id in ["com.microsoft.VSCode", "com.microsoft.VSCodeInsiders"] {
            precondition(EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: id, bundleURL: nil))
        }
        let app = EditorAccessibilityProbe()
        app.prepareEditorAccessibility(pid: 142, bundleIdentifier: "com.openai.codex", bundleURL: electron)
        waitFor { app.preparedEditorPIDs.contains(142) }
        precondition(app.observedRequests().count == 1 && !app.observedRequests()[0].1)
    }
    check("Switching apps and fields uses the current destination, never the start target") {
        let app = makeApp(); app.targetPID = 111; app.targetElement = nil
        app.targetCaptureReason = "開始時沒有欄位"
        let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("目前位置", requestID: id)
        app.currentPID = 333; app.currentBundle = "org.example.new"
        drain()
        precondition(app.pasted == ["目前位置"] && app.pastedPIDs == [333])
        precondition(app.fallbackPresentations.isEmpty && app.targetPID == 111)
        let log = try! String(contentsOf: URL(fileURLWithPath: "/tmp/whispertyper-tests.log"), encoding: .utf8)
        precondition(log.contains("frontmost=org.example.new pid=333") && log.contains("dispatched=true fallback=false"))
    }
    check("A password field acquired during the paste delay blocks dispatch") {
        let app = makeApp(); let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("保留的結果", requestID: id)
        app.blockReason = InputTargetPolicy.secureReason; drain()
        precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
        precondition(app.board.string(forType: .string) == "保留的結果")
    }
    check("Auto paste toggle logs both transitions and persists the displayed state") {
        let app = makeApp()
        app.autoPasteItem = NSMenuItem()
        let logURL = URL(fileURLWithPath: "/tmp/whispertyper-tests.log")
        let before = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        app.toggleAutoPaste()
        precondition(!app.autoPaste && app.autoPasteItem.state == .off && !prefs.bool(forKey: "autoPaste"))
        app.toggleAutoPaste()
        precondition(app.autoPaste && app.autoPasteItem.state == .on && prefs.bool(forKey: "autoPaste"))
        let added = String((try! String(contentsOf: logURL, encoding: .utf8)).dropFirst(before.count))
        precondition(added.contains("Auto paste toggled: on→off"), "Disabling auto paste must log the transition")
        precondition(added.contains("Auto paste toggled: off→on"))
        precondition(added.split(separator: "\n").count == 2)
    }
    check("Text inputs/custom editors are accepted; buttons, windows and secure fields fall back") {
        for role in ["AXTextField", "AXTextArea", "AXComboBox"] {
            precondition(InputTargetPolicy.blockReason(role: role, subrole: nil, supportsTextSelection: false) == nil)
        }
        precondition(InputTargetPolicy.blockReason(role: "AXGroup", subrole: nil, supportsTextSelection: true) == nil)
        for role in ["AXButton", "AXWindow", "AXList", "AXWebArea"] {
            precondition(InputTargetPolicy.blockReason(role: role, subrole: nil, supportsTextSelection: false) != nil)
        }
        precondition(InputTargetPolicy.blockReason(role: "AXTextField", subrole: "AXSecureTextField", supportsTextSelection: true) != nil)
        precondition(InputTargetPolicy.blockReason(role: nil, subrole: nil, supportsTextSelection: false) != nil)
        precondition(InputTargetPolicy.blockReason(role: "AXTextField", subrole: nil, supportsTextSelection: false, valueSettable: false) == InputTargetPolicy.readonlyReason)
        precondition(InputTargetPolicy.blockReason(role: "AXStaticText", subrole: nil, supportsTextSelection: true) == InputTargetPolicy.readonlyReason)
        precondition(InputTargetPolicy.blockReason(role: "AXTextArea", subrole: nil, supportsTextSelection: false, valueSettable: true) == nil)
        precondition(InputTargetPolicy.blockReason(role: "AXWebArea", subrole: nil, supportsTextSelection: true) != nil)
        precondition(InputTargetPolicy.isWebShell("AXWebArea") && !InputTargetPolicy.isWebShell("AXTextArea") && !InputTargetPolicy.isWebShell("AXButton"))
    }
    func sampleFocus(available: Bool, problem: String?, electron: Bool, web: Bool) -> DeliveryFocus {
        DeliveryFocus(bundleIdentifier: "org.example", pid: 1, axError: available ? 0 : -25212,
                      focusAvailable: available, problem: problem, opaqueEditor: electron, webShell: web)
    }
    check("Delivery policy: only a confirmed editable caret pastes; unknown and web documents do not") {
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: nil, electron: false, web: false)) == .pasteVerified)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: nil, electron: true, web: false)) == .pasteVerified)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: false, problem: "無法確認目前輸入位置", electron: true, web: false)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: "目前焦點不是可確認的文字輸入框", electron: true, web: true)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: false, problem: "無法確認目前輸入位置", electron: false, web: false)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: false, problem: "無法取得目前焦點", electron: false, web: false)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: "目前焦點不是可確認的文字輸入框", electron: true, web: false)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: "目前焦點不是可確認的文字輸入框", electron: false, web: true)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: InputTargetPolicy.secureReason, electron: true, web: true)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: true, problem: InputTargetPolicy.readonlyReason, electron: false, web: false)) == .fallback)
        precondition(DeliveryPolicy.action(for: sampleFocus(available: false, problem: InputTargetPolicy.secureReason, electron: true, web: false)) == .fallback)
        for id in ["com.google.Chrome", "com.google.Chrome.canary", "com.apple.Safari", "com.apple.SafariTechnologyPreview", "company.thebrowser.Browser", "org.mozilla.firefox", "com.microsoft.edgemac"] {
            precondition(EditorAccessibilityPolicy.isBrowser(id), id)
            precondition(EditorAccessibilityPolicy.axOpaqueEditor(bundleIdentifier: id, bundleURL: nil), id)
        }
        precondition(EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.google.Chrome", bundleURL: nil))
        precondition(EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.google.Chrome.canary", bundleURL: nil))
        precondition(!EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "com.apple.Safari", bundleURL: nil))
        precondition(!EditorAccessibilityPolicy.needsInitialization(bundleIdentifier: "org.mozilla.firefox", bundleURL: nil))
        precondition(EditorAccessibilityPolicy.usesChromiumAccessibility("com.google.Chrome"))
        precondition(EditorAccessibilityPolicy.usesChromiumAccessibility("com.google.Chrome.canary"))
        precondition(!EditorAccessibilityPolicy.usesChromiumAccessibility("com.apple.Safari"))
        precondition(!EditorAccessibilityPolicy.usesChromiumAccessibility("org.mozilla.firefox"))
        for id in ["com.apple.finder", "com.apple.TextEdit", "com.local.whispertyper", "now.typeless.desktop"] {
            precondition(!EditorAccessibilityPolicy.isBrowser(id), id)
            precondition(!EditorAccessibilityPolicy.axOpaqueEditor(bundleIdentifier: id, bundleURL: nil), id)
        }
    }
    check("Confirmed editable focus, including an AX-visible Electron field, pastes once without a fallback window") {
        let app = makeApp(); app.opaqueEditor = true
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted == ["測試 API 123。"] && app.fallbackPresentations.isEmpty)
        precondition(app.clipboardWrites == 1 && app.changeCountAtDispatch == app.board.changeCount)
        let log = try! String(contentsOf: URL(fileURLWithPath: "/tmp/whispertyper-tests.log"), encoding: .utf8)
        precondition(log.contains("dispatched=true fallback=false verified=true"))
    }
    check("AX-unavailable Electron or browser target does not paste and shows the text") {
        let app = makeApp()
        app.opaqueEditor = true
        app.focusAvailableOverride = false
        app.blockReason = "無法確認目前輸入位置"
        let logURL = URL(fileURLWithPath: "/tmp/whispertyper-tests.log")
        let before = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty && app.changeCountAtDispatch == nil)
        precondition(app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].text == app.latestText && app.fallbackPresentations[0].copied)
        precondition(app.fallbackPresentations[0].reason.contains("無法確認目前輸入位置"))
        precondition(app.board.string(forType: .string) == app.latestText && app.clipboardWrites == 1)
        let added = String((try! String(contentsOf: logURL, encoding: .utf8)).dropFirst(before.count))
        precondition(added.contains("opaque=true") && added.contains("Delivery fallback"))
        precondition(!added.contains("Paste shortcut dispatched"))
    }
    check("Electron web document is not a paste target") {
        let app = makeApp()
        app.opaqueEditor = true
        app.webShell = true
        app.focusAvailableOverride = true
        app.blockReason = "目前焦點不是可確認的文字輸入框"
        let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("網頁文件", requestID: id); drain()
        precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].text == "網頁文件" && app.board.string(forType: .string) == "網頁文件")
        precondition(app.clipboardWrites == 1)
    }
    check("Electron button and a native web area do not receive a paste") {
        for electron in [true, false] {
            let app = makeApp()
            app.opaqueEditor = electron
            app.webShell = !electron
            app.focusAvailableOverride = true
            app.blockReason = "目前焦點不是可確認的文字輸入框"
            let id = app.gate.begin(); precondition(app.gate.accept(id))
            app.deliver("不該貼到按鈕", requestID: id); drain()
            precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
            precondition(app.board.string(forType: .string) == "不該貼到按鈕")
        }
    }
    check("Secure field inside an Electron app never receives the unverified paste") {
        let app = makeApp()
        app.opaqueEditor = true
        app.focusAvailableOverride = false
        app.blockReason = InputTargetPolicy.secureReason
        let id = app.gate.begin(); precondition(app.gate.accept(id))
        app.deliver("密碼框文字", requestID: id); drain()
        precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].reason == InputTargetPolicy.secureReason)
        precondition(app.board.string(forType: .string) == "密碼框文字")
    }
    check("Focus switching during the clipboard delay follows the destination at dispatch") {
        let blocked = makeApp(); let blockedID = blocked.gate.begin(); precondition(blocked.gate.accept(blockedID))
        blocked.deliver("不該貼", requestID: blockedID)
        blocked.currentPID = 404
        blocked.currentBundle = "com.apple.finder"
        blocked.blockReason = "目前焦點不是可確認的文字輸入框"
        blocked.focusAvailableOverride = true
        drain()
        precondition(blocked.pasted.isEmpty && blocked.fallbackPresentations.count == 1)
        precondition(blocked.board.string(forType: .string) == "不該貼" && blocked.targetPID == nil)

        let electron = makeApp(); let electronID = electron.gate.begin(); precondition(electron.gate.accept(electronID))
        electron.deliver("不該盲貼", requestID: electronID)
        electron.currentPID = 505
        electron.currentBundle = "com.openai.chat"
        electron.opaqueEditor = true
        electron.focusAvailableOverride = false
        electron.blockReason = "無法確認目前輸入位置"
        drain()
        precondition(electron.pasted.isEmpty && electron.fallbackPresentations.count == 1)
        precondition(electron.fallbackPresentations[0].text == "不該盲貼")
        precondition(electron.board.string(forType: .string) == "不該盲貼" && electron.clipboardWrites == 1)
    }
    check("No editable target preserves the recognized text and shows fallback without pasting") {
        let app = makeApp()
        app.focusAvailableOverride = false
        app.blockReason = "無法確認目前輸入位置"
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted.isEmpty)
        precondition(app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].text == "測試 API 123。")
        precondition(app.fallbackPresentations[0].reason.contains("無法確認目前輸入位置") && app.fallbackPresentations[0].copied)
        precondition(app.board.string(forType: .string) == "測試 API 123。" && app.clipboardWrites == 1)
        precondition(app.imkAttempts == 1, "IMK-first apps must not retry IMK after the AX fallback")
    }
    check("All platforms use the same shared delivery acceptance cases") {
        let url = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
            .appendingPathComponent("shared/DELIVERY_CASES.json")
        let cases = try! JSONSerialization.jsonObject(with: Data(contentsOf: url)) as! [[String: Any]]
        for item in cases {
            let kind = item["focus"] as! String
            let editable = kind == "editable"
            let problem: String? = editable ? nil : (kind == "password" || kind == "secure" ? InputTargetPolicy.secureReason : "無法確認可編輯欄位")
            let focus = sampleFocus(available: editable, problem: problem, electron: false, web: kind == "web_document")
            precondition((DeliveryPolicy.action(for: focus) == .pasteVerified) == (item["paste"] as! Bool), kind)
        }
    }
    check("IMK committed delivery succeeds without AX focus scan, clipboard touch, or Cmd+V") {
        let app = makeApp()
        app.imkAvailableStub = true
        app.imkResultStub = .committed
        app.opaqueEditor = true
        app.focusAvailableOverride = false
        app.blockReason = "無法確認目前輸入位置"
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.imkCommittedTexts == ["測試 API 123。"])
        precondition(app.pasted.isEmpty && app.fallbackPresentations.isEmpty)
        precondition(app.focusQueries == 0, "IMK commit must not trigger AX focus scans")
        precondition(app.clipboardWrites == 0 && app.board.string(forType: .string) == "原剪貼簿")
    }
    check("IMK secure outcome goes straight to fallback window and never falls back to Cmd+V paste") {
        let app = makeApp()
        app.imkAvailableStub = true
        app.imkResultStub = .secure
        // Even if AX mistakenly thought the field was editable, secure IMK must never paste.
        app.blockReason = nil
        app.focusAvailableOverride = true
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.imkCommittedTexts.isEmpty && app.pasted.isEmpty)
        precondition(app.focusQueries == 0, "IMK secure must not run AX fallback classification")
        precondition(app.lastSentence.isSecure && app.lastSentence.copyPayload == nil && app.lastSentence.title == "上一句：（密碼欄，不顯示）", "IMK secure: the menu row hides the sentence")
        precondition(app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].reason == InputTargetPolicy.secureReason)
        precondition(app.board.string(forType: .string) == "測試 API 123。")
    }
    check("IMK non-committed outcomes (noFocus, unavailable, error) fall back to AX+paste path") {
        for outcome in [IMKCommitResult.noFocus, .unavailable, .error] {
            let app = makeApp()
            app.imkResultStub = outcome
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.pasted == ["測試 API 123。"] && app.fallbackPresentations.isEmpty)
        }
    }
    check("Paste-first app with verified focus pastes once and never tries IMK") {
        let app = makeApp()
        app.frontmostBundleStub = "com.apple.Notes"
        app.imkAvailableStub = true
        app.imkResultStub = .committed
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        precondition(app.pasted == ["測試 API 123。"])
        precondition(app.imkAttempts == 0 && app.fallbackPresentations.isEmpty)
    }
    func pasteFirstUnverified(_ result: IMKCommitResult) -> PipelineApp {
        let app = makeApp()
        app.frontmostBundleStub = "com.apple.Terminal"
        app.imkAvailableStub = true
        app.imkResultStub = result
        app.blockReason = "無法確認目前輸入位置"
        app.focusAvailableOverride = false
        app.performTranscription(); waitFor { !app.isTranscribing }; drain()
        return app
    }
    check("Paste-first app with unverifiable focus falls to IMK; committed restores the clipboard and shows no fallback") {
        let app = pasteFirstUnverified(.committed)
        precondition(app.imkCommittedTexts == ["測試 API 123。"] && app.imkAttempts == 1)
        precondition(app.pasted.isEmpty && app.fallbackPresentations.isEmpty)
        precondition(app.board.string(forType: .string) == "原剪貼簿")
    }
    check("Paste-first app with unverifiable focus and IMK secure shows the secure fallback and never pastes") {
        let app = pasteFirstUnverified(.secure)
        precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
        precondition(app.fallbackPresentations[0].reason == InputTargetPolicy.secureReason)
    }
    check("Paste-first app with unverifiable focus and IMK unavailable, noFocus or error shows the AX fallback") {
        for outcome in [IMKCommitResult.unavailable, .noFocus, .error] {
            let app = pasteFirstUnverified(outcome)
            precondition(app.pasted.isEmpty && app.fallbackPresentations.count == 1)
            precondition(app.fallbackPresentations[0].reason.contains("無法確認目前輸入位置"))
            precondition(app.imkAttempts == 1)
        }
    }
    check("Cancelling during an IMK-first attempt delivers nothing, whatever the IMK outcome") {
        for outcome in [IMKCommitResult.unavailable, .secure, .committed] {
            let app = makeApp()
            app.imkAvailableStub = true
            app.imkResultStub = outcome
            app.imkAttemptHook = { [unowned app] in app.gate.cancel() }
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.imkAttempts == 1)
            precondition(app.pasted.isEmpty && app.fallbackPresentations.isEmpty)
            precondition(app.board.string(forType: .string) == "原剪貼簿")
            precondition(!app.statuses.contains { $0.contains("已由系統輸入法送出") }, "cancelled request must not report success")
        }
    }
    check("Cancelling during the paste-first IMK retry delivers nothing, whatever the IMK outcome") {
        for outcome in [IMKCommitResult.unavailable, .secure, .committed] {
            let app = makeApp()
            app.frontmostBundleStub = "com.apple.Terminal"
            app.imkAvailableStub = true
            app.imkResultStub = outcome
            app.blockReason = "無法確認目前輸入位置"
            app.focusAvailableOverride = false
            app.imkAttemptHook = { [unowned app] in app.gate.cancel() }
            app.performTranscription(); waitFor { !app.isTranscribing }; drain()
            precondition(app.imkAttempts == 1)
            precondition(app.pasted.isEmpty && app.fallbackPresentations.isEmpty)
            precondition(app.board.string(forType: .string) == "原剪貼簿")
            precondition(!app.statuses.contains { $0.contains("已由系統輸入法送出") }, "cancelled request must not report success")
        }
    }
    check("captureTarget skips early AX queries when IMK delivery is available") {
        let app = makeApp()
        app.imkAvailableStub = true
        app.captureTarget()
        precondition(app.targetCaptureReason == "" && app.preparingEditorPIDs.isEmpty)
    }
    check("Backend health poll detects mid-session server crash and relaunches automatically") {
        let app = makeApp()
        app.backendReady = true
        app.backendAvailable = true
        StubHTTP.transportError = URLError(.cannotConnectToHost)
        app.pollBackendHealth()
        waitFor { !app.backendReady && app.serverLaunches == 1 }
        precondition(app.statuses.last?.contains("正在啟動辨識引擎") == true)
    }
    check("Menu item validation dims unavailable actions and enables them when actionable") {
        let app = makeApp()
        let cancelItem = NSMenuItem(title: "取消", action: #selector(AppDelegate.cancelCurrent), keyEquivalent: "")
        let latestItem = NSMenuItem(title: "最近結果", action: #selector(AppDelegate.showLatestResult), keyEquivalent: "")
        precondition(!app.validateMenuItem(cancelItem))
        precondition(!app.validateMenuItem(latestItem))
        app.isRecording = true
        precondition(app.validateMenuItem(cancelItem))
        app.isRecording = false
        app.latestText = "有結果"
        precondition(app.validateMenuItem(latestItem))
    }
    print("PASS: \(passed) production-pipeline scenarios (isolated transport, focus and paste dispatch; no hardware/microphone simulation claimed)")
}
