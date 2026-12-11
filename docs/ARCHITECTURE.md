# 架構總覽

> 建立：2026-12-05。回答「程式在哪、怎麼分工、各平台的檔案放哪、測試怎麼跑」。
> 為什麼這樣設計、做到哪裡，看 v2/PLAN.md；三平台差異與移植方向，看 [PLATFORMS.md](PLATFORMS.md)。
> 程式搬動或新增檔案時，同步更新本檔。

## 一、流程

```
按熱鍵開始 → 錄音 → 再按一次停止
   ↓
辨識：Groq Whisper large-v3（附詞彙提示）──失敗／逾時／429──▶ 本機模型
   ↓
固定改正（詞彙檔的「錯 => 對」）→ 簡轉繁、標點
   ↓
潤飾（ai 模式）：Groq Qwen 3.8-27B ──失敗──▶ 規則整理（去贅詞）
   ↓
送字：
  Linux       → 系統輸入法（IBus 臨時切換引擎 commit）──走不通──▶ 舊的貼上路線
  Mac → 臨時切到自製輸入法 WhisperTyperIM，交給它 insertText → 切回原輸入法（失敗才退回查焦點＋Cmd+V）
  Windows → 交給自製 TSF 輸入法（語音類，跟使用者的輸入法並存、不切換）插在游標處（失敗直接退回下一行）
  全部平台的最後退路 → 文字放剪貼簿＋顯示全文的提示視窗，由使用者自己貼
```

三種模式：`raw`（辨識原文）、`clean`（去贅字，本機規則）、`ai`（雲端潤飾，預設）。

## 二、目錄與根目錄檔案

