# 三平台架構對照：Linux 改走系統輸入法之後

> 建立：2026-12-05。給在 Mac mini（或之後在 Windows）接手、想讓那邊跟 Linux 走同一套架構的人（或 Claude Code）看。
> 總綱見 .claude/CLAUDE.md〈總綱〉；Linux 的實作過程與實測紀錄見 PLAN.md 切片 S8、〈目前進度〉2026-12-05、〈雷區〉。

## 結論：是的，已經分成兩條路

分歧點**只在最後一步「把字送進輸入框」**。前面的辨識、潤飾、詞彙，Linux 與 Mac 走的是同一套共用模組。

| 路線 | 送字方式 | 誰在用 |
|---|---|---|
| **新路線**（2026-12-05 總綱） | 交給**系統輸入法**送字：輸入框在哪裡由系統決定，我們不判斷 | Linux（IBus，S8 已部署）、Mac（自製 Input Method Kit 輸入法，2026-12-05 實測通過）、Windows（自製 TSF 文字服務，2026-12-10 接上，PLAN S10） |
| **舊路線**（第一版到第二版前期） | 自己用**無障礙資訊**找輸入框、判斷能不能打字，再**模擬貼上快捷鍵** | Linux、Mac 只在系統輸入法走不通時當退路；Windows 2026-12-10 起整條拿掉 |

舊路線的問題：Chromium／Electron 系程式（Brave、Chrome、antigravity-ide、VS Code）的無障礙資訊常常查不到輸入框，只能退回「複製＋提示視窗」，要使用者自己貼。Linux 統計 178 次成功、19 次退回，退回的全是這類程式。Mac 也遇過同類問題（commit `55f762d` 為瀏覽器另外開啟無障礙支援）。模擬按鍵和讀其他程式的無障礙資訊，也都是系統安全機制會管的權限。

新路線在 Linux 實測：Brave、Chrome、VS Code、antigravity-ide 都能直接送進去，送字本身約 0.05 秒。

## 各層對照（2026-12-05 現況）

| 層 | Linux | Mac mini | Windows |
|---|---|---|---|
| 熱鍵 | GNOME 自訂快捷鍵 → `voicetyper-toggle` → socket | Swift App 的 CGEventTap（預設右 Control） | Python 低階鍵盤 hook（右 Alt） |
| 錄音 | `pw-record` | Swift（AVAudio） | Python `recorder.py` |
| 辨識 | **Groq whisper-large-v3**，失敗退回本機 faster-whisper small | **Groq**（`cloud_asr.py`，記憶體 WAV），失敗退回本機 mlx large-v3-turbo。large-v3 要 Mac 端 `git pull` 後重啟後端才生效 | **本機** faster-whisper（獨顯），沒有接 Groq |
| 潤飾 | **Groq Qwen 3.8-27B**（`cloud_polish.py`），失敗退回規則整理 | 同 Linux | **DeepSeek**（`pipeline.py`），第一版規則 |
| 詞彙檔 | `~/.config/voicetyper/vocabulary.txt`（`vocabulary.py`） | `~/.config/whispertyper/vocabulary.txt`＋Swift 選單詞彙 | 無 |
| 簡繁轉換 | `s2tw`（只轉字） | `s2twp`（共用 `text_processing.py`，會把「權限」改成「許可權」） | `s2twp` |
| **送字** | **IBus 臨時切到自己的引擎 → `commit_text` → 切回原引擎（新酷音）** | **TIS 臨時切到自製輸入法 WhisperTyperIM → `insertText` → 切回原輸入法（注音或 ABC）** | **語音類 TSF 文字服務（跟使用者的輸入法並存、不切換）→ 用前景程式的 pid 找通道 → edit session 插在游標處**（`tsf_client.py`、`windows/tsf/`，見下方〈Windows〉） |
| 密碼欄 | 輸入框宣告的用途是密碼／PIN → 不送字，改跳提示視窗 | 切換前、拿到輸入框後各查一次「安全輸入」，是就不送字、不貼上，改跳結果視窗（查不到也當成密碼欄） | 欄位 input scope 是密碼／PIN／私密（`IS_PRIVATE`）→ 不送字，複製＋結果視窗（Chrome 無痕視窗也因此不送） |
| 退路 | IBus 不在、引擎拿不到焦點 → 舊的 AT-SPI＋ydotool 貼上 → 再不行就複製＋zenity 視窗 | 輸入法不在、拿不到輸入框 → 舊的 AX＋Cmd+V → 再不行就複製＋結果視窗 | 通道不在、沒焦點、權限較高的程式、逾時 → 直接複製＋結果視窗（不模擬貼上） |
| 需要的權限 | 無特殊權限（IBus 本來就是使用者的輸入法框架） | 輔助使用（熱鍵 CGEventTap 與退路仍要）；輸入法要在「系統設定 → 鍵盤 → 輸入方式」加入一次 | 安裝時一次系統管理員權限（註冊輸入法，寫 HKLM）；送不進以系統管理員身分執行的程式（通道有高完整性標籤） |

