import Foundation

private struct TestFailure: Error {}

private final class FakeIMKBackend: IMKCommitBackend {
    var isAvailable = true
    var current: String? = "com.apple.inputmethod.TCIM.Zhuyin"
    var focusGranted = true
    var preSecure = false
    var postSecure = false
    var userSwitchesTo: String?
    var userSwitchesAt: String = "commit"
    var failOn: Set<String> = []
    var secondCurrentReadNil = false
    var secondCurrentReadThrows = false
    private var currentReadCount = 0
    var calls: [String] = []

    private func record(_ name: String, detail: String? = nil) throws {
        calls.append(detail.map { "\(name):\($0)" } ?? name)
        if failOn.contains(name) { throw TestFailure() }
    }

    private func maybeUserSwitch(_ stage: String) {
        if let next = userSwitchesTo, userSwitchesAt == stage {
            current = next
        }
    }

    func available() throws -> Bool {
        try record("available")
        return isAvailable
    }

    func isSecureBeforeSwitch() throws -> Bool {
        try record("isSecureBeforeSwitch")
        return preSecure
    }

    func currentSource() throws -> String? {
        currentReadCount += 1
        if currentReadCount >= 2 && secondCurrentReadThrows {
            calls.append("currentSource")
            throw TestFailure()
        }
        try record("currentSource")
        if currentReadCount >= 2 && secondCurrentReadNil {
            return nil
        }
        return current
    }

    func switchTo(_ sourceID: String) throws {
        try record("switchTo", detail: sourceID)
        current = sourceID
    }

    func waitFocus(timeout: Double) throws -> Bool {
        try record("waitFocus", detail: String(format: "%.2f", timeout))
        maybeUserSwitch("waitFocus")
        return focusGranted
    }

    func isSecure() throws -> Bool {
        try record("isSecure")
        maybeUserSwitch("isSecure")
        return postSecure
    }

    func commit(_ text: String) throws {
        try record("commit", detail: text)
        maybeUserSwitch("commit")
    }

    func restore(_ sourceID: String) throws {
        try record("restore", detail: sourceID)
        current = sourceID
    }
}

