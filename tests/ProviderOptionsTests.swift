import Foundation
@main
struct ProviderOptionsTests {
    static func main() {
        // Older server: no new fields -> exactly today's fixed Groq / DeepSeek.
        let old = ProviderOptions.parse(health: ["status": "ready", "polish": "groq"])
        precondition(old.polish.map { $0.id } == ["groq", "deepseek"])
        precondition(old.polish.map { $0.label } == ["Groq Qwen", "DeepSeek"])
        precondition(old.polish.allSatisfy { $0.needsKey })
        precondition(old.keys.map { $0.id } == ["groq", "deepseek"])
        precondition(old.keys.map { $0.label } == ["Groq", "DeepSeek"])

        // Current server: lists come from the table, in table order.
        let health: [String: Any] = [
            "polish_vendors": [["id": "groq", "label": "Groq Qwen", "needs_key": true],
                               ["id": "deepseek", "label": "DeepSeek", "needs_key": true],
                               ["id": "acme", "label": "Acme", "needs_key": false]],
            "key_vendors": [["id": "groq", "label": "Groq"], ["id": "deepseek", "label": "DeepSeek"],
                            ["id": "acme2", "label": "Acme2"]]]
        let now = ProviderOptions.parse(health: health)
        precondition(now.polish.map { $0.id } == ["groq", "deepseek", "acme"])
        precondition(now.polish.map { $0.needsKey } == [true, true, false])
        precondition(now.keys.map { $0.id } == ["groq", "deepseek", "acme2"])

        // Garbage or empty lists never leave the window empty: fall back.
        precondition(ProviderOptions.parse(health: ["polish_vendors": []]).polish.count == 2)
        precondition(ProviderOptions.parse(health: ["polish_vendors": "x", "key_vendors": [["id": 1]]]).keys.count == 2)
        precondition(ProviderOptions.parse(health: ["polish_vendors": [["id": "a"]]]).polish.map { $0.id } == ["groq", "deepseek"])

        // Row text matches today's window: first row keeps the warning in its own label,
        // later rows carry it in the title after a full-width space.
        let deepseek = PolishOption(id: "deepseek", label: "DeepSeek", needsKey: true)
        precondition(deepseek.rowTitle(keyPresent: false) == "DeepSeek　⚠ 尚未設定金鑰")
        precondition(deepseek.rowTitle(keyPresent: true) == "DeepSeek")
        let local = PolishOption(id: "lan", label: "LAN", needsKey: false)
        precondition(local.rowTitle(keyPresent: false) == "LAN")
        precondition(deepseek.sideWarning(keyPresent: false) == "⚠ 尚未設定金鑰")
        precondition(deepseek.sideWarning(keyPresent: true) == "")
        precondition(local.sideWarning(keyPresent: false) == "")

        // Menu / HUD names.
        precondition(old.polish.label(for: "deepseek") == "DeepSeek")
        precondition(old.polish.label(for: "groq") == "Groq Qwen")
        precondition(old.polish.label(for: nil) == "Groq Qwen")
        precondition(old.polish.label(for: "gone") == "Groq Qwen")
        // Key dialog text comes from /health key_details; an older server keeps today's Groq / DeepSeek text.
        let groqText = "貼上 Groq API Key（gsk_ 開頭、56 字元）。只存在這台電腦（~/.config/whispertyper/groq.key，權限 600），不會顯示或寫進紀錄。貼兩次會自動修正。"
        let deepseekText = "貼上 DeepSeek API Key。只存在這台電腦（~/.config/whispertyper/deepseek.key，權限 600），不會顯示或寫進紀錄。貼兩次會自動修正。"
        precondition(old.keyDialogMessage(vendor: "groq", name: "Groq") == groqText)
        precondition(old.keyDialogMessage(vendor: "deepseek", name: "DeepSeek") == deepseekText)
        precondition(old.keyDialogPlaceholder(vendor: "groq") == "gsk_…")
        precondition(old.keyDialogPlaceholder(vendor: "deepseek") == "sk-…")
        let withDetails = ProviderOptions.parse(health: [
            "key_vendors": [["id": "groq", "label": "Groq"], ["id": "acme", "label": "Acme"], ["id": "plain", "label": "Plain"]],
            "key_details": [
                "groq": ["key_file": "groq.key", "key_hint": "gsk_ 開頭、56 字元", "key_placeholder": "gsk_…"],
                "acme": ["key_file": "acme-token.txt", "key_hint": "acme- 開頭", "key_placeholder": "acme-…"]]])
        precondition(withDetails.keyDialogMessage(vendor: "groq", name: "Groq") == groqText)
        precondition(withDetails.keyDialogMessage(vendor: "acme", name: "Acme")
                     == "貼上 Acme API Key（acme- 開頭）。只存在這台電腦（~/.config/whispertyper/acme-token.txt，權限 600），不會顯示或寫進紀錄。貼兩次會自動修正。")
        precondition(withDetails.keyDialogPlaceholder(vendor: "acme") == "acme-…")
        // A vendor with no details: file name falls back to <id>.key, no hint, generic placeholder.
        precondition(withDetails.keyDialogMessage(vendor: "plain", name: "Plain")
                     == "貼上 Plain API Key。只存在這台電腦（~/.config/whispertyper/plain.key，權限 600），不會顯示或寫進紀錄。貼兩次會自動修正。")
        precondition(withDetails.keyDialogPlaceholder(vendor: "plain") == "API Key")
        precondition(ProviderOptions.parse(health: ["key_details": "garbage"]).keyDialogPlaceholder(vendor: "groq") == "gsk_…")

        print("✓ Provider options parse from /health, fall back to Groq/DeepSeek, and render today's row text")
    }
}
