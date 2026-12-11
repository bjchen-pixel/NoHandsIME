# NoHandsIME

[繁體中文](README.md) · **English** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

> [!IMPORTANT]
> 👉 **New here and not a programmer? Start here → [Beginner install guide (illustrated manual)](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-User-Guide.html)**
>
> You don't need to understand the code below. Open the manual and paste its ready-made text into an AI assistant (such as Claude or ChatGPT); it will install everything step by step. [PDF](docs/manual/NoHandsIME-User-Guide.pdf)

**Voice typing that finally works for people who live inside an input method.**
Press a hotkey and talk → an LLM turns it into clean, natural text → the text is committed through the OS input-method framework straight into the cursor.
It types into Chrome, VS Code and Electron apps, leaves your clipboard alone, and does not fight your IME.

![NoHandsIME demo: a dictated sentence with a self-correction, cleaned up and typed into the cursor about 1 second later while the IME stays on Zhuyin](docs/demo.gif)

<sub>Dictated (in Mandarin): "Um, note that tomorrow at 3 pm, oh no, make it 4:30, I meet a client; remember to bring the slides" → fillers removed, only the corrected time kept, punctuation added, typed into the cursor in about 1 second, with the IME left on Zhuyin the whole time (the 「注」 indicator, top right).</sub>

![Translate output demo: speak Mandarin, English appears at the cursor, then Japanese](docs/demo-translate.gif)

<sub>v1.3.0 translate output (illustrative animation; the translations are real Groq outputs): the same spoken Mandarin sentence comes out in English or Japanese depending on the 翻譯輸出 (Translate output) menu, with fillers like 呃 and 那個 removed first.</sub>

