import Foundation
import Darwin

enum EditorAccessibilityPolicy {
    static func needsInitialization(bundleIdentifier: String?, bundleURL: URL?) -> Bool {
        guard bundleIdentifier != "now.typeless.desktop", bundleIdentifier != "com.local.whispertyper" else { return false }
        if usesChromiumAccessibility(bundleIdentifier) { return true }
        if ["com.microsoft.VSCode", "com.microsoft.VSCodeInsiders"].contains(bundleIdentifier ?? "") { return true }
        guard let bundleURL = bundleURL else { return false }
        let infoURL = bundleURL.appendingPathComponent("Contents/Info.plist")
        if let data = try? Data(contentsOf: infoURL),
           let info = (try? PropertyListSerialization.propertyList(from: data, options: [], format: nil)) as? [String: Any],
           info["ElectronAsarIntegrity"] != nil { return true }
        return FileManager.default.fileExists(atPath: bundleURL.appendingPathComponent("Contents/Frameworks/Electron Framework.framework").path)
    }

    /// Browsers hide the page caret the same way Electron does. This does not
    /// enable AXManualAccessibility; that call is Electron-only.
    static func isBrowser(_ bundleIdentifier: String?) -> Bool {
        guard let id = bundleIdentifier?.lowercased() else { return false }
        let prefixes = [
            "com.apple.safari", "com.google.chrome", "com.microsoft.edgemac",
            "com.brave.browser", "com.operasoftware.opera", "com.vivaldi.vivaldi",
            "org.mozilla.firefox", "org.mozilla.nightly", "org.chromium.chromium",
            "company.thebrowser.", "app.zen-browser.", "com.kagi.kagi"
        ]
        return prefixes.contains { id.hasPrefix($0) }
    }

    static func usesChromiumAccessibility(_ bundleIdentifier: String?) -> Bool {
        guard let id = bundleIdentifier?.lowercased() else { return false }
        let prefixes = ["com.google.chrome", "com.microsoft.edgemac", "com.brave.browser",
                        "com.operasoftware.opera", "com.vivaldi.vivaldi", "org.chromium.chromium"]
        return prefixes.contains { id.hasPrefix($0) }
    }

    static func axOpaqueEditor(bundleIdentifier: String?, bundleURL: URL?) -> Bool {
        needsInitialization(bundleIdentifier: bundleIdentifier, bundleURL: bundleURL) || isBrowser(bundleIdentifier)
    }
}

struct DeliveryFocus {
    let bundleIdentifier: String?
    let pid: pid_t?
    let axError: Int32
    let focusAvailable: Bool
    let problem: String?
    /// Diagnostic only. Electron and browsers often hide the caret. That does
    /// not authorize a paste; only `isEditable` does.
    let opaqueEditor: Bool
    /// Diagnostic only. A web document is not a confirmed text field.
    let webShell: Bool
    var isSecure: Bool { problem == InputTargetPolicy.secureReason }
    var isEditable: Bool { focusAvailable && problem == nil }
    var logIdentity: String {
        "frontmost=\(bundleIdentifier ?? "unknown") pid=\(pid ?? 0) ax=\(axError) focus=\(focusAvailable) editable=\(isEditable) secure=\(isSecure) opaque=\(opaqueEditor) webShell=\(webShell)"
    }
}

enum DeliveryAction: Equatable {
    /// Accessibility confirmed a writable text caret. Paste and do not open the fallback window.
    case pasteVerified
    /// Anything else: password, readonly, button, desktop, web document, or no focused element.
    case fallback
}

enum DeliveryPolicy {
    /// Only a confirmed editable text field is pasted into. An unseen caret,
    /// including inside Electron or a browser, is not a paste target.
    static func action(for focus: DeliveryFocus) -> DeliveryAction {
        focus.isEditable ? .pasteVerified : .fallback
    }
}

