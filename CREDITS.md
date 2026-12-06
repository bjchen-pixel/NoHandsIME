# 致謝與第三方元件（Credits & Third-Party Components）

本專案自己寫的部分，是「熱鍵錄音 → 辨識 → 潤飾 → 經系統輸入法送字」這條流程的串接、各平台的輸入法送字（macOS Input Method Kit、Linux IBus）、詞彙與改正規則、以及安全退路。**語音辨識、本機推論、繁簡轉換等核心能力都來自下列開源專案與服務**，在此致謝。

這些套件由使用者安裝時自行下載（`pip install`），本倉庫沒有收錄它們的原始碼或模型檔；各自的授權以原專案為準。

This project's own code is the pipeline glue (hotkey → recognition → cleanup → commit through the OS input method), the per-platform input-method delivery, vocabulary rules and fallbacks. The speech recognition, local inference and Chinese conversion it relies on come from the projects and services below. They are downloaded at install time; this repository does not vendor their code or model weights.

## 語音辨識模型與雲端服務 / Models & services

| 名稱 | 在本專案的用途 | 提供者 | 授權／性質 |
|---|---|---|---|
| [Whisper](https://github.com/openai/whisper) | 語音辨識模型：雲端用 `whisper-large-v3`，Mac 本機退路用 `whisper-large-v3-turbo`，Linux／Windows 本機用 faster-whisper 轉換版 | OpenAI | MIT |
| [Groq API](https://groq.com/) | 雲端辨識（Whisper large-v3）與潤飾（Qwen）；金鑰由使用者自行申請 | Groq | 雲端服務，依 Groq 服務條款 |
| [Qwen](https://github.com/QwenLM) | 潤飾用的語言模型（經 Groq API 呼叫） | 阿里巴巴 Qwen 團隊 | 經雲端服務使用 |
| [DeepSeek API](https://www.deepseek.com/) | 選用的潤飾服務（Windows 預設） | DeepSeek | 雲端服務，依 DeepSeek 服務條款 |

本專案與 OpenAI、Groq、阿里巴巴、DeepSeek 皆無隸屬或合作關係。Not affiliated with or endorsed by OpenAI, Groq, Alibaba or DeepSeek.

## 開源套件 / Open-source libraries

| 套件 | 用途 | 授權 |
|---|---|---|
| [mlx-whisper](https://github.com/ml-explore/mlx-examples)、[MLX](https://github.com/ml-explore/mlx)（Apple） | Mac 本機辨識（Apple Silicon） | MIT |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper)（SYSTRAN） | Linux／Windows 本機辨識 | MIT |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2)（OpenNMT） | faster-whisper 的推論引擎 | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) | 偵測有沒有人聲，過濾空白錄音 | MIT |
| [opencc-python](https://github.com/yichen0831/opencc-python)（OpenCC 的 Python 重寫版；原專案 [BYVoid/OpenCC](https://github.com/BYVoid/OpenCC)） | 簡體轉台灣繁體 | Apache-2.0 |
| [PyTorch](https://github.com/pytorch/pytorch) | Silero VAD 的執行環境 | BSD-3-Clause（內附元件另含 Apache-2.0、MIT 等寬鬆授權） |
| [NumPy](https://github.com/numpy/numpy)、[SciPy](https://github.com/scipy/scipy) | 音訊處理 | BSD-3-Clause（內附元件另含 MIT 等寬鬆授權） |

作業系統框架：macOS Input Method Kit（Apple）、Linux [IBus](https://github.com/ibus/ibus)、PyGObject／GTK。

## 參考過做法的專案 / Prior art we learned from

下列專案啟發了本專案的送字做法。**我們只參考公開的設計思路，沒有複製其程式碼**（其中有 AGPL 授權與未附授權的專案，本專案的實作皆為自行撰寫）。

| 專案 | 我們參考的做法 | 授權 |
|---|---|---|
| [Open-Less/openless](https://github.com/Open-Less/openless) | Linux 以 fcitx5 外掛送字、Windows 自製 TSF 輸入法的方向 | AGPL-3.0 |
| [wenck/voice-input](https://github.com/wenck/voice-input) | Linux 送字時臨時切換到自己的 IBus 引擎、送完切回 | 未附授權檔 |
| [SidUParis/openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux) | 同上的 IBus 臨時切換；觀察使用者修正來建議加詞的構想 | GPL-3.0 |

如果你是上述專案的作者，認為這裡的描述有誤或希望調整，歡迎開 Issue 告訴我們。
