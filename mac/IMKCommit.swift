import Foundation

/// Deliver text through macOS Input Method Kit so the system input method places it.
///
/// Pure decision logic; no AppKit/Carbon/InputMethodKit imports so unit tests
/// run with fake backends in milliseconds (mirrors `linux/ibus_commit.py`).
protocol IMKCommitBackend {
    func available() throws -> Bool
    func isSecureBeforeSwitch() throws -> Bool
    func currentSource() throws -> String?
    func switchTo(_ sourceID: String) throws
    func waitFocus(timeout: Double) throws -> Bool
    func isSecure() throws -> Bool
    func commit(_ text: String) throws
    func restore(_ sourceID: String) throws
}

enum IMKCommitResult: String, Equatable {
    case committed = "imk_committed"
    case unavailable = "imk_unavailable"
    case noFocus = "imk_no_focus"
    case secure = "imk_secure"
    case skippedEmpty = "imk_skipped_empty"
    case error = "imk_error"
}

final class IMKCommitter {
    let backend: IMKCommitBackend
    let ownPrefix: String
    let modeID: String
    let focusTimeout: Double
    private(set) var lastRealSource: String?

    init(backend: IMKCommitBackend, ownPrefix: String, modeID: String, focusTimeout: Double = 0.45) {
        self.backend = backend
        self.ownPrefix = ownPrefix
        self.modeID = modeID
        self.focusTimeout = focusTimeout
    }

    private func isOwnOrEmpty(_ sourceID: String?) -> Bool {
        guard let s = sourceID, !s.isEmpty else { return true }
        return s.hasPrefix(ownPrefix)
    }

    private func checkPreSwitchSecure() -> Bool {
        do {
            return try backend.isSecureBeforeSwitch()
        } catch {
            return true // fail closed: never type into a possible password field
        }
    }

    private func checkPostFocusSecure() -> Bool {
        do {
            return try backend.isSecure()
        } catch {
            return true // fail closed: never type into a possible password field
        }
    }

    private func userChoseOtherSource(previous prev: String) -> Bool {
        guard let now = try? backend.currentSource(), !isOwnOrEmpty(now) else {
            return false
        }
        return now != prev
    }

    func deliver(_ text: String) -> IMKCommitResult {
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return .skippedEmpty
        }

        var prev: String?
        var switched = false
        let result: IMKCommitResult

        do {
            guard try backend.available() else {
                return .unavailable
            }
            if checkPreSwitchSecure() {
                return .secure
            }
            let current = try backend.currentSource()
            if let current = current, !isOwnOrEmpty(current) {
                lastRealSource = current
            }
            prev = lastRealSource
            switched = true // from here on a failure may leave our input method active
            try backend.switchTo(modeID)
            if !(try backend.waitFocus(timeout: focusTimeout)) {
                result = .noFocus
            } else if checkPostFocusSecure() {
                result = .secure
            } else {
                try backend.commit(text)
                result = .committed
            }
        } catch {
            result = .error
        }

        if switched, let target = prev, !userChoseOtherSource(previous: target) {
            try? backend.restore(target)
        }
        return result
    }
}
