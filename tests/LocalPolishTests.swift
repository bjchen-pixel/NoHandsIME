import Foundation
@main
struct LocalPolishTests {
    static func main() {
        // Radio side text: the chosen model in grey, 「尚未選模型」 before (no key warning: no key needed).
        precondition(LocalPolish.sideText(configured: true, model: "llama3") == "· llama3")
        precondition(LocalPolish.sideText(configured: false, model: "") == "尚未選模型")
        precondition(LocalPolish.sideText(configured: false, model: "llama3") == "尚未選模型")
        precondition(LocalPolish.sideText(configured: true, model: "") == "")

        // Choosing the radio: select at once when a model is saved, otherwise open the page first.
        precondition(LocalPolish.choiceAction(configured: true) == .select)
        precondition(LocalPolish.choiceAction(configured: false) == .openPage)

        // Status line.
        precondition(LocalPolish.statusText(vendor: "ollama", detection: nil) == "偵測中…")
        let two = LocalPolish.Detection(running: true, models: ["a", "b"], saved: "")
        precondition(LocalPolish.statusText(vendor: "ollama", detection: two) == "找到 2 個模型")
        precondition(LocalPolish.statusText(vendor: "lmstudio", detection: LocalPolish.Detection(running: true, models: ["a"], saved: "")) == "找到 1 個模型")
        let empty = LocalPolish.Detection(running: true, models: [], saved: "")
        precondition(LocalPolish.statusText(vendor: "ollama", detection: empty) == "Ollama 已開啟，但沒有可用的聊天模型。請先用 ollama pull 下載模型。")
        precondition(LocalPolish.statusText(vendor: "lmstudio", detection: empty) == "LM Studio 已開啟，但沒有可用的聊天模型。請先在 LM Studio 下載模型。")
        let down = LocalPolish.Detection(running: false, models: [], saved: "")
        precondition(LocalPolish.statusText(vendor: "ollama", detection: down) == "偵測不到 Ollama（localhost:11434），請先開啟 Ollama。")
        precondition(LocalPolish.statusText(vendor: "lmstudio", detection: down) == "偵測不到 LM Studio（localhost:1234），請先開啟 LM Studio 並啟動本機伺服器。")

        // Dropdown: saved model preselected; an undetected saved one is kept, marked and selected; none detected = empty.
        let found = LocalPolish.modelItems(models: ["a", "b", "c"], saved: "b")
        precondition(found.items.map { $0.id } == ["a", "b", "c"] && found.items.map { $0.label } == ["a", "b", "c"] && found.selected == 1)
        precondition(LocalPolish.modelItems(models: ["a", "b"], saved: "").selected == 0)
        let gone = LocalPolish.modelItems(models: ["a", "b"], saved: "gone")
        precondition(gone.items.map { $0.id } == ["a", "b", "gone"] && gone.items.last?.label == "gone（未偵測到）" && gone.selected == 2)
        precondition(LocalPolish.modelItems(models: [], saved: "").items.isEmpty && LocalPolish.modelItems(models: [], saved: "").selected == nil)
        precondition(LocalPolish.modelItems(models: [], saved: "gone").items.isEmpty && LocalPolish.modelItems(models: [], saved: "gone").selected == nil)

        // 測試 and 儲存 need a selected model.
        precondition(LocalPolish.canSubmit(model: "llama3"))
        precondition(!LocalPolish.canSubmit(model: ""))
        precondition(!LocalPolish.canSubmit(model: nil))

        // 測試 is also off while a test is running.
        precondition(LocalPolish.canTest(model: "llama3", testing: false))
        precondition(!LocalPolish.canTest(model: "llama3", testing: true))
        precondition(!LocalPolish.canTest(model: "", testing: false))
        precondition(!LocalPolish.canTest(model: nil, testing: false))

        // Wording.
        precondition(LocalPolish.pageTitle(vendor: "ollama") == "WhisperTyper · Ollama（本機）")
        precondition(LocalPolish.pageTitle(vendor: "lmstudio") == "WhisperTyper · LM Studio（本機）")
        precondition(LocalPolish.pickButton == "選模型…")
        precondition(LocalPolish.redetectButton == "重新偵測")
        precondition(LocalPolish.privacyNote == "模型在這台電腦上執行，文字不會送到雲端。")

        // GET /local_models/<vendor>: running/models/saved; anything malformed reads as not running.
        let parsed = LocalPolish.Detection.parse(["running": true, "models": ["a", "b"], "model": "b"])
        precondition(parsed == LocalPolish.Detection(running: true, models: ["a", "b"], saved: "b"))
        precondition(LocalPolish.Detection.parse(nil) == LocalPolish.Detection(running: false, models: [], saved: ""))
        precondition(LocalPolish.Detection.parse(["running": true, "models": [1, 2]]) == LocalPolish.Detection(running: false, models: [], saved: ""))

        // /health ollama / lmstudio: {"configured", "model"}.
        precondition(LocalPolish.State.parse(["configured": true, "model": "llama3"]) == LocalPolish.State(configured: true, model: "llama3"))
        precondition(LocalPolish.State.parse(nil) == LocalPolish.State(configured: false, model: ""))
        precondition(LocalPolish.State.parse(["configured": true, "model": 5]) == LocalPolish.State(configured: true, model: ""))

        print("✓ Local model page decisions match the shared rules")
    }
}
