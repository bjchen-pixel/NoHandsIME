# WhisperTyper · Windows

> **現況（2026-12-10）**：辨識預設走 Groq 雲端（沒有金鑰或連不上時改用本機），AI 整理可選 Groq Qwen 或 DeepSeek，支援詞彙檔；送字改由自製的系統輸入法（TSF 文字服務，[tsf/](tsf/)）插在游標處，跟 Linux、Mac 同一套架構。跟進方向見 [docs/PLATFORMS.md](../docs/PLATFORMS.md)；檔案位置總覽見 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)。

按**右邊 Alt** 開始錄音，再按一次結束 → 辨識（Groq 雲端或本機）→（可選）AI 整理 → 由 WhisperTyper 輸入法打進游標所在的輸入框；送不進去時複製並跳出文字視窗。
行為對齊 [`../shared/RULES.md`](../shared/RULES.md)。

## 用安裝檔安裝（給一般使用者）

執行 `WhisperTyper-Setup-<版本>.exe`（約 16 MB），一路按「下一步」。

- 裝在 `%LOCALAPPDATA%\Programs\WhisperTyper`。安裝時會詢問一次系統管理員權限，用來註冊 WhisperTyper 輸入法（讓文字能自動打進輸入框）；按「否」也能用，只是每次都改成跳視窗、手動貼上。
- 安裝時會下載 Python 3.12 與辨識元件，**需要網路**，約數分鐘；有 NVIDIA 顯示卡會再多下載約 2 GB。
- 沒有數位簽章：Windows 跳出「已保護您的電腦」時，按「其他資訊 → 仍要執行」。
- 安裝檔不含任何 DeepSeek 金鑰；要用 AI 整理，從系統匣選單自己設定。
- 解除安裝：「設定 → 應用程式」找 WhisperTyper（會再詢問一次系統管理員權限以移除輸入法註冊）。設定與金鑰（`%APPDATA%\WhisperTyper`、認證管理員）和已下載的模型會保留。

