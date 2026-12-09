import Foundation
@main
struct SaveFlowTests {
    static func main() {
        // Steps run in order, and the page is told only after the last one succeeded.
        var log: [String] = []
        var finished: [(Bool, String)] = []
        SaveFlow.run([
            { done in log.append("save"); done(true, "") },
            { done in log.append("switch"); done(true, "") },
        ]) { ok, message in log.append("close"); finished.append((ok, message)) }
        precondition(log == ["save", "switch", "close"])
        precondition(finished.count == 1 && finished[0].0 && finished[0].1 == "")

        // A failing step stops the chain: later steps never run, the message reaches the page once.
        log = []; finished = []
        SaveFlow.run([
            { done in log.append("save"); done(true, "") },
            { done in log.append("switch"); done(false, "切換失敗，辨識引擎未回應") },
            { done in log.append("after"); done(true, "") },
        ]) { ok, message in log.append("finish"); finished.append((ok, message)) }
        precondition(log == ["save", "switch", "finish"])
        precondition(finished.count == 1 && !finished[0].0 && finished[0].1 == "切換失敗，辨識引擎未回應")

        // A first-step failure runs nothing else.
        log = []; finished = []
        SaveFlow.run([
            { done in log.append("save"); done(false, "bad") },
            { done in log.append("switch"); done(true, "") },
        ]) { ok, message in finished.append((ok, message)) }
        precondition(log == ["save"] && finished.count == 1 && !finished[0].0 && finished[0].1 == "bad")

        // A step that answers later (async) is waited for.
        log = []; finished = []
        var pending: ((Bool, String) -> Void)?
        SaveFlow.run([
            { done in log.append("save"); pending = done },
            { done in log.append("switch"); done(true, "") },
        ]) { ok, _ in log.append("close"); finished.append((ok, "")) }
        precondition(log == ["save"] && finished.isEmpty)
        pending?(true, "")
        precondition(log == ["save", "switch", "close"])

        print("✓ Save flow: close only after every step succeeded")
    }
}