[![tests](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml/badge.svg)](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

macOS ✅ · Linux (GNOME / IBus) ✅ · Windows ✅ · Free Groq API · Fully offline mode · GPL-3.0
*Powered by OpenAI Whisper & Groq (unofficial project)*

> **Language scope today:** text clean-up and output are tuned for **Taiwanese Mandarin (Traditional Chinese)**. Since v1.3.0, Translate output lets you speak Mandarin and type English, Japanese or Korean. Since v1.4.1 you can also **dictate in English**, and the menus follow your system language (English unless the system is Chinese). Simplified Chinese output and dictating in Japanese or Korean are on the roadmap. The IME-based delivery described below is language-agnostic, and help adapting it to other languages is very welcome.


---

## Why this tool?

Most open-source voice-typing tools were built for plain English keyboards: they put the text on the clipboard and simulate `Ctrl+V` / `Cmd+V`. If you always keep a system IME running (Zhuyin, Pinyin, Japanese kana, Korean Hangul…), simulated keystrokes often collide with the IME's composition state, or simply fail inside browsers, VS Code and Electron dialogs.

**NoHandsIME goes through the native input-method channel instead:**

1. **Press the hotkey once to talk, press it again to stop.**
2. **Fast cloud recognition plus clean-up** (Groq Whisper `large-v3` and a Qwen clean-up pass; falls back to an offline local model when the network is down; custom vocabulary and homophone fixes).
3. **The text is committed through the OS input-method framework** (Linux `IBus`, macOS `Input Method Kit`, Windows `TSF`) right at the cursor, then the tool switches back to your usual input method within milliseconds. No clipboard pollution, and nothing is typed into password fields.
4. **Translate output (v1.3.0):** pick English, Japanese or Korean under "Translate output" in the menu, speak Mandarin, and the translation appears at the cursor (if translation fails, the Mandarin text is sent and you get a notice).
5. **Dictate in English, English interface (v1.4.1):** set "Spoken language" to English in the menu and speak English: it is not turned into Chinese, punctuation stays half-width, and each sentence ends with a space. Menus, notices, settings pages and the Windows installer follow your system language: Chinese on a Chinese system, English otherwise.

---

## Platform status and help wanted

This is a tool the author uses every day and shares as open source. The platforms are at different stages; here is an honest list. **Pull requests from people who know these areas are very welcome.**

| Platform | Speech recognition | AI clean-up | Text delivery | Status / help wanted | Docs |
|---|---|---|---|---|---|
| **macOS** (Apple Silicon, 14+) | Groq Whisper `large-v3` (offline fallback: local `mlx-whisper`) | Groq Qwen (or DeepSeek / rules only) | ✅ **Input Method Kit (`WhisperTyperIM`)**, no focus stealing; native Apple apps use a smart paste path | **Daily driver.** To do: Intel Mac support, standalone installer | [mac/README.md](mac/README.md) |
| **Linux** (Ubuntu / Zorin, GNOME on Wayland) | Groq Whisper `large-v3` (offline fallback: local `faster-whisper`) | Groq Qwen (or DeepSeek / rules only) | ✅ **IBus engine** (fallback: AT-SPI + paste) | **Daily driver.** 🙌 *Help wanted:* KDE Plasma and `fcitx5` support | [linux/README.md](linux/README.md) |
| **Windows** (10 / 11) | Groq Whisper `large-v3` (offline fallback: local `faster-whisper`, NVIDIA CUDA / CPU) | Groq Qwen (or DeepSeek / rules only) | ✅ **TSF (Text Services Framework) text service**, running alongside your IME with no switching (since v1.4.1; if it cannot type, the text goes to the clipboard with a notice) | **Usable.** 🙌 *Help wanted:* 32-bit apps, apps running as administrator | [windows/README.md](windows/README.md) |

The per-platform READMEs are in Traditional Chinese for now.

### Where it is heading (join in)
- **🌏 Better CJK and Asian language support:** punctuation habits, terminology and IME-switching compatibility for Traditional and Simplified Chinese, Japanese, Korean and more.
- **🔄 Speak one language, type another:** ✅ **shipped in v1.3.0** (Mandarin → English / Japanese / Korean, on all three platforms). Next: more languages, and how terms from your custom vocabulary should be translated.
- **📦 One-step install:** prebuilt releases and a first-run setup guide on all three platforms.

> **About the name:** the project was called WhisperTyper and was renamed NoHandsIME in December 2026. Internal names (the Mac app and input method `WhisperTyper` / `WhisperTyperIM`, the config folder `~/.config/whispertyper`, the Linux service `voicetyper`) stay unchanged for now so existing installs keep working; a later release will unify them.

> **Maintenance:** this is a side project the author uses and shares. Forks, and adapting it to your own setup with an AI coding assistant, are welcome. Issues and feature requests are read when time allows; replies are not guaranteed to be quick.

---

## Privacy and API keys

- **No middleman server:** each user sets up their own free [Groq API key](https://console.groq.com/). Audio and text go **directly from your computer to Groq's official API** and **never pass through any server run by the author**.
- **Fully offline mode:** in the menu, open **服務與金鑰…** ("Services and keys…"), set speech recognition to **本機** ("Local"), and turn off cloud AI clean-up. Audio and text then stay on your computer.
- Keys are entered in that same window (shown only as dots, verified online when saved; you get a notice if a key stops working). They are stored only on your machine (file mode `600`, or the system keychain / Windows Credential Manager) and are never written to the project or to log files.
- Recordings without any speech are not sent for recognition. This avoids the "subtitle hallucinations" cloud recognition produces on silence, and saves quota.

---

## Getting started and docs

- **Install guide for everyday users:** the **[illustrated user manual](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-User-Guide.html)** ([PDF](docs/manual/NoHandsIME-User-Guide.pdf)), with installation instructions you can paste straight into an AI assistant. It is also available in 繁體中文, 简体中文, 日本語 and 한국어.
- **Developer and architecture docs** (Traditional Chinese):
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): project layout, shared modules and per-platform structure
  - [docs/PLATFORMS.md](docs/PLATFORMS.md): how Linux `IBus` and macOS `Input Method Kit` delivery compare
  - [shared/RULES.md](shared/RULES.md): cross-platform behavior rules and password-field safeguards

---

## Acknowledgements

This project stands on many open-source shoulders: speech recognition uses OpenAI's [Whisper](https://github.com/openai/whisper) model (in the cloud via [Groq](https://groq.com/), locally via [mlx-whisper](https://github.com/ml-explore/mlx-examples) / [faster-whisper](https://github.com/SYSTRAN/faster-whisper)), clean-up uses Qwen, voice detection uses [Silero VAD](https://github.com/snakers4/silero-vad), and Chinese conversion uses [OpenCC](https://github.com/BYVoid/OpenCC). The delivery approach draws on the public designs of [openless](https://github.com/Open-Less/openless), [voice-input](https://github.com/wenck/voice-input) and [openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux) (no code copied). The full list and their licenses are in **[CREDITS.md](CREDITS.md)**. This project is not affiliated with OpenAI, Groq or any other company named here.

---

## Author and license

- **Author:** BJ Chen
- **License:** released under the **GNU GPL v3** (see [LICENSE](LICENSE)), with an additional attribution term under section 7 (see [ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md)). You are free to use, study, modify and share it; when you modify or redistribute it, keep the original author's name and website link in the program's "About" information and in the documentation.
