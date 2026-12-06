import Cocoa
import Carbon
import Darwin

enum MacIMKConstants {
    static let parentID = "com.whispertyper.inputmethod.WhisperTyper"
    static let modeID = "com.whispertyper.inputmethod.WhisperTyper.mode"
    static let bundleName = "WhisperTyperIM.app"

    static var bundleURL: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Input Methods", isDirectory: true)
            .appendingPathComponent(bundleName, isDirectory: true)
    }

    static var socketPath: String {
        let dir = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("WhisperTyper", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return dir.appendingPathComponent("imk.sock").path
    }
}

private enum MacIMKBackendError: Error {
    case sourceNotFound(String)
    case selectFailed(OSStatus)
    case socketFailed
    case commitRejected(String)
}

final class MacIMKBackend: IMKCommitBackend {
    var shouldAbortWait: (() -> Bool)?
    private var preSwitchSeq: Int = 0
    private var targetFrontApp: NSRunningApplication?

    private lazy var bounceWindow: NSWindow = {
        let w = NSWindow(
            contentRect: NSRect(x: -10000, y: -10000, width: 1, height: 1),
            styleMask: [.borderless],
            backing: .buffered,
            defer: false
        )
        w.alphaValue = 0.0
        w.isReleasedWhenClosed = false
        w.collectionBehavior = [.canJoinAllSpaces, .stationary, .ignoresCycle]
        return w
    }()

    private func spinRunLoop(_ seconds: Double) {
        RunLoop.current.run(until: Date(timeIntervalSinceNow: seconds))
    }

    private func stringProp(_ src: TISInputSource, _ key: CFString) -> String {
        guard let ptr = TISGetInputSourceProperty(src, key) else { return "" }
        return Unmanaged<CFString>.fromOpaque(ptr).takeUnretainedValue() as String
    }

    private func boolProp(_ src: TISInputSource, _ key: CFString) -> Bool {
        guard let ptr = TISGetInputSourceProperty(src, key) else { return false }
        return CFBooleanGetValue(Unmanaged<CFBoolean>.fromOpaque(ptr).takeUnretainedValue())
    }

    private func findSource(_ sourceID: String, includeAll: Bool) -> TISInputSource? {
        let list = (TISCreateInputSourceList(nil, includeAll)?.takeRetainedValue() as? [TISInputSource]) ?? []
        return list.first { stringProp($0, kTISPropertyInputSourceID) == sourceID }
    }

