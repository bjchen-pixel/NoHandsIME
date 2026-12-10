# TSF 輸入法驗證（spike）

驗證 Windows 能不能像 Linux（IBus）、Mac（IMK）一樣，由自製系統輸入法把字送進輸入框。**沒有接進主程式**，只供驗證。正式版在 [../tsf/](../tsf/)（2026-12-10），兩者 GUID 不同、通道同名，不要同時註冊。

| 檔案 | 用途 |
|---|---|
| `whispertyper_tip.cpp` | TSF 文字服務 DLL。每個載入它的 TSF 執行緒開一條 `\.\pipe\WhisperTyperTip-<pid>-<tid>`，收到 UTF-16 文字就用 edit session 插在游標處，回一行 `hr=... ms=... note=...` |
| 兩種建置 | `whispertyper_tip.dll`：鍵盤類輸入法（要切換過去才載入）；`whispertyper_tip_speech.dll`：語音類（看能不能跟新注音同時載入、不用切換） |
| `tipctl.cpp` | 列出／讀取／切換目前工作階段的輸入法 |
| `send.py` | 測試送字：`python send.py --delay 3 [--switch] [--repeat 20] "文字"` |
| `build.bat` | 用 VS 2022 Build Tools 編譯到 `build\`（不進 git） |
| `register.ps1` | 以系統管理員註冊／移除（`-Unregister`） |

## 注意
- DLL 會被載入到打字的程式裡；已載入時檔案被鎖住，重編要用 `build.bat 2` 之類換檔名，或先移除註冊並關掉那些程式。
- 移除：`powershell -File register.ps1 build\whispertyper_tip.dll -Unregister`（speech 版同理）。
