import Foundation
// Prints what LocalPolish computes for a fixed set of inputs as JSON; tests/test_local_page_swift_parity.py
// compares it with providers.py's local_* helpers.
@main
struct LocalPolishDump {
    static func main() {
        var out: [String: Any] = [:]
        out["side"] = [[true, "llama3"], [false, ""], [false, "llama3"], [true, ""]].map {
            LocalPolish.sideText(configured: $0[0] as! Bool, model: $0[1] as! String) }
        var status: [String] = []
        for vendor in ["ollama", "lmstudio"] {
            status.append(LocalPolish.statusText(vendor: vendor, detection: nil))
            for (running, models) in [(true, ["a", "b"]), (true, ["a"]), (true, []), (false, [])] as [(Bool, [String])] {
                status.append(LocalPolish.statusText(vendor: vendor, detection: LocalPolish.Detection(running: running, models: models, saved: "")))
            }
        }
        out["status"] = status
        var items: [[String: Any]] = []
        for (models, saved) in [(["a", "b", "c"], "b"), (["a", "b"], ""), (["a", "b"], "gone"), ([], ""), ([], "gone")] as [([String], String)] {
            let shown = LocalPolish.modelItems(models: models, saved: saved)
            items.append(["ids": shown.items.map { $0.id }, "labels": shown.items.map { $0.label }, "selected": shown.selected as Any? ?? NSNull()])
        }
        out["items"] = items
        out["titles"] = ["ollama", "lmstudio"].map { LocalPolish.pageTitle(vendor: $0) }
        out["words"] = [LocalPolish.pickButton, LocalPolish.redetectButton, LocalPolish.privacyNote, LocalPolish.detectingText]
        out["submit"] = ["llama3", "", nil].map { LocalPolish.canSubmit(model: $0) }
        out["test"] = [("llama3", false), ("llama3", true), ("", false)].map { LocalPolish.canTest(model: $0.0, testing: $0.1) }
        let data = try! JSONSerialization.data(withJSONObject: out, options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
    }
}
