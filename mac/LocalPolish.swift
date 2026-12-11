import Foundation

/// Decisions behind the local-model page (Ollama, LM Studio). Same rules and wording as providers.py's
/// local_* helpers (Linux/Windows); the window only displays what these return.
enum LocalPolish {
    enum ChoiceAction: Equatable { case select, openPage }

    /// Vendors that use the local page, in table order.
    static let vendors = ["ollama", "lmstudio"]
    static func isLocal(_ vendor: String) -> Bool { vendors.contains(vendor) }

    /// Grey text beside the radio: 「· <model>」 once a model is chosen, else 「尚未選模型」.
    static func sideText(configured: Bool, model: String) -> String {
        guard configured else { return NSLocalizedString("尚未選模型", comment: "") }
        return model.isEmpty ? "" : "· " + model
    }

    /// Choosing the radio: select at once if a model is saved, else open the page first.
    static func choiceAction(configured: Bool) -> ChoiceAction {
        configured ? .select : .openPage
    }

    /// Result of detection (GET /local_models/<vendor>); `saved` is the model already chosen, "" if none.
    struct Detection: Equatable {
        var running: Bool
        var models: [String]
        var saved: String

        /// Anything malformed reads as 「not running」.
        static func parse(_ json: [String: Any]?) -> Detection {
            guard let running = json?["running"] as? Bool, let models = json?["models"] as? [String] else {
                return Detection(running: false, models: [], saved: "")
            }
            return Detection(running: running, models: models, saved: json?["model"] as? String ?? "")
        }
    }

    /// Saved choice from /health (`ollama` / `lmstudio`): {"configured", "model"}.
    struct State: Equatable {
        var configured: Bool
        var model: String

        static func parse(_ json: [String: Any]?) -> State {
            State(configured: json?["configured"] as? Bool ?? false, model: json?["model"] as? String ?? "")
        }
    }

    private static let labels = ["ollama": NSLocalizedString("Ollama（本機）", comment: ""), "lmstudio": NSLocalizedString("LM Studio（本機）", comment: "")]
    private static let noModels = [
        "ollama": NSLocalizedString("Ollama 已開啟，但沒有可用的聊天模型。請先用 ollama pull 下載模型。", comment: ""),
        "lmstudio": NSLocalizedString("LM Studio 已開啟，但沒有可用的聊天模型。請先在 LM Studio 下載模型。", comment: "")]
    private static let notRunning = [
        "ollama": NSLocalizedString("偵測不到 Ollama（localhost:11434），請先開啟 Ollama。", comment: ""),
        "lmstudio": NSLocalizedString("偵測不到 LM Studio（localhost:1234），請先開啟 LM Studio 並啟動本機伺服器。", comment: "")]

    static let detectingText = NSLocalizedString("偵測中…", comment: "")
    static let pickButton = NSLocalizedString("選模型…", comment: "")
    static let redetectButton = NSLocalizedString("重新偵測", comment: "")
    static let privacyNote = NSLocalizedString("模型在這台電腦上執行，文字不會送到雲端。", comment: "")

    static func pageTitle(vendor: String) -> String { "WhisperTyper · " + (labels[vendor] ?? vendor) }

    /// Status line; nil detection means it is still running.
    static func statusText(vendor: String, detection: Detection?) -> String {
        guard let detection = detection else { return detectingText }
        if !detection.running { return notRunning[vendor] ?? "" }
        return detection.models.isEmpty ? (noModels[vendor] ?? "") : String(format: NSLocalizedString("找到 %d 個模型", comment: ""), detection.models.count)
    }

    /// Dropdown: the saved model is preselected; one that was not detected is appended as
    /// 「<id>（未偵測到）」 and selected; nothing detected means an empty, unselected list.
    static func modelItems(models: [String], saved: String) -> (items: [(id: String, label: String)], selected: Int?) {
        if models.isEmpty { return ([], nil) }
        var items = models.map { (id: $0, label: $0) }
        if let index = models.firstIndex(of: saved) { return (items, index) }
        if !saved.isEmpty {
            items.append((id: saved, label: saved + NSLocalizedString("（未偵測到）", comment: "")))
            return (items, items.count - 1)
        }
        return (items, 0)
    }

    /// 「測試」 and 「儲存」 are enabled only while a model is selected.
    static func canSubmit(model: String?) -> Bool { !(model ?? "").isEmpty }

    /// 「測試」 needs a selected model and no test already running.
    static func canTest(model: String?, testing: Bool) -> Bool { canSubmit(model: model) && !testing }
}
