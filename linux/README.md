# WhisperTyper · Linux（GNOME／Wayland）

> 第二版現況（2026-12-06）。在 Ubuntu 24.04／Zorin OS 18（GNOME 46、Wayland、IBus＋新酷音）開發與實測。
> 程式在 repo 裡的位置與分工見 [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md)；三平台對照見 [docs/PLATFORMS.md](../docs/PLATFORMS.md)。
> Linux 版的服務、目錄沿用舊名 **voicetyper**，跟 WhisperTyper 是同一個程式。

## 使用方式

1. 游標放在想輸入的地方（瀏覽器、VS Code、聊天框、文件都可以）。
2. 按一下「**変換**」鍵 → 狀態列麥克風變紅（錄音中），開始說話。
3. 再按一下「**変換**」鍵 → 麥克風變黃（辨識中），完成後文字直接出現在游標位置。
4. 送不進去時（密碼欄、IBus 沒在跑、找不到輸入框）：文字放進剪貼簿，並跳出顯示全文的視窗，點回輸入位置按 Ctrl+V 即可。

麥克風顏色：藍＝待命、紅＝錄音中、黃＝辨識中、灰＝服務沒有回應。Linux 錄音時系統右上角的橘色隱私指示跟這個圖示無關。

### 文字怎麼送進輸入框

服務啟動時向 IBus 註冊自己的輸入法引擎 `whispertyper`（不會出現在你的輸入法清單）。送字時：臨時把輸入法切到它 → 把文字交給目前有焦點的輸入框 → 切回你原本的輸入法（例如新酷音）。整個過程約 0.05 秒，不用剪貼簿、不模擬按鍵。

- 輸入框是密碼／PIN 欄位 → 不送字，改跳提示視窗。
- 送字途中你自己換了輸入法 → 不會被切回去。
- IBus 不在、引擎拿不到焦點 → 退回舊做法：查焦點（GNOME 擴充功能＋AT-SPI）、確認可編輯才用 ydotool 送 Ctrl+V，否則跳提示視窗。
- 設定 `delivery=paste` 可以整個改回舊做法。

## 狀態列選單

最上面一列是狀態與辨識引擎（例如「● 待命 · Groq（雲端）」），下一列是「上一句」的開頭（點一下複製整句；打進密碼欄的那句不顯示）。再來是開始／停止錄音（錄音、辨識中才出現「取消錄音」）、三種模式（去贅字／AI 整理／原文，AI 整理會標出目前用哪一家）、說話語言、翻譯輸出；「設定」子選單有服務與金鑰…、自訂詞彙…、允許 AI 潤飾、登入後自動啟動；「疑難排解」子選單有查看記錄、重啟並載入程式；最後是結束 WhisperTyper。

「服務與金鑰…」視窗：選辨識服務（Groq 雲端／本機）、AI 整理用哪一家（Groq Qwen／DeepSeek），並設定 Groq、DeepSeek 金鑰（輸入只顯示圓點，會檢查格式、存檔後連線驗證）。使用中金鑰被拒絕時，會跳出不會自動消失的通知（勿擾模式下也看得到）。

沒有人聲的錄音（靜音、底噪、鍵盤聲）不會送去辨識，也不會打字，避免雲端辨識把雜音「聽」成「謝謝觀看」之類的字。

## 設定

設定檔 `~/.config/voicetyper/config`，一行一個 `key=value`；大部分可以從狀態列選單改。

| 項目 | 值（粗體為預設） | 作用 |
|---|---|---|
| `mode` | `raw`／`clean`／**`ai`** | 原文（中文會轉繁體）／去贅字／雲端潤飾 |
| `asr` | **`groq`**／`local` | 辨識送 Groq，或只用本機模型 |
| `polish` | **`groq`**／`deepseek` | ai 模式用哪家潤飾 |
| `deepseek` | **`on`**／`off` | 是否允許 AI 潤飾（名稱是歷史遺留，現在管的是所有雲端潤飾；也相容舊的 `ai_cleanup=`） |
| `delivery` | **`ibus`**／`paste` | 送字方式 |
| `archive` | **`on`**／`off` | 是否保留錄音存檔 |
| `archive_keep` | **`200`** | 存檔保留幾筆 |

| 檔案 | 位置 |
|---|---|
| Groq 金鑰 | `~/.config/voicetyper/groq.key`（權限 600；建議用選單「服務與金鑰…」，會檢查長度與格式） |
| DeepSeek 金鑰（選用） | `~/.config/voicetyper/deepseek.key`（權限 600；同樣可從「服務與金鑰…」設定） |
| 詞彙檔 | `~/.config/voicetyper/vocabulary.txt`（選單「自訂詞彙…」開啟；改完下一句就生效） |
| 錄音存檔 | `~/.local/share/voicetyper/recordings/` |
| 本機辨識模型 | 預設自動使用 `faster-whisper` 的 `small` 模型；可在設定檔加 `local_model=<路徑>` 或環境變數 `VOICETYPER_MODEL` 指定既有模型目錄 |