[shared/RULES.md](../shared/RULES.md)〈送出行為〉寫的是舊路線的規則，Linux、Mac 只在系統輸入法走不通時才照它做；Windows 2026-12-10 起不再模擬貼上（該檔已加註）。

## Linux 新架構怎麼運作（要移植的是「做法」，不是程式碼）

```
服務啟動
 └─ 向 IBus 註冊自己的引擎 whispertyper（不出現在使用者的輸入法清單，只在送字時用）

按停 → 辨識 → 潤飾 → 得到文字
 ├─ 1. 記下目前的引擎（例如 chewing）
 ├─ 2. 把全域引擎切到 whispertyper（0.01–0.03 秒）
 ├─ 3. 等系統把焦點交給我們的引擎（focus_in，最多 0.3 秒）
 │     沒等到 → 結果 ibus_no_focus → 走舊的貼上退路
 ├─ 4. 輸入框宣告是密碼／PIN？（宣告比 focus_in 晚幾十毫秒到，再等最多 0.15 秒）
 │     是 → ibus_secure → 不送字、不貼上，複製＋提示視窗
 ├─ 5. commit_text(文字) → 系統把字放進焦點輸入框
 └─ 6. 切回第 1 步的引擎；但如果使用者這段時間自己換了輸入法，就不覆蓋
```

程式分兩層，方便測試：

| 檔案 | 內容 |
|---|---|
| [linux/ibus_commit.py](../linux/ibus_commit.py) | **純判斷邏輯**（不 import gi）：切換、等焦點、密碼欄、送字、還原的順序與各種失敗結果。所有 IBus 操作都透過一個介面物件（`available`、`current_engine`、`switch`、`wait_focus`、`is_secure`、`commit`、`restore`），測試用假的 |
| [linux/ibus_backend.py](../linux/ibus_backend.py) | IBus 實際接線（GObject Introspection），服務裡常駐一條 GLib 執行緒 |
| [linux/voicetyper.py](../linux/voicetyper.py) `perform_delivery()` | 先試 IBus；`ibus_committed` 結束、`ibus_secure` 走提示視窗、其他結果走舊路線 |
| [linux/60-ibus-restore.conf](../linux/60-ibus-restore.conf) | systemd drop-in：服務停止後補設回原引擎（見下方雷區） |

設定 `delivery=paste` 可以整個切回舊路線。

### 移植時一定要保留的行為（Linux 驗收過的規格）

1. 送字前先記住使用者原本的輸入法，送完切回去；**永遠不要「還原」成自己的引擎**（記住的是最後一個不是自己的引擎）。
2. 使用者在送字途中自己換了輸入法 → 不覆蓋。
3. 密碼欄一律不送字，也不退回貼上（舊的無障礙判斷可能把瀏覽器的密碼欄誤判成一般欄位）。判斷出錯時當成密碼欄處理（寧可不送）。
4. 任何一步出錯都不丟例外，回報結果代碼，由上層決定退路；出錯也要嘗試切回原輸入法。
5. 空白文字不送。
6. 服務被關掉或當掉時，使用者的輸入法不能卡在我們的引擎上。