| 位置 | 屬於 | 用途 |
|---|---|---|
| `README.md` | 全部 | 專案首頁 |
| `.claude/CLAUDE.md` | 全部 | 給 Claude Code 的專案脈絡：總綱、慣例 |
| `docs/` | 全部 | 文件，地圖見 [docs/README.md](README.md)；給使用者的說明書在 `docs/manual/` |
| `shared/` | 全部 | 三平台共用規則（[RULES.md](../shared/RULES.md)）與送出行為驗收案例（`DELIVERY_CASES.json`，測試會讀） |
| `linux/` | Linux | Linux 版全部程式、systemd 服務、GNOME 擴充功能、安裝與檢查腳本、測試 |
| `mac/` | Mac | Swift 選單列 App 原始碼與 `Info.plist`；`mac/imk/` 是輸入法本體 WhisperTyperIM |
| `windows/` | Windows | Windows 版程式（`whispertyper_win/` 套件）、安裝與啟動 `.bat`、測試、Windows 自己的切片計畫 |
| `tests/` | 共用＋Mac | 共用模組的測試、Mac 介面在地化檢查（`test_mac_localization.py`、讀 Swift 原始碼的 `swift_l10n.py`）、Mac 後端測試（`test_server.py`，需 scipy）、Mac 的 Swift 測試、Mac 總測試腳本 `run_all.sh` |
| `tools/` | 開發用 | `compare_asr_models.py`：辨識模型對照研究工具（S1），不進正式流程 |
| `cloud_asr.py` | 共用（三平台） | Groq 語音辨識：讀金鑰、組詞彙提示、送出、丟掉「把提示念出來」的結果 |
| `cloud_polish.py` | 共用（三平台） | Groq Qwen 潤飾，含不回答問題的安全檢查；`translate=` 時改用翻譯提示詞與翻譯檢查 |
| `languages.py` | 共用（Linux 安裝腳本、Windows 安裝檔要複製它；Mac 從 repo 根目錄直接跑，不用複製） | 口說語言表（S11）：`SPOKEN`（zh-TW「繁體中文」→ Whisper `zh`；en「English」→ `en`，三平台都已接通，選單「說話語言」切換、寫 `speak=`）、`Spoken` 欄位（第 4 欄起預設值就是 zh-TW 的行為）：`asr_prefix`／`asr_sep`／`asr_suffix`（辨識提示「常用詞：A、B。」／"Vocabulary: A, B."）、`builtin_ascii_only`（沒詞彙檔時內建詞只留 ASCII 的）、`local_prompt`／`local_vocab_prefix`（Mac 本機辨識的 initial prompt）、`traditional`（是否 OpenCC 繁體轉換＋全形標點；False 只去頭尾空白）、`fillers`（規則式刪贅詞清單，空＝走中文規則）、`polish_prompt`／`polish_words_head`／`polish_groups_head`／`polish_note`（AI 潤飾指令與詞彙段落）、`cjk_output`（False＝輸入沒中日韓字但潤飾結果有，判定被翻譯而退回規則整理）、`DEFAULT`、`parse`（`speak=` 設定值；沒寫、空白、不認得都回預設，不會是 None）。讀設定：`text_processing.speak_setting`（Mac 後端）、Linux `voicetyper.get_speak`、Windows `config.get_speak`。語言碼的用處：Mac `whisper_server` 的 `/transcribe`（沒帶 `language` 欄位時用設定，帶了照用）、Linux／Windows 的 Groq 與本機辨識。其他欄位目前只有 Mac 後端用（每句讀一次 `speak=`）：`cloud_asr.build_prompt`、`pipeline.vocab_or_builtin`／`process`／`build_polishers`（`spoken=`，非 zh-TW 時 deepseek 改走表內 OpenAIChatPolisher）、`text_processing.normalize_text`／`clean_fillers`／`deepseek_problem`、`cloud_polish.build_system_prompt`／`chat_polish`；說非中文時 `translate=` 設定略過並寫進紀錄。Linux 接線在 `linux/voicetyper.py`（`process_text`、`work`、socket 指令 `speak <id>`）與 `linux/voicetyper-tray.py`；Windows 在 `windows/whispertyper_win/`（`config.set_speak`、`pipeline.transcribe/process(spoken=)`、`app._work`、系統匣選單）。測試 `tests/test_languages.py`、`tests/test_server_speak.py`、`tests/test_spoken_pipeline.py`、`tests/test_server_translate.py`、`linux/tests/test_speak.py`、`windows/tests/test_speak_config.py` |
| `ui_text.py` | 共用（Linux 安裝腳本、Windows 安裝檔要複製它；Mac 從 repo 根目錄直接跑，不用複製；`tests/test_packaging_lists.py` 檢查三處清單有它） | 後端給介面看的字的中英兩份（S12 U2）。**中文原文當 key**（與 Mac 的 `Localizable.strings` 同做法）：`tr("尚未輸入", lang)`，`lang` 是語言標籤（`"en"`、`"zh-Hant"`…）或 `None`；`ui_lang`：沒標籤或任何 `zh*`→中文，其他→英文；英文表 `EN`。`lang=None` 回原中文逐字不變（Linux／Windows 在 U3／U4 才傳自己的語言）。`tr` 也認得**已經填好的訊息**（「已輸入 12 字元 ✓」會對回 `%d` 範本、`%s` 的內容再各自翻譯，數字照搬；「groq 或 local」這種用「 或 」串的清單英文變 "or"），所以深層函式照舊 `tr("…") % 值` 回中文，由最外層（介面邊界）再 `tr(訊息, lang)` 一次。**新增一句後端字**：①原始碼寫成 `tr("中文")`（常數、字典值、`raise ValueError(tr("…"))` 都一樣；帶變數用 `%s`／`%d` 範本，不要用 f-string 或字串相加）②在 `ui_text.EN` 加同一個 key 的英文（`%s`／`%d` 個數與順序要相同、英文不可含中日韓字）③Mac 也有的句子，英文要與 `mac/Resources/en.lproj/Localizable.strings` 逐字相同（`%@` 即 `%s`）。`tests/test_ui_text.py` 會擋：`tr("…")` 沒有英文、英文表有沒人用的 key、英文含中文、佔位符對不上、與 Mac 英文不一致。**Mac 後端**：App 每個請求都帶標頭 `X-UI-Language`（`Bundle.main.preferredLocalizations.first`，經 `main.swift` 的 `backendRequest(_:)`，其他地方不可自己 `URLRequest(url:)`），`whisper_server.RequestHandler.lang` 讀它；`_send_json` 把回覆裡 `error`／`message`／`refinement_warning`（`UI_TEXT_FIELDS`）過一次 `tr`，`/health` 的標籤（`providers.polish_options／key_options／key_details(lang)`、翻譯語言、說話語言）直接依語言產生；沒標頭＝中文。不翻譯：紀錄（logger）、辨識／潤飾出來的文字、使用者自己的模型名與網址、給模型的提示詞。測試 `tests/test_ui_text.py`、`tests/test_server_ui_language.py`、`tests/test_local_page_swift_parity.py`（Swift 抄本與後端表英文一致）、`tests/test_mac_localization.py`（標頭） |
| `translation.py` | 共用（Linux 安裝腳本、Windows 安裝檔要複製它） | 翻譯輸出：語言清單 `LANGUAGES`、`parse`（`translate=` 設定值）、`build_prompt`、`problem`（譯文檢查）、`FAILED_WARNING`、選單文字 `menu_label`／`badge`。Linux 後端：`voicetyper.py` 的 `get_translate`、socket 指令 `translate <off|en|ja|ko>`、`status-json` 的 `translate`／`translate_languages`、`process_text(translate=)`（測試 `linux/tests/test_translate.py`）；Windows 後端：`config.get_translate`／`set_translate`、`pipeline.process(translate=)`、`app._work`（測試 `windows/tests/test_translate_*.py`）。`pipeline.process(..., translate=)` 與 `build_polishers(..., translate=)` 使用。測試 `tests/test_translation.py`、`tests/test_translation_pipeline.py`。計畫 v2/TRANSLATE-PLAN.md |
| `pipeline.py` | 共用（三平台都已接；Windows 以 `importlib` 依路徑載入，避開同名模組） | 辨識與文字主流程：`transcribe`（依序試辨識服務、低信心過濾、簡轉繁、回音檢查、固定改正）與 `process`（raw／clean／ai 三種模式、`GroqPolisher`／`DeepSeekPolisher`、安全檢查、全失敗退規則整理）。測試 `tests/test_pipeline.py` |
| `vocabulary.py` | 共用（三平台） | 詞彙檔解析：常用詞、易混淆詞組、固定改正、保持原樣（簡轉繁保護詞）；算辨識提示 |
| `text_processing.py` | 共用（三平台） | 去贅詞、簡轉繁（OpenCC `s2twp`＋轉換前內建 `KEEP_WORDS` 與詞彙檔 `extra_keep` 繁體保護表＋轉後 `S2TWP_FIXES` 例外表）、標點、DeepSeek 潤飾、Mac 的設定與金鑰讀取 |
| `delivery_policy.py` | Linux（Windows 2026-12-10 改走 TSF 後不再使用） | 「只有確認可編輯才自動貼上」的判斷（舊送字路線） |
| `recording_archive.py` | Linux | 錄音存檔，保留最近 N 筆（Mac 的錄音是永久聲音樣本，不用這個） |
| `voice_activity.py` | Mac | Silero VAD，切掉頭尾靜音 |
| `speech_gate.py` | Linux、Windows | 送辨識前的靜音擋門：`check_speech`（RMS < 門檻 → quiet，門檻預設 0.005，可用選填 `rms_threshold` 覆寫，Windows 傳 0.0005 因筆電麥克風陣列收音偏小；VAD 沒有人聲 → no_speech；偵測器出錯 → 放行 detector_error）與 `faster_whisper_detector`（faster-whisper 內建 onnx Silero VAD，延遲匯入）。Linux 在 `Daemon.transcribe`、Windows 在 `pipeline.transcribe(speech_detector=)` 接上。測試 `tests/test_speech_gate.py` |
| `key_rejection.py` | 共用（Linux 安裝腳本要複製它） | 金鑰被拒絕（HTTP 401／403）的共用零件：`note`／`take`（雲端呼叫端記下、`pipeline` 取走，與連不上區分，`pipeline.transcribe`／`process` 結果的 `key_rejected` 為廠商 id）、`KeyRejectionNotices`（每家每次開程式只提醒一次，換金鑰 `reset`）、`message`／`log_line`。Mac 後端在 `/transcribe` 回應多 `key_rejected`；Linux 用 `notify-send -u critical`、換金鑰以金鑰檔 mtime 判斷；Windows 用系統匣通知。測試 `tests/test_key_rejection.py` |
| `providers.py` | 共用（Linux 安裝腳本要複製它） | 廠商清單 `PROVIDERS`（groq／deepseek／local：能力、金鑰檔名、環境變數、鑰匙圈名稱、`validate`／`check` 函式），新增一家只要加一筆；`validate_key`／`check_key` 依清單分派；DeepSeek 金鑰格式檢查（只擋空白、貼兩次）與 `GET /models` 驗證。規格 PROVIDERS-SPEC.md。另放「自訂（OpenAI 相容）…」頁三平台共用的判斷與用字（`custom_side_text`、`custom_choice_action`、`custom_key_action`、`custom_test_key`、`custom_result_text` 等；Mac 在 `CustomPolish.swift` 有同規則版本）與「選模型」頁的判斷與用字（`local_side_text`、`local_choice_action`、`local_status_text`、`local_model_items`、`local_can_submit`、`local_page_title`；Mac 在 `LocalPolish.swift`，用字由 `tests/test_local_page_swift_parity.py` 對照）。另有本機潤飾（Ollama、LM Studio，表內 `local_detect`／`model_key`／`polish_timeout`）：`detect_local_models`（偵測是否在跑、列出可潤飾的模型，只連表內的 localhost、不跟轉址、不帶金鑰）、`saved_local_model`、`local_vendors`；測試動作 `cloud_polish.test_local`。測試 `tests/test_providers.py`、`tests/test_custom_page_logic.py`、`tests/test_local_page_logic.py`、`tests/test_local_vendors.py`（Mac 端點 `tests/test_server_local.py`、Windows `windows/tests/test_local_models.py`、Linux `linux/tests/test_local_commands.py`）；Windows 頁面流程 `ProvidersAdapter.save_custom_page`（`windows/tests/test_custom_page_adapter.py`）；Windows 選模型頁流程 `ProvidersAdapter.save_local_page`（`windows/tests/test_local_page_adapter.py`，畫面在 `ui.py` 的 `_open_local_page`）；截圖工具 `tools/show_local_page_win.py`、`tools/show_local_page_linux.py`（假服務，五種狀態） |
| `whisper_server.py` | Mac | Mac 的 Python 辨識後端（本機 HTTP `127.0.0.1:50123`），由 Swift App 啟動；說話語言：`POST /speak`（語言表 `languages.SPOKEN` 的 id，寫入設定檔 `speak=`，不在表內回 400）、`GET /health` 的 `speak`／`speak_languages`，Mac 功能表「說話語言」子選單（`mac/main.swift` 的 `refreshSpeakUI`／`selectSpeak`，說非繁中時「翻譯輸出」變灰、選單列圖示旁顯示語言碼）；翻譯輸出：`POST /translate`（`off`／`en`／`ja`／`ko`，寫入設定檔 `translate=`，帶 Origin 回 403）、`GET /health` 的 `translate`／`translate_languages`、聽寫結果與存檔旁 `.json` 的 `translate`／`translated`；測試 `tests/test_server_translate.py` |
| `build.sh`、`start.sh`、`stop.sh`、`reload.sh`、`start.command`、`WhisperTyper` | Mac | 編譯 App、啟動、停止、重啟並載入程式（選單呼叫）、可雙擊的啟動檔 |