## 安裝

### 更新已經裝過的機器

```bash
bash linux/install-ui.sh
```

可以重複執行。會複製程式、狀態列服務、systemd drop-in、GNOME 擴充功能，並重啟服務；不會動金鑰、設定和詞彙檔。

### 全新安裝（Ubuntu 24.04／Zorin OS 18，GNOME Wayland）

照順序做，第 3 步與第 6 步之後要重新開機或重新登入。

1. **系統套件**
   ```bash
   sudo apt install python3-venv python3-gi gir1.2-ayatanaappindicator3-0.1 gir1.2-ibus-1.0 \
     pipewire-bin wl-clipboard ydotool zenity libnotify-bin libglib2.0-bin
   ```
2. **Python 環境**（`--system-site-packages` 才能用系統的 GTK 與 IBus 綁定）
   ```bash
   python3 -m venv --system-site-packages ~/.local/share/voicetyper/venv
   ~/.local/share/voicetyper/venv/bin/pip install -r linux/requirements.txt
   ```
3. **退路用的 ydotool 權限**（只有 IBus 走不通、退回貼上時才用到；設完重新開機）
   ```bash
   echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/80-uinput.rules
   echo uinput | sudo tee /etc/modules-load.d/uinput.conf
   sudo usermod -aG input "$USER"
   ```
4. **本機模型**：首次啟動時 `faster-whisper` 會自動下載 `small` 離線退路模型（約 500 MB）；若本機已有 CTranslate2 模型目錄，可在 `~/.config/voicetyper/config` 加 `local_model=/path/to/model`。
5. **語音服務與熱鍵**（在 repo 根目錄執行）
   ```bash
   mkdir -p ~/.config/systemd/user ~/.local/bin
   cp linux/voicetyper.service ~/.config/systemd/user/
   cp linux/voicetyper-toggle ~/.local/bin/ && chmod +x ~/.local/bin/voicetyper-toggle
   ```
   熱鍵：設定 → 鍵盤 → 自訂快速鍵，指令填 `~/.local/bin/voicetyper-toggle toggle`，按「変換」鍵（或任何你想用的鍵）。
6. **其餘全部**：`bash linux/install-ui.sh`（服務掛到登入啟動、狀態列、GNOME 擴充功能、輔助使用設定）。完成後**登出再登入**。
7. **金鑰**：狀態列選單「服務與金鑰…」→ Groq 那一列按「設定…」。
8. **檢查**：`bash linux/doctor.sh`，全部 ✅ 才算裝好；有 ❌ 會附修正方法。

## 疑難排解

| 症狀 | 看什麼、怎麼做 |
|---|---|
| 按熱鍵沒反應、麥克風是灰的 | `systemctl --user status voicetyper`；沒在跑就 `systemctl --user start voicetyper`。服務設定成跟著每次登入啟動（2026-12-05 起），如果重新登入後仍沒起來，看紀錄 |
| 看紀錄 | `journalctl --user -u voicetyper -n 50`（**一定要加 `-u`**，全域搜尋會跑好幾分鐘） |
| 字沒送進去 | `journalctl --user -u voicetyper -n 20 \| grep -E 'ibus delivery\|delivery action'`：`ibus_committed` 是成功；`ibus_no_focus`、`ibus_unavailable` 代表退回貼上；`fallback` 代表跳了提示視窗 |
| 輸入法卡在怪的狀態 | `ibus engine` 看目前引擎；`ibus engine chewing` 切回新酷音。服務停止時會自動補回，若沒補回就手動切 |
| 辨識很慢 | 紀錄的 `asr_engine=`：`local(fallback)` 代表 Groq 失敗退回本機（斷網、429 限流、金鑰錯誤） |
| 安裝哪裡沒設好 | `bash linux/doctor.sh` |

## 測試

```bash
~/.local/share/voicetyper/venv/bin/python -m unittest discover -s linux/tests
```

實際桌面測試（會開測試視窗）：`~/.local/share/voicetyper/venv/bin/python linux/tests/focus_live.py`。

手動測送字：對 `$XDG_RUNTIME_DIR/voicetyper.sock` 送 `deliver <文字>` 會走完整送字流程，**會送到當下的焦點**，測試前先確認焦點在哪裡。

## 已知限制

- 只支援 GNOME＋IBus。用 fcitx5 或其他桌面環境的機器，IBus 送字不會生效，只能走退回的貼上路線。
- 終端機不吃 Ctrl+V（要 Ctrl+Shift+V），走退回路線時會貼不進去；IBus 送字不受影響。
- 早期架構演進（「問桌面，不問 App」、Electron 輔助使用設定等）保留作為無 IBus 環境的退路。