/// Which delivery path to try first. IMK delivery briefly steals and returns app
/// focus, which flashes the target window; native Apple apps paste reliably via
/// the verified-AX path without that flash.
enum DeliveryRoute: Equatable {
    case pasteFirst
    case imkFirst

    static func firstChoice(bundleIdentifier: String?) -> DeliveryRoute {
        guard let id = bundleIdentifier, id.hasPrefix("com.apple.") else { return .imkFirst }
        if id.hasPrefix("com.apple.Safari") { return .imkFirst }
        return .pasteFirst
    }
}

enum InputTargetPolicy {
    static let secureReason = NSLocalizedString("目前輸入框是安全輸入欄位", comment: "")
    static let readonlyReason = NSLocalizedString("目前輸入框是唯讀欄位", comment: "")
    static let textRoles: Set<String> = ["AXTextField", "AXTextArea", "AXComboBox"]
    static let webShellRoles: Set<String> = ["AXWebArea"]
    static func isWebShell(_ role: String?) -> Bool { webShellRoles.contains(role ?? "") }
    /// `valueSettable == nil` means the settable query was not available.
    /// A standard text role is then still a confirmed field. `false` is readonly.
    static func blockReason(role: String?, subrole: String?, supportsTextSelection: Bool, valueSettable: Bool? = nil) -> String? {
        if subrole == "AXSecureTextField" || role == "AXSecureTextField" { return secureReason }
        if role == "AXStaticText" { return readonlyReason }
        if isWebShell(role) { return NSLocalizedString("目前焦點不是可確認的文字輸入框", comment: "") }
        if textRoles.contains(role ?? "") {
            if valueSettable == false { return readonlyReason }
            return nil
        }
        if supportsTextSelection { return nil }
        return NSLocalizedString("目前焦點不是可確認的文字輸入框", comment: "")
    }
}

/// The kernel releases the advisory lock after a crash; no stale PID cleanup.
final class SingleInstanceLock {
    private var descriptor: Int32 = -1
    func acquire(at url: URL) -> Bool {
        guard descriptor == -1 else { return true }
        let fd = open(url.path, O_CREAT | O_RDWR | O_CLOEXEC, S_IRUSR | S_IWUSR)
        guard fd >= 0 else { return false }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { close(fd); return false }
        descriptor = fd
        return true
    }
    func release() {
        guard descriptor >= 0 else { return }
        flock(descriptor, LOCK_UN); close(descriptor); descriptor = -1
    }
    deinit { release() }
}

enum ProcessingMode {
    static func isValid(_ value: String) -> Bool { ["raw", "clean", "ai"].contains(value) }
    static func restored(_ value: String?) -> String {
        guard let value = value, isValid(value) else { return "clean" }
        return value
    }
}

/// Main-thread gate: cancelled or superseded requests can never deliver late text.
struct SessionGate {
    private(set) var active: UUID?
    private(set) var completed: UUID?
    mutating func begin() -> UUID {
        let id = UUID()
        active = id
        completed = nil
        return id
    }
    mutating func accept(_ id: UUID) -> Bool {
        guard active == id else { return false }
        active = nil
        completed = id
        return true
    }
    mutating func cancel() { active = nil; completed = nil }
    func canDeliver(_ id: UUID) -> Bool { active == nil && completed == id }
}

