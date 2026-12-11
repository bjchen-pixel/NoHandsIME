# NoHandsIME

**繁體中文** · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

> [!IMPORTANT]
> 👉 **第一次來、不會寫程式？從這裡開始 → [小白安裝指引（圖文說明書）](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E4%BD%BF%E7%94%A8%E8%AA%AA%E6%98%8E%E6%9B%B8.html)**
>
> 這一頁下面的程式碼不用看懂。打開說明書，把裡面準備好的文字複製貼給 AI 助理（例如 Claude、ChatGPT），它會一步步幫你裝好。也有 [PDF 版](docs/manual/NoHandsIME-使用說明書.pdf)。

**用注音的人，終於有一個「講完就直接出字」的語音輸入工具。**  
按熱鍵說話 → AI 潤成通順的台灣口語 → 透過系統輸入法直接打進游標位置。  
Chrome、VS Code、Electron 程式都打得進去，不改你的剪貼簿，不跟新酷音打架。

![NoHandsIME 示範：口述含口誤，約 1 秒後整理好的文字直接打進游標，輸入法維持注音](docs/demo.gif)

<sub>實際口述：「那個幫我記一下明天下午3點，哦不對改成4點半要跟客戶開會，記得把簡報檔案帶過去」→ 去掉贅字、只留改口後的說法、補上標點，約 1 秒打進游標；全程輸入法停在注音（右上角「注」）。</sub>

![翻譯輸出示範：講中文，游標處直接打出英文，再切成日文](docs/demo-translate.gif)

<sub>v1.3.0 翻譯輸出（示意動畫，譯文是實際送進 Groq 得到的結果）：同一句中文口述，選單「翻譯輸出」選英文就打出英文、選日文就打出日文，口頭的「呃」「那個」一樣會先整理掉。</sub>