### Linux 踩過的雷

- **我們的引擎程序一結束，ibus-daemon 就把全域引擎清空**（連帶使用者的新酷音也沒了）。正式服務靠 systemd `ExecStopPost` 在 0.5 秒後補設回去。Mac、Windows 要想好對應的「App 結束時恢復輸入法」機制。
- **密碼欄的用途宣告比焦點晚到**幾十毫秒（Brave 實測），拿到焦點後要再等一下才判斷。
- **測試送字會送到當下的焦點**：曾經誤送進 VS Code 的對話框。測試前先確認焦點在哪裡。
- 2026-12-05 GNOME Shell 當掉重新登入後，服務沒有自動重啟。這是服務設定的問題，跟送字架構無關，已修正，見下方〈自動啟動與自動恢復〉。

## Mac mini 要走同一條路：系統輸入法（Input Method Kit）

> **2026-12-05 已完成並實測**（commit `11a9c23`、`801fd53`，PLAN 切片 S9）。下面的對應表與驗證清單是動工前寫的，保留作設計脈絡；實際做法見〈實作結果〉。

### 實作結果（2026-12-05）

- **程式**：`mac/IMKCommit.swift`（送字判斷，純 Swift，18 個測試，對應 `ibus_commit.py`）、`mac/IMKBackend.swift`（TIS 切換與 socket，對應 `ibus_backend.py`）、`mac/imk/`（輸入法本體 WhisperTyperIM，`build.sh` 編譯、簽章並裝到 `~/Library/Input Methods/`）。
- **行程間通訊**：本機 Unix socket `~/Library/Application Support/WhisperTyper/imk.sock`（權限 600），指令 `status`、`commit`。
- **等輸入框**：輸入法每次 `activateServer` 把序號加一，主 App 等序號變大、而且回報的程式跟切換前的前景程式相同，才送字（最多 0.45 秒）。
- **切換生效**：`TISSelectInputSource` 之後先走零奪焦快速路徑（實測 5–15 毫秒內即觸發 `activateServer`，前景視窗與對話框不會因失焦而閃動）；若超過 55 毫秒仍未生效，才退回讓隱藏視窗短暫交握以強制套用新輸入法。
- **卡在我們的輸入法上**：App 啟動與結束時都會檢查，是的話切回上次的真實輸入法（沒有就切注音，再沒有就 ABC）。
- **實測**：VS Code（含 Antigravity 面板）、antigravity-ide、Safari、終端機、備忘錄都由輸入法送字，沒有一次退回貼上；送字本身 0.2–21 毫秒。Chrome、Brave 與 antigravity-ide 同為 Chromium 架構；密碼欄安全輸入阻擋由單元測試覆蓋。
- 設定 `delivery=paste`（`~/.config/whispertyper/config`）可整個關掉輸入法送字。

### 對應關係

| Linux（IBus） | Mac 對應（待驗證） |
|---|---|
| 服務向 IBus 註冊引擎 | 另做一個 **Input Method Kit 輸入法 bundle**（放 `~/Library/Input Methods/`），使用者要在「系統設定 → 鍵盤 → 輸入方式」加入一次 |
| 切換全域引擎 `set_global_engine` | Text Input Sources API：`TISSelectInputSource` 切到我們的輸入法，送完再切回原本的注音 |
| 等 `focus_in` | 等 IMK 的 `activateServer:`（輸入法被叫起來、拿到目前的輸入框） |
| `commit_text` | `IMKInputController` 的 client `insertText(_:replacementRange:)` |
| 密碼欄的用途宣告 | macOS 在密碼欄啟用「安全輸入」時，通常不會啟用第三方輸入法（要實測確認：切過去會不會根本拿不到焦點、該怎麼判斷成密碼欄） |
| 服務內的 GLib 執行緒 | 主 App（WhisperTyper.app，負責熱鍵、錄音、後端）和輸入法 bundle 是**兩個程序**，要選一種行程間通訊（例如 XPC、Distributed Notification、本機 socket）把文字交過去 |
| systemd `ExecStopPost` 補回引擎 | 主 App 結束、或輸入法程序當掉時，要把輸入法切回注音（機制待設計） |