@main
struct IMKCommitTests {
static func main() {
var passed = 0
func check(_ name: String, _ body: () -> Void) {
    body()
    passed += 1
    print("✓ \(name)")
}

let kOwnPrefix = "com.whispertyper.inputmethod"
let kModeID = "com.whispertyper.inputmethod.mode"
let kZhuyin = "com.apple.inputmethod.TCIM.Zhuyin"
let kABC = "com.apple.keylayout.ABC"

func make(
    available: Bool = true,
    current: String? = kZhuyin,
    focus: Bool = true,
    preSecure: Bool = false,
    postSecure: Bool = false,
    timeout: Double = 0.35
) -> (FakeIMKBackend, IMKCommitter) {
    let b = FakeIMKBackend()
    b.isAvailable = available
    b.current = current
    b.focusGranted = focus
    b.preSecure = preSecure
    b.postSecure = postSecure
    let c = IMKCommitter(backend: b, ownPrefix: kOwnPrefix, modeID: kModeID, focusTimeout: timeout)
    return (b, c)
}

check("Empty or whitespace text is skipped without touching backend") {
    for s in ["", "   ", "\n\t "] {
        let (b, c) = make()
        precondition(c.deliver(s) == .skippedEmpty)
        precondition(b.calls.isEmpty)
    }
}

check("Unavailable backend does not switch, commit, or restore") {
    let (b, c) = make(available: false)
    precondition(c.deliver("你好") == .unavailable)
    precondition(b.calls == ["available"])
}

check("Pre-switch secure input blocks before switching and never touches input source") {
    let (b, c) = make(preSecure: true)
    precondition(c.deliver("密碼") == .secure)
    precondition(b.calls == ["available", "isSecureBeforeSwitch"])
}

check("Pre-switch secure check error fails closed without switching") {
    let (b, c) = make()
    b.failOn = ["isSecureBeforeSwitch"]
    precondition(c.deliver("密碼") == .secure)
    precondition(!b.calls.contains { $0.hasPrefix("switchTo:") })
    precondition(!b.calls.contains { $0.hasPrefix("commit:") })
    precondition(!b.calls.contains { $0.hasPrefix("restore:") })
}

check("Normal path from Zhuyin: switch, waitFocus, isSecure, commit, restore Zhuyin in order") {
    let (b, c) = make(current: kZhuyin, timeout: 0.35)
    precondition(c.deliver("你好世界") == .committed)
    precondition(b.calls == [
        "available",
        "isSecureBeforeSwitch",
        "currentSource",
        "switchTo:\(kModeID)",
        "waitFocus:0.35",
        "isSecure",
        "commit:你好世界",
        "currentSource",
        "restore:\(kZhuyin)"
    ])
    precondition(b.current == kZhuyin)
}

check("Normal path from English ABC: switch, commit, restore ABC in order") {
    let (b, c) = make(current: kABC, timeout: 0.50)
    precondition(c.deliver("Hello ABC") == .committed)
    precondition(b.calls == [
        "available",
        "isSecureBeforeSwitch",
        "currentSource",
        "switchTo:\(kModeID)",
        "waitFocus:0.50",
        "isSecure",
        "commit:Hello ABC",
        "currentSource",
        "restore:\(kABC)"
    ])
    precondition(b.current == kABC)
}

check("Alternating Zhuyin and English ABC across consecutive deliveries restores each accurately") {
    let (b, c) = make(current: kZhuyin)
    precondition(c.deliver("第一句") == .committed && b.current == kZhuyin)
    b.current = kABC
    precondition(c.deliver("第二句") == .committed && b.current == kABC)
    b.current = kZhuyin
    precondition(c.deliver("第三句") == .committed && b.current == kZhuyin)
}

check("No focus skips isSecure and commit, and restores previous source") {
    let (b, c) = make(current: kZhuyin, focus: false)
    precondition(c.deliver("測試") == .noFocus)
    precondition(!b.calls.contains("isSecure"))
    precondition(!b.calls.contains { $0.hasPrefix("commit:") })
    precondition(b.calls.last == "restore:\(kZhuyin)")
}

check("Post-focus secure field is never committed and restores previous source") {
    let (b, c) = make(current: kZhuyin, postSecure: true)
    precondition(c.deliver("機密") == .secure)
    precondition(!b.calls.contains { $0.hasPrefix("commit:") })
    precondition(b.calls.last == "restore:\(kZhuyin)")
}

check("Post-focus secure check error fails closed and restores previous source") {
    let (b, c) = make(current: kZhuyin)
    b.failOn = ["isSecure"]
    precondition(c.deliver("機密") == .secure)
    precondition(!b.calls.contains { $0.hasPrefix("commit:") })
    precondition(b.calls.last == "restore:\(kZhuyin)")
}

check("Backend error in waitFocus or commit restores previous source and reports error") {
    for stage in ["waitFocus", "commit"] {
        let (b, c) = make(current: kABC)
        b.failOn = [stage]
        precondition(c.deliver("測試") == .error)
        precondition(b.calls.last == "restore:\(kABC)")
    }
}

check("Switch failure still attempts restore of previous source") {
    let (b, c) = make(current: kZhuyin)
    b.failOn = ["switchTo"]
    precondition(c.deliver("測試") == .error)
    precondition(!b.calls.contains { $0.hasPrefix("commit:") })
    precondition(b.calls.last == "restore:\(kZhuyin)")
}

check("Failure before switch never calls switch, commit, or restore") {
    for stage in ["available", "currentSource"] {
        let (b, c) = make(current: kZhuyin)
        b.failOn = [stage]
        precondition(c.deliver("測試") == .error)
        precondition(!b.calls.contains { $0.hasPrefix("switchTo:") })
        precondition(!b.calls.contains { $0.hasPrefix("restore:") })
    }
}

check("Restore failure never throws and preserves earlier outcome") {
    let (b1, c1) = make(current: kZhuyin); b1.failOn = ["restore"]
    precondition(c1.deliver("好") == .committed)

    let (b2, c2) = make(current: kZhuyin, focus: false); b2.failOn = ["restore"]
    precondition(c2.deliver("好") == .noFocus)

    let (b3, c3) = make(current: kZhuyin, postSecure: true); b3.failOn = ["restore"]
    precondition(c3.deliver("好") == .secure)

    let (b4, c4) = make(current: kZhuyin); b4.failOn = ["commit", "restore"]
    precondition(c4.deliver("好") == .error)
}

check("Stale own source restores last known real source and never restores to own") {
    let (b, c) = make(current: kABC)
    precondition(c.deliver("先記住英文") == .committed)
    for stale: String? in [kModeID, kOwnPrefix, nil, ""] {
        b.current = stale
        b.calls.removeAll()
        precondition(c.deliver("再送一次") == .committed)
        precondition(b.calls.last == "restore:\(kABC)")
    }
}

check("Stale own source with no prior known source skips restore rather than restoring to own") {
    for stale: String? in [kModeID, kOwnPrefix, nil, ""] {
        let (b, c) = make(current: stale)
        precondition(c.deliver("測試") == .committed)
        precondition(!b.calls.contains { $0.hasPrefix("restore:") })
    }
}

check("User-chosen input source mid-delivery is never overridden across all outcomes") {
    // 1. Committed
    let (b1, c1) = make(current: kZhuyin)
    b1.userSwitchesTo = kABC
    b1.userSwitchesAt = "commit"
    precondition(c1.deliver("測試") == .committed)
    precondition(!b1.calls.contains { $0.hasPrefix("restore:") } && b1.current == kABC)

    // 2. No focus
    let (b2, c2) = make(current: kZhuyin, focus: false)
    b2.userSwitchesTo = kABC
    b2.userSwitchesAt = "waitFocus"
    precondition(c2.deliver("測試") == .noFocus)
    precondition(!b2.calls.contains { $0.hasPrefix("restore:") } && b2.current == kABC)

    // 3. Secure
    let (b3, c3) = make(current: kZhuyin, postSecure: true)
    b3.userSwitchesTo = kABC
    b3.userSwitchesAt = "isSecure"
    precondition(c3.deliver("測試") == .secure)
    precondition(!b3.calls.contains { $0.hasPrefix("restore:") } && b3.current == kABC)

    // 4. Error
    let (b4, c4) = make(current: kZhuyin)
    b4.userSwitchesTo = kABC
    b4.userSwitchesAt = "isSecure"
    b4.failOn = ["commit"]
    precondition(c4.deliver("測試") == .error)
    precondition(!b4.calls.contains { $0.hasPrefix("restore:") } && b4.current == kABC)
}

check("Nil or throwing currentSource check before restore still restores previous source") {
    let (b1, c1) = make(current: kZhuyin)
    b1.secondCurrentReadNil = true
    precondition(c1.deliver("測試") == .committed && b1.calls.last == "restore:\(kZhuyin)")

    let (b2, c2) = make(current: kZhuyin)
    b2.secondCurrentReadThrows = true
    precondition(c2.deliver("測試") == .committed && b2.calls.last == "restore:\(kZhuyin)")
}

print("PASS: \(passed) IMKCommit tests")
}
}