[![tests](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml/badge.svg)](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

macOS ✅ · Linux（GNOME / IBus）✅ · Windows ✅ · 免費 Groq API · 可完全離線 · GPL-3.0  
*Powered by OpenAI Whisper & Groq（非官方專案）*

> **English speakers:** see **[README.en.md](README.en.md)**. Issues and PRs in English are welcome.


---

## 為什麼做這個工具？

多數開源語音輸入工具是以純英文鍵盤環境設計，靠「改寫剪貼簿＋模擬按 `Ctrl+V` / `Cmd+V`」送字；但在**繁體中文（注音／新酷音）、簡體拼音、日文假名、韓文**等常駐系統輸入法的環境下，模擬按鍵常與輸入法組字狀態衝突，或在瀏覽器、VS Code、Electron 對話框裡貼不進去。

**NoHandsIME 走系統輸入法原生管道：**

1. **按一下熱鍵說話，再按一下結束**。
2. **雲端高速辨識＋台灣口語潤飾**（Groq Whisper `large-v3` ＋ Qwen 潤飾，斷網自動退回本機離線模型；支援自訂詞彙與同音字修正）。
3. **透過作業系統標準輸入法框架（Linux `IBus`、macOS `Input Method Kit`、Windows `TSF`）直接把字送進游標位置**，幾毫秒內自動切回你原本正在用的注音／英文／日文輸入法，不污染剪貼簿、也不在密碼欄誤送文字。
4. **翻譯輸出（v1.3.0）**：選單的「翻譯輸出」選英文、日文或韓文，開口講中文，游標處就直接出現譯文（翻譯失敗時照樣送出中文並提醒）。
5. **說英文、英文介面（v1.4.1）**：選單的「說話語言」改成英文，就能直接口述英文（不會被轉成中文、用半形標點、句尾自動補空格）；選單、通知、設定頁與安裝程式跟著系統語言，系統是中文顯示中文，其他語言一律顯示英文。

---

## 三平台現況與社群協作邀請（Roadmap & Help Wanted）

這是一個由作者日常自用並開源分享的工具。目前各平台成熟度不同，誠實列出如下，**非常歡迎熟悉相關領域的朋友一起發 PR 接力完善**：

| 平台 | 語音辨識 | AI 潤飾 | 文字送出管道 | 狀態與待補強項目（Help Wanted） | 平台說明 |
|---|---|---|---|---|---|
| **macOS**（Apple Silicon, 14+） | Groq Whisper `large-v3`（斷網退回本機 `mlx-whisper`） | Groq Qwen（可選 DeepSeek／純本機） | ✅ **Input Method Kit（`WhisperTyperIM`）** 零奪焦直出＋原生 App 智慧分流 | **日常主力可用**。待補強：Intel Mac 相容、打包獨立安裝檔 | [mac/README.md](mac/README.md) |
| **Linux**（Ubuntu / Zorin GNOME Wayland） | Groq Whisper `large-v3`（斷網退回本機 `faster-whisper`） | Groq Qwen（可選 DeepSeek／純本機） | ✅ **IBus 系統輸入法引擎**直出（退路 AT-SPI＋貼上） | **日常主力可用**。🙌 *Help Wanted*：KDE Plasma 與 `fcitx5` 輸入法框架支援 | [linux/README.md](linux/README.md) |
| **Windows**（10 / 11） | Groq Whisper `large-v3`（斷網退回本機 `faster-whisper`，NVIDIA CUDA / CPU） | Groq Qwen（可選 DeepSeek／本機去贅字） | ✅ **TSF（Text Services Framework）文字服務**直出，跟微軟注音並存不用切換（v1.4.1 起；送不進去時放剪貼簿＋提示視窗） | **可用**。🙌 *Help Wanted*：32 位元程式支援、以系統管理員執行的程式 | [windows/README.md](windows/README.md) |

### 未來發展方向（歡迎一起參與）
- **🌏 亞洲多語系強化（CJK & Asian Languages）**：深化繁中、簡中、日文、韓文等亞洲語言的標點習慣、專有名詞詞庫與輸入法切換相容性。
- **🔄 跨語口述直出（講母語 → 直接填入外文）**：✅ **v1.3.0 已上線**（中文 → 英文／日文／韓文，三平台都有）。下一步：更多語言、專有名詞的譯法（例如自訂詞彙裡的詞要怎麼翻）。
- **📦 一鍵安裝體驗**：補齊三平台預編譯 Releases 與首次設定引導。

> **關於名稱**：本專案原名 WhisperTyper，2026-12 起對外改名為 NoHandsIME。程式內部的名稱（Mac App 與輸入法 `WhisperTyper`／`WhisperTyperIM`、設定目錄 `~/.config/whispertyper`、Linux 服務 `voicetyper`）暫時沿用舊代號，避免已安裝的使用者需要重新設定；之後的版本會再統一。

> **維護說明**：本專案為作者工作之餘自用分享的開源工具，歡迎 Fork 或搭配 AI 程式助理依自身環境修改；Issue 與功能許願會視空檔查看，恕不保證即時回覆。

---

## 隱私與金鑰說明（資料去向完全透明）

- **無中間伺服器**：每位使用者在自己電腦設定免費的 [Groq API Key](https://console.groq.com/)。語音與文字由你的電腦**直接連線至 Groq 官方 API**，**絕不會經過作者的任何伺服器**。
- **完全離線模式**：在選單的「服務與金鑰…」把語音辨識選「本機」，並關閉雲端 AI 潤飾，錄音與文字全程留在你的電腦本機處理，一個字都不上雲。
- 金鑰從選單的「服務與金鑰…」輸入（只顯示圓點，存檔時連線驗證；使用中失效會跳出提醒），僅存於本機（權限 `600` 或系統鑰匙圈／認證管理員），絕不寫入專案或紀錄檔。
- 錄音裡沒有人聲時不送辨識，避免雲端辨識對靜音吐出字幕幻覺，也省額度。

---

## 快速開始與文件導覽

- **一般使用者安裝教學**：請直接閱讀 **[圖文使用說明書](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E4%BD%BF%E7%94%A8%E8%AA%AA%E6%98%8E%E6%9B%B8.html)**（[PDF 版](docs/manual/NoHandsIME-使用說明書.pdf)）（內附可直接複製貼給 AI 助理的安裝指令）。
- **開發者與架構文件**：
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：專案目錄、共用模組與三平台程式架構
  - [docs/PLATFORMS.md](docs/PLATFORMS.md)：Linux `IBus` 與 macOS `Input Method Kit` 系統輸入法送字設計對照
  - [shared/RULES.md](shared/RULES.md)：三平台行為規範與密碼欄安全防護準則

---

## 致謝

本專案站在許多開源專案的肩膀上：語音辨識用 OpenAI 的 [Whisper](https://github.com/openai/whisper) 模型（雲端經 [Groq](https://groq.com/)，本機用 [mlx-whisper](https://github.com/ml-explore/mlx-examples)／[faster-whisper](https://github.com/SYSTRAN/faster-whisper)），潤飾用 Qwen，人聲偵測用 [Silero VAD](https://github.com/snakers4/silero-vad)，繁簡轉換用 [OpenCC](https://github.com/BYVoid/OpenCC)。送字做法參考了 [openless](https://github.com/Open-Less/openless)、[voice-input](https://github.com/wenck/voice-input)、[openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux) 的公開設計（未複製程式碼）。完整清單與各自授權見 **[CREDITS.md](CREDITS.md)**。本專案與 OpenAI、Groq 等公司無隸屬關係。

---

## 關於作者與授權

- **作者**：BJ Chen
- **授權條款**：本專案採用 **GNU GPL v3** 釋出，詳見 [LICENSE](LICENSE)，並依第 7 條附加作者署名保留條款，詳見 [ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md)。歡迎自由使用、研究、修改與分享；修改或再散布時請保留程式「關於」資訊與說明文件中的原始作者名稱與網站連結。
