import Foundation

/// Sequencing of a settings page's 「儲存」: every step must succeed before the page is told it may close.
enum SaveFlow {
    typealias Done = (Bool, String) -> Void
    typealias Step = (@escaping Done) -> Void

    /// Runs the steps one after another (each may answer later). The first failure stops the chain and
    /// reaches `finish` with its message; success reaches `finish` once, after the last step.
    static func run(_ steps: [Step], finish: @escaping Done) {
        guard let first = steps.first else { finish(true, ""); return }
        first { ok, message in
            if ok { run(Array(steps.dropFirst()), finish: finish) } else { finish(false, message) }
        }
    }
}
