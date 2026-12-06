import Cocoa
import InputMethodKit
import Carbon
import Darwin

private let kLogURL: URL = {
    let fm = FileManager.default
    let dir = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/WhisperTyper", isDirectory: true)
    try? fm.createDirectory(at: dir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    let url = dir.appendingPathComponent("imk.log")
    if let size = (try? fm.attributesOfItem(atPath: url.path)[.size] as? NSNumber)?.intValue, size > 5 * 1024 * 1024 {
        let old = dir.appendingPathComponent("imk.log.old")
        try? fm.removeItem(at: old)
        try? fm.moveItem(at: url, to: old)
    }
    if !fm.fileExists(atPath: url.path) {
        fm.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
    }
    let legacy = "/tmp/whisper_imk.log"
    if (try? fm.destinationOfSymbolicLink(atPath: legacy)) != url.path {
        try? fm.removeItem(atPath: legacy)
        try? fm.createSymbolicLink(atPath: legacy, withDestinationPath: url.path)
    }
    return url
}()

private func imkSocketPath() -> String {
    let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("WhisperTyper", isDirectory: true)
    try? FileManager.default.createDirectory(at: appSupport, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    return appSupport.appendingPathComponent("imk.sock").path
}

private func imkLog(_ message: String) {
    let ts = String(format: "%.3f", Date().timeIntervalSince1970)
    let line = "[\(ts)] [pid:\(getpid())] \(message)\n"
    guard let data = line.data(using: .utf8) else { return }
    if let fh = FileHandle(forWritingAtPath: kLogURL.path) {
        fh.seekToEndOfFile()
        fh.write(data)
        try? fh.close()
    } else {
        try? data.write(to: kLogURL)
    }
}

final class WTIMKRuntime {
    static let shared = WTIMKRuntime()
    var server: IMKServer?
    weak var activeController: WTInputController?
    var activeClient: AnyObject?
    var activeBundleID: String = ""
    var activationSeq: Int = 0
}

@objc(WTInputController)
final class WTInputController: IMKInputController {
    override func activateServer(_ sender: Any!) {
        super.activateServer(sender)
        var bundleID = ""
        if let ti = sender as? IMKTextInput {
            bundleID = ti.bundleIdentifier() ?? ""
            ti.overrideKeyboard(withKeyboardNamed: "com.apple.keylayout.ABC")
        }
        let rt = WTIMKRuntime.shared
        rt.activeController = self
        rt.activeClient = sender as AnyObject?
        rt.activeBundleID = bundleID
        rt.activationSeq += 1
        imkLog("activateServer seq=\(rt.activationSeq) bundle=\(bundleID) secure=\(IsSecureEventInputEnabled())")
    }

    override func deactivateServer(_ sender: Any!) {
        let rt = WTIMKRuntime.shared
        let prev = rt.activeBundleID
        if rt.activeController === self {
            rt.activeController = nil
            rt.activeClient = nil
            rt.activeBundleID = ""
        }
        imkLog("deactivateServer bundle=\(prev)")
        super.deactivateServer(sender)
    }

    override func handle(_ event: NSEvent!, client sender: Any!) -> Bool {
        return false
    }
}

private func handleCommand(_ rawLine: String) -> [String: Any] {
    guard let data = rawLine.data(using: .utf8),
          let req = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
          let cmd = req["cmd"] as? String else {
        return ["ok": false, "error": "invalid_json"]
    }

    return DispatchQueue.main.sync {
        let rt = WTIMKRuntime.shared
        let secure = IsSecureEventInputEnabled()
        switch cmd {
        case "status":
            return [
                "ok": true,
                "pid": Int(getpid()),
                "hasClient": rt.activeClient != nil,
                "bundleID": rt.activeBundleID,
                "activationSeq": rt.activationSeq,
                "secure": secure
            ]
        case "commit":
            let text = (req["text"] as? String) ?? ""
            if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                return ["ok": false, "error": "empty_text", "secure": secure]
            }
            if secure {
                imkLog("commit refused: secure_input active (bundle=\(rt.activeBundleID))")
                return ["ok": false, "error": "secure_input", "secure": true]
            }
            guard let clientObj = rt.activeClient, let client = clientObj as? IMKTextInput else {
                imkLog("commit failed: no_client")
                return ["ok": false, "error": "no_client", "secure": secure]
            }
            let t0 = CFAbsoluteTimeGetCurrent()
            let replacement = NSRange(location: NSNotFound, length: NSNotFound)
            client.insertText(text as NSString, replacementRange: replacement)
            let ms = (CFAbsoluteTimeGetCurrent() - t0) * 1000.0
            let bID = client.bundleIdentifier() ?? rt.activeBundleID
            imkLog(String(format: "commit ok bundle=%@ chars=%d ms=%.2f", bID, text.count, ms))
            return [
                "ok": true,
                "bundleID": bID,
                "activationSeq": rt.activationSeq,
                "insertMs": ms,
                "secure": secure
            ]
        default:
            return ["ok": false, "error": "unknown_cmd"]
        }
    }
}

private func startSocketServer(at sockPath: String) {
    DispatchQueue.global(qos: .userInteractive).async {
        unlink(sockPath)
        let serverFD = socket(AF_UNIX, SOCK_STREAM, 0)
        guard serverFD >= 0 else {
            imkLog("socket() failed errno=\(errno)")
            return
        }
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = sockPath.utf8CString
        guard bytes.count <= 103 else {
            imkLog("socket path too long: \(sockPath)")
            close(serverFD)
            return
        }
        withUnsafeMutablePointer(to: &addr.sun_path) { ptr in
            let raw = UnsafeMutableRawPointer(ptr).assumingMemoryBound(to: CChar.self)
            for i in 0..<bytes.count { raw[i] = bytes[i] }
        }
        let bound = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sockPtr in
                bind(serverFD, sockPtr, socklen_t(MemoryLayout<sockaddr_un>.size))
            }
        }
        guard bound == 0 else {
            imkLog("bind() failed errno=\(errno)")
            close(serverFD)
            return
        }
        chmod(sockPath, 0o600)
        guard listen(serverFD, 16) == 0 else {
            imkLog("listen() failed errno=\(errno)")
            close(serverFD)
            return
        }
        imkLog("listening at \(sockPath)")

        while true {
            let clientFD = accept(serverFD, nil, nil)
            if clientFD < 0 { continue }
            var buf = [UInt8](repeating: 0, count: 32768)
            let n = read(clientFD, &buf, buf.count - 1)
            if n > 0 {
                let raw = String(bytes: buf[0..<n], encoding: .utf8) ?? ""
                let line = raw.split(separator: "\n", maxSplits: 1, omittingEmptySubsequences: true).first.map(String.init) ?? raw
                let resp = handleCommand(line)
                if let respData = try? JSONSerialization.data(withJSONObject: resp) {
                    var out = respData
                    out.append(0x0A)
                    _ = out.withUnsafeBytes { write(clientFD, $0.baseAddress, out.count) }
                }
            }
            close(clientFD)
        }
    }
}

final class WTIMAppDelegate: NSObject, NSApplicationDelegate {
    let sockPath: String
    init(sockPath: String) { self.sockPath = sockPath }
    func applicationWillTerminate(_ notification: Notification) {
        unlink(sockPath)
    }
}

let sockPath = imkSocketPath()
let app = NSApplication.shared
let imDelegate = WTIMAppDelegate(sockPath: sockPath)
app.delegate = imDelegate

let connName = (Bundle.main.infoDictionary?["InputMethodConnectionName"] as? String) ?? "com.whispertyper.inputmethod.WhisperTyper_Connection"
let bundleID = Bundle.main.bundleIdentifier ?? "com.whispertyper.inputmethod.WhisperTyper"
WTIMKRuntime.shared.server = IMKServer(name: connName, bundleIdentifier: bundleID)
imkLog("IMKServer started conn=\(connName) bundle=\(bundleID)")
startSocketServer(at: sockPath)
app.run()