struct ProjectPaths {
    static var voiceSamples: URL {
        let fm = FileManager.default
        if let envDir = ProcessInfo.processInfo.environment["WHISPERTYPER_RECORDINGS_DIR"]?.trimmingCharacters(in: .whitespacesAndNewlines),
           !envDir.isEmpty {
            let expanded = (envDir as NSString).expandingTildeInPath
            return URL(fileURLWithPath: expanded, isDirectory: true)
        }
        let cfgPath = fm.homeDirectoryForCurrentUser.appendingPathComponent(".config/whispertyper/config").path
        if let text = try? String(contentsOfFile: cfgPath, encoding: .utf8) {
            for rawLine in text.split(whereSeparator: \.isNewline) {
                let line = rawLine.split(separator: "#", maxSplits: 1, omittingEmptySubsequences: false)[0]
                    .trimmingCharacters(in: .whitespaces)
                if line.isEmpty { continue }
                let parts = line.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
                if parts.count == 2 && parts[0] == "recordings_dir" && !parts[1].isEmpty {
                    let expanded = (parts[1] as NSString).expandingTildeInPath
                    return URL(fileURLWithPath: expanded, isDirectory: true)
                }
            }
        }
        let fallback = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("WhisperTyper/Recordings", isDirectory: true)
        try? fm.createDirectory(at: fallback, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return fallback
    }

    /// Permanent voice samples must never be removed by session cleanup.
    static func removeTemporaryRecording(_ url: URL) {
        guard url.standardizedFileURL.deletingLastPathComponent() == recordings.standardizedFileURL else { return }
        try? FileManager.default.removeItem(at: url)
    }

    static var instanceLock: URL {
        let directory = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("WhisperTyper", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return directory.appendingPathComponent("instance.lock")
    }
    static var root: URL {
        var candidate = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()
        for _ in 0..<8 {
            if FileManager.default.fileExists(atPath: candidate.appendingPathComponent("whisper_server.py").path) { return candidate }
            candidate.deleteLastPathComponent()
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath, isDirectory: true)
    }
    static var recordings: URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-Sessions", isDirectory: true)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return url
    }
    static var logs: URL {
        let dir = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Logs/WhisperTyper", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        return dir
    }
    /// Prepares a persistent log file under ~/Library/Logs/WhisperTyper (rotating > 5 MB)
    /// and links `/tmp/<legacyTmpName>` to it so diagnostics survive reboots.
    static func preparePersistentLog(named fileName: String, legacyTmpName: String) -> URL {
        let logURL = logs.appendingPathComponent(fileName)
        let fm = FileManager.default
        if let size = (try? fm.attributesOfItem(atPath: logURL.path)[.size] as? NSNumber)?.intValue,
           size > 5 * 1024 * 1024 {
            let oldURL = logs.appendingPathComponent(fileName + ".old")
            try? fm.removeItem(at: oldURL)
            try? fm.moveItem(at: logURL, to: oldURL)
        }
        if !fm.fileExists(atPath: logURL.path) {
            fm.createFile(atPath: logURL.path, contents: nil, attributes: [.posixPermissions: 0o600])
        }
        let legacyPath = "/tmp/" + legacyTmpName
        if let dest = try? fm.destinationOfSymbolicLink(atPath: legacyPath), dest == logURL.path {
            return logURL
        }
        try? fm.removeItem(atPath: legacyPath)
        try? fm.createSymbolicLink(atPath: legacyPath, withDestinationPath: logURL.path)
        return logURL
    }
}

/// Reserve a unique permanent WAV before recording, so later transcription,
/// cancellation, retry, or cleanup cannot lose the captured audio.
struct WAVRecordingStore {
    let directory: URL

    func reserve() throws -> URL {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let names = try FileManager.default.contentsOfDirectory(atPath: directory.path)
        let numbers = names.compactMap { name -> Int? in
            guard name.hasPrefix("WhisperTyper_"), name.hasSuffix(".wav") else { return nil }
            return Int(name.dropFirst("WhisperTyper_".count).dropLast(4))
        }
        var number = (numbers.max() ?? 0) + 1
        while true {
            let url = directory.appendingPathComponent(String(format: "WhisperTyper_%06d.wav", number))
            // Exclusive creation also protects against another writer reserving
            // the same sequence number after the directory scan.
            let fd = open(url.path, O_CREAT | O_EXCL | O_WRONLY, S_IRUSR | S_IWUSR)
            if fd >= 0 { close(fd); return url }
            let code = errno
            guard code == EEXIST else {
                throw NSError(domain: NSPOSIXErrorDomain, code: Int(code), userInfo: [NSFilePathErrorKey: url.path])
            }
            number += 1
        }
    }
}
