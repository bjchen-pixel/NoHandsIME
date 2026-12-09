import Foundation
@main
struct CustomPolishTests {
    static func main() {
        // Radio side text: the model in grey once configured, 「尚未設定」 before.
        precondition(CustomPolish.sideText(configured: true, model: "llama3") == "· llama3")
        precondition(CustomPolish.sideText(configured: false, model: "") == "尚未設定")
        precondition(CustomPolish.sideText(configured: false, model: "llama3") == "尚未設定")
        precondition(CustomPolish.sideText(configured: true, model: "") == "")

        // Choosing the radio: select at once when set up, otherwise open the page first.
        precondition(CustomPolish.choiceAction(configured: true) == .select)
        precondition(CustomPolish.choiceAction(configured: false) == .openPage)

        // 「儲存」 and the key: untouched keeps, typed sets (even after clearing), clear-with-nothing clears.
        precondition(CustomPolish.keyAction(typed: "", cleared: false) == .keep)
        precondition(CustomPolish.keyAction(typed: "   ", cleared: false) == .keep)
        precondition(CustomPolish.keyAction(typed: " sk-new ", cleared: false) == .set("sk-new"))
        precondition(CustomPolish.keyAction(typed: "sk-new", cleared: true) == .set("sk-new"))
        precondition(CustomPolish.keyAction(typed: "", cleared: true) == .clear)
        // 「測試」 key: typed one, "" after clearing, nil (omit) when untouched.
        precondition(CustomPolish.testKey(typed: "sk-x ", cleared: false) == "sk-x")
        precondition(CustomPolish.testKey(typed: "", cleared: false) == nil)
        precondition(CustomPolish.testKey(typed: "", cleared: true) == "")
        precondition(CustomPolish.keyPlaceholder(hasKey: true, cleared: false) == "已存金鑰")
        precondition(CustomPolish.keyPlaceholder(hasKey: true, cleared: true) == "")
        precondition(CustomPolish.keyPlaceholder(hasKey: false, cleared: false) == "")
        precondition(CustomPolish.resultText(ok: true, message: "我們明天開會。") == "✓ 可以使用：我們明天開會。")
        precondition(CustomPolish.resultText(ok: false, message: "401 金鑰被拒絕") == "✗ 401 金鑰被拒絕")
        precondition(CustomPolish.urlNote == "https://；本機服務可用 http://localhost")
        precondition(CustomPolish.privacyNote == "自訂服務的隱私條款與效果，請自行確認。")
        precondition(CustomPolish.testingText == "測試中…")

        // Server replies. GET /custom_polish -> saved settings; configured needs both url and model.
        let saved = CustomPolish.State.parse(["base_url": "https://a.example/v1", "model": "llama3", "has_key": true])
        precondition(saved.baseURL == "https://a.example/v1" && saved.model == "llama3" && saved.hasKey && saved.configured)
        let half = CustomPolish.State.parse(["base_url": "https://a.example/v1", "model": "", "has_key": false])
        precondition(!half.configured && !half.hasKey)
        precondition(CustomPolish.State.parse(nil) == CustomPolish.State(baseURL: "", model: "", hasKey: false))
        precondition(CustomPolish.State.parse(["base_url": 5, "model": []]) == CustomPolish.State(baseURL: "", model: "", hasKey: false))

        // POST /custom_polish/test: success shows the polished sample, failure the server's message.
        let good = CustomPolish.testOutcome(status: 200, json: ["ok": true, "message": "測試成功，整理結果：我們明天開會。", "text": "我們明天開會。"])
        precondition(good.ok && good.message == "我們明天開會。")
        let bad = CustomPolish.testOutcome(status: 200, json: ["ok": false, "message": "401 金鑰被拒絕"])
        precondition(!bad.ok && bad.message == "401 金鑰被拒絕")
        let none = CustomPolish.testOutcome(status: 0, json: nil)
        precondition(!none.ok && none.message == "辨識引擎未回應，請稍後再試。")
        // An ok reply without text still says something.
        precondition(CustomPolish.testOutcome(status: 200, json: ["ok": true, "message": "好"]).message == "好")

        // POST /custom_polish and /provider_key/custom: ok only on 200 + success; else the server's error.
        precondition(CustomPolish.saveOutcome(status: 200, json: ["success": true]).ok)
        let refused = CustomPolish.saveOutcome(status: 400, json: ["success": false, "error": "網址要以 https:// 開頭"])
        precondition(!refused.ok && refused.message == "網址要以 https:// 開頭")
        let down = CustomPolish.saveOutcome(status: 0, json: nil)
        precondition(!down.ok && down.message == "辨識引擎未回應，請稍後再試。")
        precondition(!CustomPolish.saveOutcome(status: 200, json: ["success": false]).ok)

        // The "last sentence" label names the custom service and its model, never an address.
        precondition(CustomPolish.engineLabel("custom:llama3") == "自訂：llama3")
        precondition(CustomPolish.engineLabel("custom:qwen3:8b") == "自訂：qwen3:8b")
        precondition(CustomPolish.engineLabel("custom") == "自訂")
        precondition(CustomPolish.engineLabel("groq:qwen/qwen3.8-27b") == nil)
        precondition(CustomPolish.engineLabel("customer") == nil)
        precondition(CustomPolish.engineLabel("ollama:qwen3.5:4b") == "Ollama：qwen3.5:4b")
        precondition(CustomPolish.engineLabel("ollama") == "Ollama")
        precondition(CustomPolish.engineLabel("lmstudio:qwen3-4b") == "LM Studio：qwen3-4b")
        precondition(CustomPolish.engineLabel("lmstudio") == "LM Studio")
        precondition(CustomPolish.engineLabel("ollamax") == nil)

        print("✓ Custom page decisions match the shared rules")
    }
}