    private func configuredPasteOnly() -> Bool {
        let cfgPath = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".config/whispertyper/config").path
        guard let text = try? String(contentsOfFile: cfgPath, encoding: .utf8) else { return false }
        for rawLine in text.split(whereSeparator: \.isNewline) {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.isEmpty || line.hasPrefix("#") { continue }
            let parts = line.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
            if parts.count == 2 && parts[0] == "delivery" && parts[1].lowercased() == "paste" {
                return true
            }
        }
        return false
    }

    private func sendSocket(_ payload: [String: Any], timeoutMs: Int = 250) -> [String: Any]? {
        let sockPath = MacIMKConstants.socketPath
        let bytes = sockPath.utf8CString
        guard bytes.count <= 103 else { return nil }

        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return nil }
        defer { close(fd) }

        var tv = timeval(tv_sec: timeoutMs / 1000, tv_usec: __darwin_suseconds_t((timeoutMs % 1000) * 1000))
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))

        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        withUnsafeMutablePointer(to: &addr.sun_path) { ptr in
            let raw = UnsafeMutableRawPointer(ptr).assumingMemoryBound(to: CChar.self)
            for i in 0..<bytes.count { raw[i] = bytes[i] }
        }
        let connected = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockPtr in
                connect(fd, sockPtr, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard connected == 0,
              let reqData = try? JSONSerialization.data(withJSONObject: payload) else {
            return nil
        }
        var out = reqData
        out.append(0x0A)
        let written = out.withUnsafeBytes { write(fd, $0.baseAddress, out.count) }
        guard written > 0 else { return nil }

        var buf = [UInt8](repeating: 0, count: 16384)
        let n = read(fd, &buf, buf.count - 1)
        guard n > 0,
              let obj = (try? JSONSerialization.jsonObject(with: Data(buf[0..<n]))) as? [String: Any] else {
            return nil
        }
        return obj
    }

    /// Forces macOS TSM/IMKInputSession on `app` to bind the newly selected input source.
    private func flushTSMInputSession(for app: NSRunningApplication) {
        bounceWindow.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)
        let d1 = CFAbsoluteTimeGetCurrent() + 0.08
        while !bounceWindow.isKeyWindow && CFAbsoluteTimeGetCurrent() < d1 {
            spinRunLoop(0.002)
        }
        spinRunLoop(0.004)
        bounceWindow.orderOut(nil)
        if #available(macOS 14.0, *) {
            NSApplication.shared.yieldActivation(to: app)
            app.activate()
        } else {
            app.activate(options: [.activateIgnoringOtherApps])
        }
        let d2 = CFAbsoluteTimeGetCurrent() + 0.08
        while !app.isActive && CFAbsoluteTimeGetCurrent() < d2 {
            spinRunLoop(0.002)
        }
    }

    private func isReadyInTIS() -> Bool {
        let parentOK = findSource(MacIMKConstants.parentID, includeAll: true)
            .map { boolProp($0, kTISPropertyInputSourceIsEnabled) } ?? false
        let modeOK = findSource(MacIMKConstants.modeID, includeAll: false) != nil
        return parentOK && modeOK
    }

    private func ensureParentAndModeEnabled() -> Bool {
        if isReadyInTIS() { return true }
        let bundleURL = MacIMKConstants.bundleURL
        _ = TISRegisterInputSource(bundleURL as CFURL)
        spinRunLoop(0.10)
        if let mode = findSource(MacIMKConstants.modeID, includeAll: true) {
            _ = TISEnableInputSource(mode)
        }
        if let parent = findSource(MacIMKConstants.parentID, includeAll: true) {
            _ = TISEnableInputSource(parent)
        }
        let deadline = CFAbsoluteTimeGetCurrent() + 0.60
        while CFAbsoluteTimeGetCurrent() < deadline {
            if isReadyInTIS() { return true }
            spinRunLoop(0.03)
        }
        return isReadyInTIS()
    }

    func ensureRegisteredAndRunning() {
        guard !configuredPasteOnly() else { return }
        let bundleURL = MacIMKConstants.bundleURL
        guard FileManager.default.fileExists(atPath: bundleURL.path) else { return }
        _ = ensureParentAndModeEnabled()

        if sendSocket(["cmd": "status"], timeoutMs: 80) == nil {
            let cfg = NSWorkspace.OpenConfiguration()
            cfg.activates = false
            NSWorkspace.shared.openApplication(at: bundleURL, configuration: cfg, completionHandler: nil)
        }
    }

    func restoreIfStuckOnOwnSource(preferred: String? = nil) {
        guard let curID = try? currentSource(),
              curID.hasPrefix(MacIMKConstants.parentID) else { return }

        let candidates = [
            preferred,
            "com.apple.inputmethod.TCIM.Zhuyin",
            "com.apple.keylayout.ABC"
        ].compactMap { $0 }.filter { !$0.hasPrefix(MacIMKConstants.parentID) }

        for id in candidates {
            if let src = findSource(id, includeAll: false) {
                _ = TISSelectInputSource(src)
                if let front = NSWorkspace.shared.frontmostApplication,
                   front.processIdentifier != ProcessInfo.processInfo.processIdentifier {
                    flushTSMInputSession(for: front)
                }
                appLog("Restored stuck IMK input source to \(id)")
                return
            }
        }
        let list = (TISCreateInputSourceList(nil, false)?.takeRetainedValue() as? [TISInputSource]) ?? []
        if let fallback = list.first(where: { src in
            let id = stringProp(src, kTISPropertyInputSourceID)
            let cat = stringProp(src, kTISPropertyInputSourceCategory)
            return cat == (kTISCategoryKeyboardInputSource as String)
                && boolProp(src, kTISPropertyInputSourceIsSelectCapable)
                && boolProp(src, kTISPropertyInputSourceIsEnabled)
                && !id.hasPrefix(MacIMKConstants.parentID)
        }) {
            _ = TISSelectInputSource(fallback)
        }
    }

    // MARK: - IMKCommitBackend

    func available() throws -> Bool {
        if configuredPasteOnly() { return false }
        let bundleURL = MacIMKConstants.bundleURL
        guard FileManager.default.fileExists(atPath: bundleURL.path) else { return false }
        guard ensureParentAndModeEnabled() else { return false }

        if let st = sendSocket(["cmd": "status"], timeoutMs: 80), (st["ok"] as? Bool) == true {
            preSwitchSeq = (st["activationSeq"] as? Int) ?? 0
            return true
        }

        // Launch WhisperTyperIM.app if not running yet and wait briefly for socket
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = false
        NSWorkspace.shared.openApplication(at: bundleURL, configuration: cfg, completionHandler: nil)
        let deadline = CFAbsoluteTimeGetCurrent() + 0.5
        while CFAbsoluteTimeGetCurrent() < deadline {
            spinRunLoop(0.02)
            if let st = sendSocket(["cmd": "status"], timeoutMs: 60), (st["ok"] as? Bool) == true {
                preSwitchSeq = (st["activationSeq"] as? Int) ?? 0
                return true
            }
        }
        return false
    }

    func isSecureBeforeSwitch() throws -> Bool {
        return IsSecureEventInputEnabled()
    }

    func currentSource() throws -> String? {
        guard let src = TISCopyCurrentKeyboardInputSource()?.takeRetainedValue() else { return nil }
        let id = stringProp(src, kTISPropertyInputSourceID)
        return id.isEmpty ? nil : id
    }

    func switchTo(_ sourceID: String) throws {
        guard let src = findSource(sourceID, includeAll: false) else {
            throw MacIMKBackendError.sourceNotFound(sourceID)
        }
        if let st = sendSocket(["cmd": "status"], timeoutMs: 60) {
            preSwitchSeq = (st["activationSeq"] as? Int) ?? preSwitchSeq
        }
        targetFrontApp = NSWorkspace.shared.frontmostApplication
        let status = TISSelectInputSource(src)
        guard status == noErr else {
            throw MacIMKBackendError.selectFailed(status)
        }
        // Fast path: do NOT steal window focus here. Once the input method is registered in
        // the user session, TISSelectInputSource activates IMK in ~5–15ms with zero window
        // focus bounce/flicker. `waitFocus` falls back to `flushTSMInputSession` only if needed.
    }

    func waitFocus(timeout: Double) throws -> Bool {
        let start = CFAbsoluteTimeGetCurrent()
        let expectedBundle = targetFrontApp?.bundleIdentifier ?? ""
        let deadline = start + timeout
        var didBounceFallback = false

        while CFAbsoluteTimeGetCurrent() < deadline {
            if shouldAbortWait?() == true { return false }
            spinRunLoop(0.004)
            if let st = sendSocket(["cmd": "status"], timeoutMs: 60),
               (st["hasClient"] as? Bool) == true,
               let seq = st["activationSeq"] as? Int,
               let bID = st["bundleID"] as? String {
                if seq > preSwitchSeq && (expectedBundle.isEmpty || bID == expectedBundle) {
                    return true
                }
            }
            if !didBounceFallback && (CFAbsoluteTimeGetCurrent() - start) >= 0.055 {
                didBounceFallback = true
                if let front = targetFrontApp,
                   front.processIdentifier != ProcessInfo.processInfo.processIdentifier {
                    flushTSMInputSession(for: front)
                }
            }
        }
        return false
    }

    func isSecure() throws -> Bool {
        if IsSecureEventInputEnabled() { return true }
        guard let st = sendSocket(["cmd": "status"], timeoutMs: 80) else { return true }
        return (st["secure"] as? Bool) ?? true
    }

    func commit(_ text: String) throws {
        let deadline = CFAbsoluteTimeGetCurrent() + 0.05
        var lastError = "unknown"
        while true {
            guard let resp = sendSocket(["cmd": "commit", "text": text], timeoutMs: 350) else {
                throw MacIMKBackendError.socketFailed
            }
            if (resp["ok"] as? Bool) == true { return }
            lastError = (resp["error"] as? String) ?? "unknown"
            // Chromium/Electron occasionally performs a ~4ms deactivate→activate handoff
            // right after initial activateServer; retry briefly on transient `no_client`.
            if lastError == "no_client" && CFAbsoluteTimeGetCurrent() < deadline {
                spinRunLoop(0.005)
                continue
            }
            throw MacIMKBackendError.commitRejected(lastError)
        }
    }

    func restore(_ sourceID: String) throws {
        guard let src = findSource(sourceID, includeAll: false) else {
            throw MacIMKBackendError.sourceNotFound(sourceID)
        }
        let status = TISSelectInputSource(src)
        guard status == noErr else {
            throw MacIMKBackendError.selectFailed(status)
        }
        // Do not steal window focus on restore: TISSelectInputSource already deactivates
        // our IM and selects the user's input source without flashing the target window.
        let deadline = CFAbsoluteTimeGetCurrent() + 0.15
        while CFAbsoluteTimeGetCurrent() < deadline {
            if (try? currentSource()) == sourceID { break }
            spinRunLoop(0.003)
        }
    }
}