**為什麼共用模組和 Mac 後端都在根目錄：** Mac App 以「找得到 `whisper_server.py` 的目錄」當專案根目錄，Windows 套件把根目錄加進 `sys.path`，Linux 安裝腳本從根目錄複製共用模組。要搬家必須三個平台一起改、各自測過，所以目前維持在根目錄。

本機產物（不進 git）：`build/`（Mac App）、`venv/`（Mac 的 Python 環境）、`__pycache__/`。

## 三、各平台

### Linux（GNOME／Wayland，主力開發機）

| 項目 | 位置 |
|---|---|
| 主程式 | [linux/voicetyper.py](../linux/voicetyper.py)：常駐服務，錄音、辨識、潤飾、送字；監聽 `$XDG_RUNTIME_DIR/voicetyper.sock` |
| IBus 送字 | [linux/ibus_commit.py](../linux/ibus_commit.py)（判斷邏輯）、[linux/ibus_backend.py](../linux/ibus_backend.py)（IBus 接線） |
| 狀態列圖示 | [linux/voicetyper-tray.py](../linux/voicetyper-tray.py)、`linux/icons/` |
| 介面語言（S12 U3） | [linux/linux_text.py](../linux/linux_text.py)：Linux 介面跟系統語言，與 `ui_text.py` 同規則（`zh*`→原本的繁體中文，逐字不變；其他一律英文）。語言像 gettext 從環境變數讀：`LC_ALL`→`LC_MESSAGES`→`LANG`（`LANGUAGE` 第一項優先；`C`／`POSIX`／什麼都沒有＝英文）；systemd 服務若沒繼承到，再依序讀 `~/.config/locale.conf`、`/etc/locale.conf`、`/etc/default/locale`；程式啟動時讀一次（桌面登入會重啟服務）。**中文原文當 key**：`linux_text.EN` 放只有 Linux 看得到的句子，`tr(zh, lang)` 先查它、再查共用 `ui_text.EN`（後端、`providers.py`、金鑰檢查訊息）；`STATE` 是「關閉」當設定值＝Off（按鈕＝Close 在 `EN`，與 Mac 的 `State.strings` 同做法）。程式裡 `t("…")`（目前語言）、`N_("…")`（只標記，表值、警告常數用）；`voicetyper.py` 因為方法裡有區域變數 `t`，改用別名 `_t`。**新增一句介面字**：用 `t()`／`_t()`／`N_()` 包起來，英文加到 `linux_text.EN`（共用表已有的不要重複；Mac 也有的句子英文要逐字相同，Linux 專屬字眼寫進 `test_linux_text_tables.PLATFORM_WORDING`）。後端／共用模組產生的中文訊息在顯示的邊界再 `t()` 一次（守護程序回給系統匣的 `message`、通知；系統匣頁面用 `providers.*(lang=linux_text.lang())`）；測試 `linux/tests/test_linux_text.py`、`test_tray_language.py`、`test_daemon_language.py`、`test_linux_text_tables.py`（擋裸中文、缺英文、沒用到的英文、含中文的英文、佔位符、與 Mac 英文不同）、`test_linux_packaging.py`。釘住中文字樣的測試檔要 `import zh_ui`（把語言固定成中文），測英文用 `linux_text.forced("en")`。不翻譯：紀錄、提示詞與資料、詞彙檔範本（段落名是解析器讀的）。 |
| 熱鍵觸發 | `linux/voicetyper-toggle`（裝到 `~/.local/bin/`），GNOME 自訂快捷鍵呼叫它 |
| 焦點查詢 | `linux/gnome-extension/`：GNOME Shell 擴充功能，回報前景視窗（舊送字路線用） |
| systemd | `voicetyper.service`、`voicetyper-tray.service`；drop-in `60-ibus-restore.conf`（停止後補回輸入法）、`70-graphical-session.conf`（跟著登入啟動） |
| 閃退紀錄 | `linux/crash-watch.sh` + `voicetyper-crashwatch.service`：gnome-shell segfault 時存紀錄到 `~/.local/state/voicetyper/crashes/`（排查用，見 PLAN 雷區） |
| 安裝／更新 | `bash linux/install-ui.sh`（會把 repo 路徑記到 `~/.local/share/voicetyper/source_dir` 並部署 `linux/reload.sh`）；檢查：`bash linux/doctor.sh`。改完程式後可直接點狀態列選單「重啟並載入程式」（以 `systemd-run --user --collect` 在托盤服務 cgroup 外執行 `reload.sh`：先檢查 Python 語法，再跑 `install-ui.sh` 重啟 `voicetyper` 與 `voicetyper-tray` 雙服務，失敗則跳通知並維持舊版；紀錄在 `~/.local/share/voicetyper/reload.log`） |
| 安裝位置 | `~/.local/share/voicetyper/`（程式與 venv） |
| 設定檔 | `~/.config/voicetyper/config`（`key=value`，項目見 [linux/README.md](../linux/README.md)） |
| 金鑰 | `~/.config/voicetyper/groq.key`、`deepseek.key`（權限 600） |
| 詞彙檔 | `~/.config/voicetyper/vocabulary.txt`（格式見 PLAN 附錄 B） |
| 錄音存檔 | `~/.local/share/voicetyper/recordings/`（最近 200 筆） |
| 紀錄 | `journalctl --user -u voicetyper`（一定要加 `-u`） |

