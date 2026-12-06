import Foundation

@main
struct InstanceLockTests {
    static func main() throws {
        if CommandLine.arguments.count > 1 {
            let lock = SingleInstanceLock()
            exit(lock.acquire(at: URL(fileURLWithPath: CommandLine.arguments[1])) ? 0 : 73)
        }
        let path = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-lock-test-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: path) }
        let first = SingleInstanceLock()
        precondition(first.acquire(at: path))
        precondition(first.acquire(at: path), "Same instance acquire is idempotent")
        func contender() throws -> Int32 {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
            process.arguments = [path.path]
            try process.run(); process.waitUntilExit()
            return process.terminationStatus
        }
        let blocked = try contender()
        precondition(blocked == 73, "Another process must not acquire the active lock")
        first.release()
        let released = try contender()
        precondition(released == 0, "Released lock must permit the next process")
        let afterExit = try contender()
        precondition(afterExit == 0, "Process exit must release the lock without deleting its file")
        print("✓ Cross-process lock, duplicate prevention, release and stale file recovery passed")
    }
}