### 動工前先驗證（建議當成 Mac 的第一個切片）

1. 用 `TISSelectInputSource` 切到自己的輸入法、再切回注音，**要花多久、可不可靠**。社群常提到切換中日韓輸入法時偶爾不生效、要等焦點變化才會切過去，這點要先實測。
2. 切過去之後，IMK 會不會馬上拿到目前輸入框的 client（對應 Linux 等 `focus_in`）。
3. 在 **Brave、Chrome、VS Code、antigravity-ide**、終端機、原生 App（備忘錄）各送一次字，確認都收到。
4. 密碼欄的行為。
5. 簽章與公證：IMK 輸入法 bundle 本機自用時要怎麼簽，macOS 才肯載入。

驗證都過了，再照 Linux 的分層做正式版：**送字的判斷邏輯寫成可以用假物件測試的純 Swift 型別**（對應 `ibus_commit.py`），先寫失敗的測試、再實作（TDD 軌）；IMK 和 TIS 的實際呼叫放在另一層（對應 `ibus_backend.py`）。舊的 AX＋Cmd+V 留著當退路，不要刪。

### Mac 其他順手要對齊的（跟送字無關，可分開做）

- 簡繁轉換 `s2twp` → `s2tw`（Linux 2026-11-14 改的，理由見 PLAN〈目前進度〉）。改共用的 `text_processing.py` 也會影響 Windows。
- 確認後端已經用 Groq **large-v3**（`git pull` 後重啟後端）。

## Windows：TSF 輸入法（2026-12-08 驗證、2026-12-10 接進主程式）

> **2026-12-10 已接上**（PLAN 切片 S10）：正式版在 [windows/tsf/](../windows/tsf/)（協定、建置、註冊與雷區見該目錄 README），主程式由 `windows/whispertyper_win/tsf_client.py` 送字，UIA＋Ctrl+V 已拿掉，走不通直接複製＋結果視窗。安裝檔打包時編譯、安裝時一次 UAC 註冊。下面保留 2026-12-08 的驗證紀錄。

驗證程式在 [windows/tsf_spike/](../windows/tsf_spike/)（C++，只供驗證）。做了兩種 TSF 文字服務，用本機通道（named pipe `\\.\pipe\WhisperTyperTip-<pid>-<tid>`）把文字交給前景程式裡的那一份，再由它用 edit session（`ITfInsertAtSelection`）插在游標處。

| 項目 | 鍵盤類（像 Mac：臨時切過去再切回） | **語音類（`GUID_TFCAT_TIP_SPEECH`，不切換）** |
|---|---|---|
| 記事本 | 可以 | 可以 |
| VS Code（Electron） | 可以，連送 10 次全對 | 可以 |
| Chrome（Chromium） | 可以 | 可以 |
| 微軟注音組字中送字 | 沒測 | 不吃字，送的字接在組字後面 |
| 每次花多久 | 約 100 毫秒（切換 `tipctl.exe` ×2＋插入 4–21 毫秒） | **2–9 毫秒** |
| 使用者的輸入法 | 臨時切走（`ActivateProfile` 加 `TF_IPPMF_FORSESSION`），送完切回 | **完全不動** |

**結論：採用語音類。** 註冊之後它會自動跟微軟注音一起載入每個有 TSF 的執行緒（註冊後立刻在 14 個程式、21 個執行緒出現，包括 Chrome、VS Code、記事本、Office、檔案總管），送字不用切換輸入法。這比 Linux（IBus）和 Mac（IMK）都簡單，那兩邊都還要臨時切換。

驗證時發現的事：