### Mac mini

| 項目 | 位置 |
|---|---|
| 選單列 App | `mac/main.swift`（熱鍵、錄音、送字、選單）、`SessionPolicy.swift`（貼上判斷、路徑）、`HotkeyPolicy.swift`、`HotkeySettingsWindow.swift`、`ProvidersWindow.swift`（「服務與金鑰…」視窗）、`ProviderOptions.swift`（視窗的潤飾與金鑰選項，從 `/health` 的 `polish_vendors`／`key_vendors` 解析，沒有就退回 Groq／DeepSeek）、`CustomPolish.swift`（「自訂（OpenAI 相容）…」頁的判斷：旁註文字、選了要不要先開頁、金鑰保留／設定／清除、測試結果文字、伺服器回應解析；測試 `tests/CustomPolishTests.swift`）、`CustomPolishWindow.swift`（該頁視窗，只排版與顯示）、`LocalPolish.swift`（Ollama／LM Studio「選模型」頁的判斷：旁註、選了要不要先開頁、偵測狀態文字、下拉清單；測試 `tests/LocalPolishTests.swift`）、`LocalPolishWindow.swift`（該頁視窗）、`MenuModel.swift`（選單列選單的純邏輯：選單項目順序 `MenuLayout`、狀態列組字 `MenuStatusLine`（「● 待命 · Groq（雲端）」，圓點顏色 `StatusDot`）、「上一句」可點與複製 `LastSentenceRow`、取消列顯示條件 `CancelRow`、錄音列標題 `ToggleRow`；`main.swift` 照它組 NSMenu；測試 `tests/MenuModelTests.swift`）、`ResultWindow.swift`、`IMKCommit.swift`（輸入法送字判斷）、`IMKBackend.swift`（切換輸入法、socket） |
| 系統輸入法 | `mac/imk/`（`WhisperTyperIMMain.swift`、`Info.plist`），`build.sh` 裝到 `~/Library/Input Methods/WhisperTyperIM.app` |
| 介面文字（S12 U1） | App 自己的字（選單、視窗、提示、警示）跟系統語言：系統語言是中文（任何 `zh-*`）→ 繁體中文（與原本逐字相同），其他一律英文。**中文原文當 key**：Swift 寫 `NSLocalizedString("說話語言", comment: "")`，帶變數的用格式字串 `String(format: NSLocalizedString("說話語言：%@", comment: ""), x)`（不可在 key 裡寫 `\(x)`）。英文在 `mac/Resources/en.lproj/Localizable.strings`，`zh-Hant.lproj`、`zh-Hans.lproj` 是 key→key；同一句中文有兩種英文意思時（例如「關閉」= Close／Off）另開表，呼叫加 `tableName: "State"`，檔案 `State.strings`。`Info.plist` 的 `CFBundleDevelopmentRegion=en`、`CFBundleLocalizations=[en, zh-Hant, zh-Hans]`，麥克風授權說明在各 `InfoPlist.strings`；`build.sh` 把 `mac/Resources/*.lproj` 整個複製進 App 的 `Contents/Resources`。**新增一句字**：Swift 用 `NSLocalizedString` 包起來，再在三個 `Localizable.strings` 各加一行（英文要寫、中文兩份同 key），否則 `tests/test_mac_localization.py` 擋下（裸中文字串、缺英文、英文含中文、`%@`／`%d` 對不上、英文表有沒用到的 key）。不翻譯：`appLog`／`NSLog`／`print` 的紀錄、設定 key、送給後端的字串、`mac/imk/`（有自己的 `InfoPlist.strings`）。後端回給介面的字（警告、金鑰檢查訊息、`providers.py` 的用字、`/health` 的語言名稱與廠商標籤）由 App 帶 `X-UI-Language`，後端依它回中文或英文（S12 U2，見 `ui_text.py` 一列）。本機測試時中文 key 直接顯示（沒有 bundle），所以 Swift 測試與 `test_local_page_swift_parity.py` 仍比對中文 |
| 辨識後端 | 根目錄 `whisper_server.py`，App 啟動時自動開，每 5 秒健康檢查（異常結束或無回應時自動重啟） |
| 編譯／啟動 | 在專案根目錄 `./build.sh`、`./start.sh`；停止 `./stop.sh`。改完程式後最快的做法：選單「重啟並載入程式」（`reload.sh`：關掉 App 與辨識服務，`mac/` 有改才重新編譯，再打開；紀錄在 `~/Library/Logs/WhisperTyper/reload.log`）。只重開 App 不會換掉還在跑的辨識服務 |
| 登入自動啟動 | `mac/com.local.whispertyper.plist`（`build.sh` 同步到 `~/Library/LaunchAgents/`），設 `KeepAlive: SuccessfulExit=false` |
| 設定檔 | `~/.config/whispertyper/config` |
| 金鑰 | 環境變數 → `~/.config/whispertyper/groq.key`、`deepseek.key` → 鑰匙圈 |
| 詞彙檔 | `~/.config/whispertyper/vocabulary.txt`＋App 選單的「自訂詞彙」 |
| 錄音 | 預設存到 `~/Library/Application Support/WhisperTyper/Recordings`（可在 `~/.config/whispertyper/config` 以 `recordings_dir=` 或環境變數 `WHISPERTYPER_RECORDINGS_DIR` 指定永久保存目錄） |
| 紀錄 | `~/Library/Logs/WhisperTyper/`（`app.log`、`server.log`、`imk.log`，超過 5 MB 自動輪替，重開機保留；`/tmp/whisper_*.log` 指向同檔以維持相容） |

