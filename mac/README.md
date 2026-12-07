# Mac 版原始碼

> **現況（2026-12-06）**：辨識走 Groq Whisper large-v3（失敗退回本機 mlx）、潤飾走 Groq Qwen 3.8-27B，送字已改走自製系統輸入法 **`WhisperTyperIM.app`（Input Method Kit）**——非 Apple 程式（VS Code、Electron、瀏覽器等）與 Safari 優先由 IMK 零奪焦送字並自動還原原本輸入法（如注音／ABC），原生 `com.apple.*` 程式走貼上優先、無法確認焦點時退回 IMK。架構總覽見 [docs/PLATFORMS.md](../docs/PLATFORMS.md) 與 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)。

Swift UI（選單列 App）與此目錄；Python 辨識後端仍在專案根目錄（`whisper_server.py`、`text_processing.py`、`voice_activity.py`、`venv/`），因為執行時會以「找得到 `whisper_server.py` 的目錄」當作專案根目錄，且 LaunchAgent 指向根目錄的 `build/WhisperTyper.app`。

## 全新安裝

需求：Apple Silicon、macOS 14 以上、Xcode Command Line Tools（`xcode-select --install`）、Python 3.12 以上。

在專案根目錄：

```bash
python3 -m venv venv
venv/bin/pip install -r mac/requirements.txt
./build.sh
./start.sh
```

金鑰從選單列圖示的「服務與金鑰…」設定：Groq（辨識＋AI 整理）與 DeepSeek（選用）各一列，貼上後存成 `~/.config/whispertyper/groq.key`／`deepseek.key`（權限 600；貼兩次會自動修正、存完立刻驗證）。也可以自己存進系統鑰匙圈（服務名稱 `GROQ_API_KEY`／`DEEPSEEK_API_KEY`）；兩邊都有時以檔案為準，環境變數又優先於檔案（視窗會提示）。同一個視窗也可以選辨識服務（Groq／本機）和 AI 整理用哪一家。接著照下方〈權限〉開啟麥克風與輔助使用。送字用的輸入法 `WhisperTyperIM` 由 `./build.sh` 安裝、App 啟動時自動註冊，不用手動加入。

## 編譯

在專案根目錄：

```bash
./build.sh
./start.sh
```

產出：`build/WhisperTyper.app`（已加入 `.gitignore`）。

## 權限

首次或重新簽章後，請在「系統設定 → 隱私權與安全性」開啟：

- 麥克風
- 輔助使用（Accessibility）

`./build.sh` 會覆寫 `build/WhisperTyper.app` 內的執行檔並重新 ad-hoc 簽章。簽章一變，macOS 可能把輔助使用權限視為新的程式而失效。更新後若右 Control 沒有反應，或 `/tmp/whisper_app.log` 出現 `AXIsProcessTrusted: false`、`Keyboard event tap unavailable`：到「系統設定 → 隱私權與安全性 → 輔助使用」移除舊的 WhisperTyper，再用 ⌘⇧G 加入目前這份 `build/WhisperTyper.app`，重新開啟。不要用關閉簽章檢查或輔助使用檢查來繞過。麥克風權限通常不用重開。本機 `venv`、模型、`~/.config/whispertyper/` 與聲音樣本都不要刪。

## 更新既有安裝

不需要重新 clone。在原本的專案目錄替換 `mac/main.swift`、`mac/SessionPolicy.swift` 後執行 `./build.sh`，從選單結束正在跑的 WhisperTyper，再 `./start.sh`。辨識服務若已在跑，可繼續用；這次修正只在 App 的貼上判斷。