- **TSF 不擋密碼框**：Chrome 的 `<input type=password>` 也照樣插進去。正式版（2026-12-10）讀欄位的 input scope 擋下：Chrome 對密碼框只回報 `IS_PRIVATE`（61），無痕視窗的每個欄位也一樣，所以 61 一律拒收。
- **處理 TSF 的執行緒不一定是視窗的執行緒**：新版記事本的前景視窗執行緒是 35652，TSF 卻在 20092。所以通道名稱要帶 pid，用「前景程式的 pid」找，不能只靠視窗的執行緒 id。
- 註冊要系統管理員權限（`regsvr32`，寫 HKLM）；DLL 會被載入到每個打字的程式裡，**已載入時檔案被鎖住**，更新要換檔名重新註冊，或請使用者重開那些程式。
- 只做了 64 位元；32 位元的程式要另外編一份 32 位元 DLL。以系統管理員身分執行的程式、Store（AppContainer）程式還沒測。

正式版切片 S10（2026-12-10）：主程式改由這條通道送字、取代 UIA＋Ctrl+V，通道找不到或送失敗就複製＋結果視窗；安裝程式負責註冊與移除。

## 自動啟動與自動恢復（三平台共用規則，2026-12-05）

規則在 [shared/RULES.md](../shared/RULES.md)〈自動啟動與自動恢復〉：開機登入、登出再登入（包括桌面當掉後重新登入）、服務自己當掉，三種情況語音輸入都要自己回來，而且狀態列圖示和背景服務要一起起落。

| 平台 | 怎麼啟動 | 狀態 |
|---|---|---|
| **Linux** | systemd 使用者服務。`voicetyper.service` 與 `voicetyper-tray.service` 都掛在 `graphical-session.target`（每次登入桌面都會觸發），`PartOf=` 讓它們跟著登出一起停；`Restart=on-failure` 處理服務自己當掉 | **已修正**（2026-12-05）。原本主服務掛 `default.target`：systemd 使用者管理程式在桌面當掉時沒有結束，`default.target` 一直是「已啟動」，重新登入時就沒有東西把服務叫回來；圖示因為本來就掛 `graphical-session.target` 才會回來。修法：drop-in [linux/70-graphical-session.conf](../linux/70-graphical-session.conf)＋`install-ui.sh` 改用 `add-wants graphical-session.target`。**待驗證**：下次真的登出再登入時確認服務自己回來 |
| **Mac** | LaunchAgent 直接執行 `build/WhisperTyper.app/Contents/MacOS/WhisperTyper`（[mac/com.local.whispertyper.plist](../mac/com.local.whispertyper.plist)，`build.sh` 自動更新到 `~/Library/LaunchAgents/`）；App 再開 Python 後端 `whisper_server.py` | **已修正**（2026-12-06）。① `KeepAlive` 設 `SuccessfulExit=false`（異常當掉會被 `launchd` 重開，從選單「結束」正常退出則不重開）；② plist 已收進 repo 並由 `build.sh` 同步；③ 修正原本 `backendReady` 為 true 後健康檢查不再輪詢的漏洞，並加上子程序 `terminationHandler` 立即重開後端（有單元測試） |
| **Windows** | 系統匣 App 寫入登錄檔 `HKCU\…\Run`（選單「開機自動啟動」），每次登入啟動一次 | **待修**：登入啟動沒問題（Windows 登出會結束所有程式，重新登入會再跑 `Run`）；但 App **執行中當掉不會被叫回來**。方向：改用「工作排程器」登入觸發＋失敗時重新啟動，或加一個小的看門狗；同樣要區分使用者主動結束 |

## 參考做法（只參考，程式自己寫，因為授權）

| 專案 | 平台與做法 | 授權 |
|---|---|---|
| OpenLess | Linux：fcitx5 外掛 commit；Windows：自製 TSF 輸入法 | AGPL |
| wenck/voice-input | Linux：IBus 臨時切換引擎 | 無授權檔 |
| openVoiceInput_linux | Linux：IBus 臨時切換引擎；觀察使用者修正並建議加詞 | GPL-3 |
