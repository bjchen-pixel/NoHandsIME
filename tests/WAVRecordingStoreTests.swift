import Foundation

@main
struct WAVRecordingStoreTests {
    static func main() throws {
        if CommandLine.arguments.count == 2 {
            _ = try WAVRecordingStore(directory: URL(fileURLWithPath: CommandLine.arguments[1])).reserve()
            return
        }
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("WhisperTyper-WAV-test-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = WAVRecordingStore(directory: directory)
        let first = try store.reserve()
        precondition(first.lastPathComponent == "WhisperTyper_000001.wav")
        let payload = Data("existing voice sample".utf8)
        try payload.write(to: first)
        let second = try WAVRecordingStore(directory: directory).reserve()
        precondition(second.lastPathComponent == "WhisperTyper_000002.wav")
        try FileManager.default.removeItem(at: second)
        let third = try store.reserve()
        precondition(third.lastPathComponent == "WhisperTyper_000002.wav")
        // Gaps do not cause an existing larger sequence number to be overwritten.
        let high = directory.appendingPathComponent("WhisperTyper_000100.wav")
        try payload.write(to: high)
        precondition(try! store.reserve().lastPathComponent == "WhisperTyper_000101.wav")
        var children: [Process] = []
        for _ in 0..<12 {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
            process.arguments = [directory.path]
            try process.run(); children.append(process)
        }
        for child in children { child.waitUntilExit(); precondition(child.terminationStatus == 0) }
        let names = try FileManager.default.contentsOfDirectory(atPath: directory.path)
        precondition(names.count == 16 && Set(names).count == 16)
        precondition(try! Data(contentsOf: first) == payload)
        precondition(try! Data(contentsOf: high) == payload)
        ProjectPaths.removeTemporaryRecording(first)
        precondition(FileManager.default.fileExists(atPath: first.path), "Session cleanup must preserve permanent samples")
        let temporary = ProjectPaths.recordings.appendingPathComponent(UUID().uuidString + ".wav")
        try payload.write(to: temporary)
        ProjectPaths.removeTemporaryRecording(temporary)
        precondition(!FileManager.default.fileExists(atPath: temporary.path))
        let invalid = directory.appendingPathComponent("not-a-directory")
        try payload.write(to: invalid)
        do {
            _ = try WAVRecordingStore(directory: invalid).reserve()
            preconditionFailure("Invalid destination must fail rather than pretending recording is saved")
        } catch {}
        print("PASS: WAV sequence, restart, gaps, 12 concurrent processes, no overwrite, cleanup protection and destination errors")
    }
}
