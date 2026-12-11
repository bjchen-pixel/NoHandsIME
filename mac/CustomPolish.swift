import Foundation

/// Decisions behind the 「自訂（OpenAI 相容）…」 page. Same rules and wording as providers.py's
/// custom_* helpers (Linux/Windows); the window only displays what these return.
enum CustomPolish {
    enum ChoiceAction: Equatable { case select, openPage }

    /// Grey text beside the radio: 「· <model>」 when configured, else 「尚未設定」.
    static func sideText(configured: Bool, model: String) -> String {
        guard configured else { return NSLocalizedString("尚未設定", comment: "") }
        return model.isEmpty ? "" : "· " + model
    }

    /// Choosing the radio: select it at once if set up, else open the page first.
    static func choiceAction(configured: Bool) -> ChoiceAction {
        configured ? .select : .openPage
    }

    enum KeyAction: Equatable { case keep, set(String), clear }

    /// What 「儲存」 does with the key. `typed` is the key field, `cleared` whether 「清除金鑰」 was pressed.
    static func keyAction(typed: String, cleared: Bool) -> KeyAction {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty { return .set(text) }
        return cleared ? .clear : .keep
    }

    /// The key a 「測試」 sends: typed, "" after clearing, nil (omit) when untouched so the server may
    /// apply the stored key to the stored URL.
    static func testKey(typed: String, cleared: Bool) -> String? {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty { return text }
        return cleared ? "" : nil
    }

    static func keyPlaceholder(hasKey: Bool, cleared: Bool) -> String {
        hasKey && !cleared ? NSLocalizedString("已存金鑰", comment: "") : ""
    }

    static func resultText(ok: Bool, message: String) -> String {
        (ok ? NSLocalizedString("✓ 可以使用：", comment: "") : "✗ ") + message
    }

    /// Label for a polish engine name from the server ("custom:<model>", "ollama:<model>", "lmstudio:<model>",
    /// or the bare vendor id when no model is set); nil for others.
    static func engineLabel(_ engine: String) -> String? {
        for (id, label) in [("custom", NSLocalizedString("自訂", comment: "")), ("ollama", "Ollama"), ("lmstudio", "LM Studio")] {
            if engine == id { return label }
            if engine.hasPrefix(id + ":") { return label + NSLocalizedString("：", comment: "") + engine.dropFirst(id.count + 1) }
        }
        return nil
    }

    static let urlNote = NSLocalizedString("https://；本機服務可用 http://localhost", comment: "")
    static let privacyNote = NSLocalizedString("自訂服務的隱私條款與效果，請自行確認。", comment: "")
    static let testingText = NSLocalizedString("測試中…", comment: "")

    static let unreachable = NSLocalizedString("辨識引擎未回應，請稍後再試。", comment: "")

    /// Saved settings from GET /custom_polish. Never holds the key, only whether one is stored.
    struct State: Equatable {
        var baseURL: String
        var model: String
        var hasKey: Bool
        var configured: Bool { !baseURL.isEmpty && !model.isEmpty }

        static func parse(_ json: [String: Any]?) -> State {
            State(baseURL: json?["base_url"] as? String ?? "", model: json?["model"] as? String ?? "",
                  hasKey: json?["has_key"] as? Bool ?? false)
        }
    }

    /// Reply of POST /custom_polish/test: the polished sample on success, the server's message otherwise.
    static func testOutcome(status: Int, json: [String: Any]?) -> (ok: Bool, message: String) {
        guard status == 200, let json = json, let ok = json["ok"] as? Bool else { return (false, unreachable) }
        if ok { return (true, json["text"] as? String ?? json["message"] as? String ?? "") }
        return (false, json["message"] as? String ?? unreachable)
    }

    /// Reply of a save (POST /custom_polish or /provider_key/custom): ok only on 200 + success.
    static func saveOutcome(status: Int, json: [String: Any]?) -> (ok: Bool, message: String) {
        if status == 200, json?["success"] as? Bool == true { return (true, "") }
        return (false, json?["error"] as? String ?? unreachable)
    }
}