製作安裝檔（開發者）：裝好 [Inno Setup 6](https://jrsoftware.org/isinfo.php)（`winget install JRSoftware.InnoSetup`），在**公開版**（NoHandsIME）的資料夾執行 `installer\build.bat`，產出在 `installer\dist\`。需要 Visual Studio 2022 Build Tools（C++ 工作負載），用來編譯輸入法 DLL。安裝檔會附上 `LICENSE`、`ADDITIONAL-TERMS.md`、`CREDITS.md`。`build.bat` 會從微軟官方網址下載並驗證 Visual C++ 可轉發套件一起打包；安裝時若電腦的 VC++ 執行階段低於 14.40（新版辨識套件需要，太舊會一啟動就閃退），會詢問系統管理員權限後更新。用 `setup.bat` 開發安裝時不會自動更新，舊電腦請先裝 [VC++ 可轉發套件](https://aka.ms/vs/17/release/vc_redist.x64.exe)。

## 從原始碼安裝（開發者）

需求：Windows 10/11、[uv](https://docs.astral.sh/uv/)（`winget install astral-sh.uv`）。

```bat
cd WhisperTyper\windows
setup.bat
start.bat
```

第一次啟動會下載本機辨識模型到 Hugging Face 快取（沒有 Groq 金鑰、選了「本機」或連不上 Groq 時使用），之後離線可用：

| 電腦 | 辨識引擎 | 模型下載 | 36 秒語音辨識時間（RTX 3050 筆電實測） |
|------|----------|----------|------|
| 有 NVIDIA 顯示卡 | `large-v3-turbo`（顯示卡，int8_float16） | 1.6 GB | 約 1.8 秒 |
| 沒有 | `small`（CPU，int8） | 480 MB | 約 5.7 秒 |

`setup.bat` 偵測到 NVIDIA 顯示卡時，會另外安裝 CUDA 函式庫（約 2 GB，見 `requirements-gpu.txt`）。
較舊的 NVIDIA 顯示卡不支援 int8_float16 時，會自動改用顯示卡支援的格式（float16／int8／float32），仍用顯示卡加速。
顯示卡完全無法使用（AMD／Intel 顯示卡、驅動太舊、函式庫缺少、顯示記憶體不足）時自動改用 CPU，並跳出通知。
常駐時約占 1 GB 顯示記憶體。目前使用哪個引擎，看系統匣右鍵選單第一行（例如「● 待命 · Groq（雲端）」）。
右下角系統匣出現藍色麥克風圖示就是準備好了。

## 使用

| 操作 | 效果 |
|------|------|
| 右 Alt（單按放開） | 開始錄音，畫面下方出現紅色「錄音中」 |
| 再按右 Alt | 結束並辨識，文字打進游標位置 |
| 錄音中按 Esc | 取消，不辨識 |

- 右 Alt 搭配其他鍵（AltGr 組合）照常傳給系統，不會觸發錄音。
- 自動打進去時**不動剪貼簿**（你原本複製的東西還在）。
- 送不進去時（沒有游標、密碼或私密欄位、以系統管理員執行的程式、32 位元程式、輸入法沒註冊）：文字放進剪貼簿並跳出文字視窗，視窗上寫原因。
- 錄音裡沒有人聲（太小聲或只有環境聲）時不送辨識、不出字，避免雲端辨識對靜音吐出「謝謝觀看」之類的字幕幻覺。
- 金鑰在使用中被拒絕（過期、被撤銷）時跳通知，提醒到「服務與金鑰…」更換；這一句照規則退回本機辨識或規則整理。

系統匣圖示：藍＝待命、紅＝錄音中、黃＝辨識中。右鍵選單第一行是狀態與引擎，第二行是「上一句」的開頭（點一下複製整句；打進密碼欄的那句不顯示），接著可開始／停止錄音、切換模式（去贅字／AI 整理／原文）、說話語言、翻譯輸出；「設定」子選單有服務與金鑰…、自訂詞彙…、允許雲端 AI 潤飾、開機自動啟動；「疑難排解」子選單有開啟記錄檔、重啟並載入程式。

## 模式

| 模式 | 內容 |
|------|------|
| 原文 | 辨識結果轉台灣繁體＋全形標點 |
| 去贅字 | 再刪掉「嗯、呃、那個…」 |
| AI 整理（預設） | 用「服務與金鑰…」選的廠商（Groq Qwen 或 DeepSeek）去贅詞、處理改口；失敗、逾時或沒金鑰時自動退回「去贅字」 |

## 服務與金鑰（每位使用者自己設定）

系統匣右鍵 →「服務與金鑰…」開一個視窗：

- **語音辨識**：Groq（雲端，較準）或本機（不送雲端）。
- **AI 整理用哪一家**：Groq Qwen 或 DeepSeek。要不要用 AI 仍由上面的模式決定。
- **金鑰**：Groq、DeepSeek 各一列，顯示「尚未設定／尚未驗證／可以使用／被拒絕」，按「設定…」輸入（只顯示圓點），存檔後在背景驗證。Groq 一把金鑰同時給辨識與 AI 整理用。

金鑰讀取順序（兩家相同）：

1. 環境變數 `GROQ_API_KEY`／`DEEPSEEK_API_KEY`（有設時視窗會提示「在這裡更換不會生效」）
2. 檔案 `%APPDATA%\WhisperTyper\groq.key`／`deepseek.key`
3. Windows 認證管理員（視窗存在這裡，名稱 `WhisperTyper`）

送出的內容：辨識選 Groq 時送**錄音**；「AI 整理」模式且「允許雲端 AI 潤飾」打勾時送**辨識後的文字**。辨識選「本機」並取消勾選就完全離線。
**不要把金鑰提交到 git 或放進安裝包。**

## 設定與記錄

- 設定：`%APPDATA%\WhisperTyper\config`（`mode=raw|clean|ai`、`asr=groq|local`、`polish=groq|deepseek`、`deepseek=on|off`＝允許雲端 AI 潤飾）
- 詞彙檔：`%APPDATA%\WhisperTyper\vocabulary.txt`（系統匣「自訂詞彙…」開啟，沒有時會先建一份附範例的；專有名詞、固定改正，例如讓「public」不被聽錯。改完存檔下一句就生效）
- 記錄：`%APPDATA%\WhisperTyper\whispertyper.log`（只記長度與耗時，不記內容與金鑰）
- 換模型：環境變數 `WHISPERTYPER_MODEL`（例如 `small`、`medium`，或本機模型資料夾路徑）
- 指定裝置：環境變數 `WHISPERTYPER_DEVICE=cpu`（不用顯示卡）／`cuda`／`auto`（預設）

## 已知限制

- **系統管理員權限的視窗**（例如以系統管理員執行的終端機、記事本）在前景時，右 Alt 熱鍵收不到：Windows 不讓一般權限的程式攔截它的按鍵，右 Alt 會直接傳給那個視窗（例如記事本顯示選單快捷鍵字母），不會開始錄音。字也送不進這類視窗。
- **32 位元程式**還沒有對應的輸入法 DLL，會跳出文字視窗。
- **Chrome 的無痕視窗**：Chrome 把無痕視窗的每個欄位都標成「私密」，跟密碼框分不出來，所以一律不自動輸入，改跳視窗（文字已複製）。
- 密碼與私密欄位不自動輸入，但文字仍會放進剪貼簿（對齊 Mac）。開著 Win+V 剪貼簿歷程時要留意。
- 輸入法更新後，已經開著的程式要重開才會用新版（舊版照常能送字）。
- 防毒軟體可能把鍵盤 hook 視為可疑行為；公司電腦請依單位規定。

## 開發

```bat
run_tests.bat
```

純邏輯（熱鍵判斷、狀態機、送字用戶端與退路、設定、文字管線）皆有單元測試；
Win32 接線（`winio.py`、`recorder.py`、`ui.py`）與輸入法 DLL 靠實機驗證。

開發機要自動送字，得編譯並註冊輸入法（需要 VS 2022 Build Tools，會詢問一次系統管理員權限）：

```bat
tsf\build.bat 0.0.1-dev1
powershell -ExecutionPolicy Bypass -File tsf\register.ps1 tsf\build\WhisperTyperTip-0.0.1-dev1.dll
```

改了 DLL 要換版本字串重編，並用 `-Previous <舊dll>` 換註冊；開著的程式要重開才會載入新版。細節見 [tsf/README.md](tsf/README.md)。`setup.bat` 結束時會提醒輸入法是否已註冊。
