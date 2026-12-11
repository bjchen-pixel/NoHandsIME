import Foundation

/// One polish choice in 「服務與金鑰…」, built from the provider table via /health.
struct PolishOption: Equatable {
    let id: String
    let label: String
    let needsKey: Bool

    /// Row title for rows after the first: the missing-key warning rides in the title.
    func rowTitle(keyPresent: Bool) -> String {
        label + (needsKey && !keyPresent ? NSLocalizedString("　⚠ 尚未設定金鑰", comment: "") : "")
    }

    /// Warning shown in the separate label beside the first row.
    func sideWarning(keyPresent: Bool) -> String {
        needsKey && !keyPresent ? NSLocalizedString("⚠ 尚未設定金鑰", comment: "") : ""
    }
}

struct KeyOption: Equatable {
    let id: String
    let label: String
}

/// What the key dialog shows for one vendor, from /health key_details (the provider table).
struct KeyDetail: Equatable {
    let keyFile: String
    let hint: String
    let placeholder: String
}

struct ProviderOptions: Equatable {
    let polish: [PolishOption]
    let keys: [KeyOption]
    var details: [String: KeyDetail] = [:]

    /// What an older server (no vendor lists in /health) always meant.
    static let fallbackPolish = [PolishOption(id: "groq", label: "Groq Qwen", needsKey: true),
                                 PolishOption(id: "deepseek", label: "DeepSeek", needsKey: true)]
    static let fallbackKeys = [KeyOption(id: "groq", label: "Groq"), KeyOption(id: "deepseek", label: "DeepSeek")]

    /// What an older server (no key_details in /health) always showed.
    static let fallbackDetails = [
        "groq": KeyDetail(keyFile: "groq.key", hint: NSLocalizedString("gsk_ 開頭、56 字元", comment: ""), placeholder: "gsk_…"),
        "deepseek": KeyDetail(keyFile: "deepseek.key", hint: "", placeholder: "sk-…")]

    /// Text of the 設定金鑰 dialog; the file name falls back to "<id>.key" when the table gave none.
    func keyDialogMessage(vendor: String, name: String) -> String {
        let detail = details[vendor]
        let hint = (detail?.hint ?? "").isEmpty ? "" : String(format: NSLocalizedString("（%@）", comment: ""), detail!.hint)
        return String(format: NSLocalizedString("貼上 %@ API Key%@。", comment: ""), name, hint)
            + String(format: NSLocalizedString("只存在這台電腦（~/.config/whispertyper/%@，權限 600），不會顯示或寫進紀錄。貼兩次會自動修正。", comment: ""), detail?.keyFile ?? vendor + ".key")
    }

    func keyDialogPlaceholder(vendor: String) -> String {
        details[vendor]?.placeholder ?? "API Key"
    }

    /// Lists from a /health response; an absent, empty or malformed list falls back to Groq + DeepSeek.
    static func parse(health: [String: Any]) -> ProviderOptions {
        var polish: [PolishOption] = []
        if let rows = health["polish_vendors"] as? [[String: Any]] {
            for row in rows {
                guard let id = row["id"] as? String, let label = row["label"] as? String else { return fallback }
                polish.append(PolishOption(id: id, label: label, needsKey: row["needs_key"] as? Bool ?? true))
            }
        }
        var keys: [KeyOption] = []
        if let rows = health["key_vendors"] as? [[String: Any]] {
            for row in rows {
                guard let id = row["id"] as? String, let label = row["label"] as? String else { return fallback }
                keys.append(KeyOption(id: id, label: label))
            }
        }
        var details = fallbackDetails
        if let table = health["key_details"] as? [String: [String: Any]] {
            details = [:]
            for (id, row) in table {
                if let file = row["key_file"] as? String {
                    details[id] = KeyDetail(keyFile: file, hint: row["key_hint"] as? String ?? "",
                                            placeholder: row["key_placeholder"] as? String ?? "API Key")
                }
            }
        }
        return ProviderOptions(polish: polish.isEmpty ? fallbackPolish : polish,
                               keys: keys.isEmpty ? fallbackKeys : keys, details: details)
    }

    static let fallback = ProviderOptions(polish: fallbackPolish, keys: fallbackKeys, details: fallbackDetails)
}

extension Array where Element == PolishOption {
    /// Display name of the chosen polish vendor; Groq Qwen when unknown (today's default).
    func label(for id: String?) -> String {
        first { $0.id == id }?.label ?? "Groq Qwen"
    }
}
