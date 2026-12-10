# Windows 系統輸入法（TSF 文字服務）

Windows 版的送字管道：語音類 TSF 文字服務會跟使用者的鍵盤輸入法（例如微軟注音）一起載入每個 TSF 執行緒，不用切換輸入法。主程式用 [`whispertyper_win/tsf_client.py`](../whispertyper_win/tsf_client.py) 把文字交給前景程式裡的這個服務，由它插在游標處。驗證過程見 [docs/PLATFORMS.md](../../docs/PLATFORMS.md)〈Windows〉，切片見 docs/v2/PLAN.md S10。

| 檔案 | 用途 |
|---|---|
| `whispertyper_tip.cpp` | 文字服務 DLL。開頭註解寫明通道協定與安全設定 |
| `build.bat <版本>` | 用 VS 2022 Build Tools（C++）編出 `build\WhisperTyperTip-<版本>.dll`（`build\` 不進 git）。`set WT_EXTRA_CFLAGS=/DWT_DEBUG` 編除錯版，診斷寫到 `%TEMP%\WhisperTyperTip-debug.log`（不含送出的文字） |
| `register.ps1` | 註冊／移除（一次 UAC）。`-Previous <舊dll>` 先移除舊版、`-RemoveSpike` 移除 `tsf_spike` 的驗證版 |
| `try_send.py` | 手動實測：等指定程式（和標題）連續在前景 N 秒才送一次，印出結果 |

## 協定

通道 `\\.\pipe\WhisperTyperTip-<pid>-<tid>`；用戶端寫入 UTF-16LE 文字，服務回一行 `hr=0x%08X ms=%.2f note=<token>`，token 為 `inserted`、`password`、`no_focus`、`not_active`、`timeout`、`error`。用戶端收到 `password`、`timeout`、或寫入後沒有回覆就停手，不再送其他通道（避免重複輸入）。

## 雷區

- **已載入的 DLL 不會換新**：註冊新檔只影響之後才啟用文字服務的執行緒，開著的程式繼續用舊檔（檔案也被鎖住），要重開那些程式。所以每版用不同檔名；移除註冊也不會讓開著的程式卸載它。
- **Chrome 的密碼框只回報 `IS_PRIVATE`（61）**，無痕視窗的每個欄位也一樣，分不出來，所以 61 一律拒收（2026-12-10 定案）：無痕視窗會退回剪貼簿＋視窗。
- **游標要是使用者點進去的**：在 Chrome 不在前景時用 JavaScript `focus()` 放進去的游標，服務回報 `inserted` 但字沒出現在任何地方（2026-12-10 實測一次）。正常使用不會遇到；測試時要親手點輸入框。
- 只有 64 位元；32 位元程式、以系統管理員執行的程式（通道有高完整性標籤，一般權限連不上）走退路。
