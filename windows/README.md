# WhisperTyper · Windows

> **現況（2026-12-05）**：仍是第一版（本機辨識＋DeepSeek，送字是「查焦點＋模擬 Ctrl+V」），尚未接 Groq 與詞彙檔，也還不會在當掉後自動重開。跟進方向見 [docs/PLATFORMS.md](../docs/PLATFORMS.md)；檔案位置總覽見 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)。

按**右邊 Alt** 開始錄音，再按一次結束 → 本機辨識 →（可選）DeepSeek 整理 → 有游標就貼上，沒有就複製並跳出文字視窗。
行為對齊 [`../shared/RULES.md`](../shared/RULES.md)。

## 安裝（第一次）

需求：Windows 10/11、[uv](https://docs.astral.sh/uv/)（`winget install astral-sh.uv`）。

```bat
cd WhisperTyper\windows
setup.bat
start.bat
```

第一次啟動會下載辨識模型到 Hugging Face 快取，之後離線可用：

| 電腦 | 辨識引擎 | 模型下載 | 36 秒語音辨識時間（RTX 3050 筆電實測） |
|------|----------|----------|------|
| 有 NVIDIA 顯示卡 | `large-v3-turbo`（顯示卡，int8_float16） | 1.6 GB | 約 1.8 秒 |
| 沒有 | `small`（CPU，int8） | 480 MB | 約 5.7 秒 |

`setup.bat` 偵測到 NVIDIA 顯示卡時，會另外安裝 CUDA 函式庫（約 2 GB，見 `requirements-gpu.txt`）。
較舊的 NVIDIA 顯示卡不支援 int8_float16 時，會自動改用顯示卡支援的格式（float16／int8／float32），仍用顯示卡加速。
顯示卡完全無法使用（AMD／Intel 顯示卡、驅動太舊、函式庫缺少、顯示記憶體不足）時自動改用 CPU，並跳出通知。
常駐時約占 1 GB 顯示記憶體。目前使用哪個引擎，看系統匣右鍵選單第二行。
右下角系統匣出現藍色麥克風圖示就是準備好了。

## 使用

| 操作 | 效果 |
|------|------|
| 右 Alt（單按放開） | 開始錄音，畫面下方出現紅色「錄音中」 |
| 再按右 Alt | 結束並辨識，文字貼到游標位置 |
| 錄音中按 Esc | 取消，不辨識 |

- 右 Alt 搭配其他鍵（AltGr 組合）照常傳給系統，不會觸發錄音。
- 結果**一律留在剪貼簿**，之後可以再 Ctrl+V。
- 沒有可編輯欄位、密碼欄位、或貼上失敗時：跳出文字視窗（文字已複製）。

系統匣圖示：藍＝待命、紅＝錄音中、黃＝辨識中。右鍵選單可切換模式、開關 DeepSeek、設定金鑰、開機自動啟動、看記錄檔。

## 模式

| 模式 | 內容 |
|------|------|
| 原文 | 辨識結果轉台灣繁體＋全形標點 |
| 本機去贅詞 | 再刪掉「嗯、呃、那個…」 |
| AI 整理（預設） | DeepSeek 去贅詞、處理改口；失敗、逾時或沒金鑰時自動退回「本機去贅詞」 |

## DeepSeek 金鑰（每位使用者自己設定）

讀取順序：

1. 環境變數 `DEEPSEEK_API_KEY`
2. 檔案 `%APPDATA%\WhisperTyper\deepseek.key`
3. Windows 認證管理員（系統匣 →「設定 DeepSeek 金鑰…」會存在這裡，名稱 `WhisperTyper`）

只有「AI 整理」模式且「允許送到 DeepSeek」打勾時，**辨識後的文字**（不含錄音）才會送出。取消勾選就完全離線。
**不要把金鑰提交到 git 或放進安裝包。**

## 設定與記錄

- 設定：`%APPDATA%\WhisperTyper\config`（`mode=raw|clean|ai`、`deepseek=on|off`）
- 記錄：`%APPDATA%\WhisperTyper\whispertyper.log`（只記長度與耗時，不記內容與金鑰）
- 換模型：環境變數 `WHISPERTYPER_MODEL`（例如 `small`、`medium`，或本機模型資料夾路徑）
- 指定裝置：環境變數 `WHISPERTYPER_DEVICE=cpu`（不用顯示卡）／`cuda`／`auto`（預設）

## 已知限制

- **系統管理員權限的視窗**（例如以系統管理員執行的終端機）送不進去，會改成跳出文字視窗。
- Chrome、Electron 類程式無法確認可編輯游標時，顯示結果視窗，不直接嘗試貼上。三個平台同樣只在確認可編輯焦點後自動貼上。
- 「貼上失敗」只能偵測送鍵失敗；目標程式默默不收貼上時偵測不到。
- 密碼欄位不自動貼上，但文字仍會放進剪貼簿（對齊 Mac）。開著 Win+V 剪貼簿歷程時要留意。
- 防毒軟體可能把鍵盤 hook 視為可疑行為；公司電腦請依單位規定。

## 開發

```bat
run_tests.bat
```

純邏輯（熱鍵判斷、狀態機、送出判斷、設定、文字管線）皆有單元測試；
Win32 接線（`winio.py`、`recorder.py`、`ui.py`、`app.py`）靠實機驗證。