### Windows（預設 Groq 辨識＋Groq Qwen 潤飾；本機 faster-whisper 與 DeepSeek 保留為退路／選項）

| 項目 | 位置 |
|---|---|
| 程式 | `windows/whispertyper_win/`：`app.py`（主流程、系統匣選單，版面測試 `windows/tests/test_tray_slim.py`、`test_ui_english_tray.py`；`ProvidersAdapter` 接「服務與金鑰…」視窗，視窗本體在 `ui.py`）、`winio.py`（熱鍵 hook、剪貼簿、SendInput、紀錄用的前景程式描述）、`tsf_client.py`（找前景程式的 TSF 通道、送字、解讀回覆）、`pipeline.py`（轉接共用 `pipeline.transcribe` 與 `pipeline.process`：記憶體 WAV 送 Groq Whisper、失敗退本機 faster-whisper，潤飾支援 Groq／DeepSeek 並記下各階段片段與服務診斷紀錄）、`config.py`（`asr=groq\|local`、`polish=groq\|deepseek`、Groq／DeepSeek 金鑰查詢）、`ui.py`（狀態膠囊、結果視窗、Groq／DeepSeek 金鑰對話框）、各 `*_policy.py`（可測試的判斷） |
| 安裝／啟動 | 一般使用者：`windows/installer/`（Inno Setup 腳本 `WhisperTyper.iss`＋`build.bat`，裝到 `%LOCALAPPDATA%\Programs\WhisperTyper`，附帶 uv 與原始碼，`build/`、`dist/` 不進 git）；開發：`windows/setup.bat`、`windows/start.bat`（細節見 [windows/README.md](../windows/README.md)）。改完程式後可點系統匣選單「重啟並載入程式」（以 `DETACHED_PROCESS \| CREATE_NEW_PROCESS_GROUP` 啟動 `pythonw.exe WhisperTyper.pyw --wait-pid <舊PID>`，新程序先以 `WaitForSingleObject` 等舊程序結束釋放 `Local\WhisperTyper.SingleInstance` mutex 後接手；紀錄同樣寫入 `%APPDATA%\WhisperTyper\whispertyper.log`） |
| 系統輸入法（TSF） | `windows/tsf/`：`whispertyper_tip.cpp`（語音類 TSF 文字服務 DLL，開頭註解有通道協定）、`build.bat <版本>`（VS 2022 Build Tools 編譯，產出 `build\WhisperTyperTip-<版本>.dll`）、`register.ps1`（開發機註冊／移除，一次 UAC）、`try_send.py`（手動實測）、[README](../windows/tsf/README.md)（協定與雷區）。安裝檔打包時編譯、安裝時註冊、解除安裝時移除；驗證程式留在 `windows/tsf_spike/` |
| 介面文字（S12 U4） | 跟 Windows 顯示語言：任何中文（主語言碼 `0x04`，`GetUserDefaultUILanguage`）→ 原本的繁體中文（逐字相同），其他一律英文；環境變數 `WHISPERTYPER_UI_LANG`（`en`／`zh-Hant`）可覆寫，非 Windows（跑測試）固定中文。程式在 `windows/whispertyper_win/text_en.py`：`ui_language()`、`tr(中文, lang=None)`（先查 Windows 自己的英文表 `EN`，再退到根目錄 `ui_text.tr`，所以後端警告、金鑰訊息、`providers.py` 用字不必重抄）、`tr_state`（「關閉」當開關狀態 = Off，當按鈕 = Close，同 Mac 的 `State.strings`）。**中文原文當 key**，每句使用者看得到的字寫成 `tr("…")`（帶變數用 `%s`／`%d`，不用 f-string），英文加在 `EN`；紀錄、提示詞、資料不翻。流程裡搬來搬去的警告（`pipeline.py`、`app.ONCE_PER_RUN` 要比對）保持中文、用 `ui_text.tr("…")` 標記，顯示時才由 `app.localize_warning` 轉語言。系統匣、通知、複製視窗、服務與金鑰／自訂／本機頁、金鑰對話框都已接。說話語言、翻譯輸出、潤飾模式的英文與 Mac `en.lproj` 逐字相同。測試：`windows/tests/test_ui_language.py`（語言判斷）、`test_ui_english_tray.py`、`test_ui_english_notices.py`、`test_ui_english_windows.py`（Tk 以記錄器取代，不開視窗）、`test_ui_text_guard.py`（AST 擋沒包 `tr` 的中文字串，白名單附理由；英文表要齊、沒人用的 key、英文含中文、佔位符對不上都擋）、`test_ui_mac_parity.py`。新增一句：包 `tr("…")`、在 `text_en.EN` 加英文，否則守門測試擋下。打包：`WhisperTyper.iss` 以 `whispertyper_win\*.py` 萬用字元複製，`text_en.py` 自動帶上 |
| 登入自動啟動 | 系統匣選單寫入 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` |
| 設定、金鑰、紀錄 | `%APPDATA%\WhisperTyper\`（`config`、`groq.key`、`deepseek.key`、`vocabulary.txt`、`whispertyper.log`）；詞彙檔由系統匣「自訂詞彙…」開啟（`config.ensure_vocabulary_file()` 沒有時先建範本）；金鑰讀取順序：環境變數（`GROQ_API_KEY`／`DEEPSEEK_API_KEY`）→ `.key` 檔 → Windows 認證管理員（`WhisperTyper`） |

## 四、測試

| 範圍 | 指令 | 在哪跑 |
|---|---|---|
| Linux | `~/.local/share/voicetyper/venv/bin/python -m unittest discover -s linux/tests` | Linux |
| 共用模組 | `~/.local/share/voicetyper/venv/bin/python -m unittest tests/test_*.py`（`test_server.py` 在 Linux 缺 scipy 會失敗，那是 Mac 後端，不算退步） | Linux 或 Mac |
| Windows 判斷邏輯 | `python -m unittest discover -s windows/tests -t windows` | 任何平台（不碰 Windows API）；`windows/run_tests.bat` |
| Mac 全部 | `zsh tests/run_all.sh`（Python 測試＋Swift 測試＋腳本語法檢查） | Mac |
| 實機桌面 | `linux/tests/focus_live.py`（會開測試視窗）、`tests/real_model_smoke.py`（真模型） | 手動 |

2026-12-05 基準：Linux 111、共用 142、Windows 97，全部通過（`test_server.py` 除外）。

## 五、要改某個行為，從哪裡下手

| 想改 | 檔案 |
|---|---|
| 辨識服務、提示詞長度 | `cloud_asr.py`、`vocabulary.py`（`asr_prompt_terms`） |
| 潤飾的退路順序、安全檢查、加新的潤飾服務 | `pipeline.py` |
| 潤飾的指示、模型 | `cloud_polish.py` |
| 詞彙檔格式 | `vocabulary.py`＋PLAN 附錄 B |
| 簡繁、標點、去贅詞 | `text_processing.py`（Linux 另有自己的 `s2tw` 轉換在 `voicetyper.py`） |
| Linux 送字 | `linux/ibus_commit.py`（規則）、`linux/ibus_backend.py`（接線）、`linux/voicetyper.py` 的 `perform_delivery()` |
| Mac 送字 | `mac/IMKCommit.swift`（輸入法送字判斷）、`mac/IMKBackend.swift`、`mac/imk/`；退路 `mac/SessionPolicy.swift`（判斷）、`mac/main.swift`（貼上） |
| Windows 送字 | `windows/whispertyper_win/tsf_client.py`（經 TSF 系統輸入法送字，失敗退剪貼簿＋視窗） |
| Windows 狀態列／重啟 | `windows/whispertyper_win/app.py`、`windows/whispertyper_win/session.py` |
| Linux 狀態列選單 | `linux/voicetyper-tray.py`（瘦身後的選單版面——狀態列、上一句、取消列、設定與疑難排解子選單——測試 `linux/tests/test_tray_menu.py`，中英文選單 `linux/tests/test_tray_language.py`；含「服務與金鑰…」視窗 `ProvidersWindow`，與「自訂（OpenAI 相容）…」頁 `open_custom_page`；頁面判斷在 `custom_page_state`／`custom_test`／`custom_save`，測試 `linux/tests/test_tray_custom_page.py`；Ollama／LM Studio「選模型」頁 `open_local_page`，函式 `local_page_detect`／`local_test`／`local_save`，測試 `linux/tests/test_tray_local_page.py`）、`linux/reload.sh` |
| 開始錄音提示音 | 規則在 `shared/RULES.md`；Linux `linux/voicetyper.py`（`ready_cue`、`wait_for_audio`）、Mac `mac/main.swift`（`startRecording`）、Windows `windows/whispertyper_win/recorder.py`（`on_first_audio`）＋`app.py`（`_play_ready_cue`） |
| 三平台都要遵守的行為 | 先改 `shared/RULES.md`，再改各平台 |

## 六、命名

- **voicetyper** 是 Linux 版的舊名，仍用在服務名、`~/.config/voicetyper/`、`~/.local/share/voicetyper/`、socket。
- **whispertyper／WhisperTyper** 用在 Mac、Windows、App 名稱與共用模組。
- 兩者是同一個專案。統一命名需搭配搬家腳本保留既有使用者設定，排在後續整理階段執行。
