# NoHandsIME

[繁體中文](README.md) · [English](README.en.md) · **简体中文** · [日本語](README.ja.md) · [한국어](README.ko.md)

> [!IMPORTANT]
> 👉 **第一次来、不会写代码？从这里开始 → [小白安装指引（图文说明书）](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%E4%B9%A6.html)**
>
> 下面的代码不用看懂。打开说明书，把里面准备好的文字复制粘贴给 AI 助手（例如 Claude、ChatGPT），它会一步步帮你装好。也有 [PDF 版](docs/manual/NoHandsIME-使用说明书.pdf)。

**给离不开输入法的人用的语音输入：说完就直接出字。**
按快捷键说话 → AI 整理成通顺的书面文字 → 通过系统输入法直接上屏到光标位置。
Chrome、VS Code、Electron 程序都能输入，不改你的剪贴板，也不和输入法冲突。

![NoHandsIME 演示：口述内容带口误，约 1 秒后整理好的文字直接上屏，输入法全程保持注音](docs/demo.gif)

<sub>实际口述：“那个帮我记一下明天下午3点，哦不对改成4点半要跟客户开会，记得把简报文件带过去” → 去掉语气词、只保留改口后的说法、补上标点，约 1 秒上屏；全程输入法停在注音（右上角“注”）。</sub>

![翻译输出演示：说中文，光标处直接输出英文，再切换成日文](docs/demo-translate.gif)

<sub>v1.3.0 翻译输出（示意动画，译文是实际发给 Groq 得到的结果）：同一句中文口述，菜单“翻译输出”选英文就输出英文、选日文就输出日文，“呃”“那个”这类口头语会先整理掉。</sub>

[![tests](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml/badge.svg)](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

macOS ✅ · Linux（GNOME / IBus）✅ · Windows ✅ · 免费 Groq API · 可完全离线 · GPL-3.0
*Powered by OpenAI Whisper & Groq（非官方项目）*

> **目前的语言范围：** 文字整理与输出是针对**台湾普通话（繁体中文）**调校的，输出会转成台湾繁体与台湾用语。从 v1.3.0 起，“翻译输出”可以讲中文、直接打出英文、日文或韩文；从 v1.4.1 起也可以**直接用英文口述**，菜单跟随系统语言（系统是中文时显示中文，其他一律英文）。简体中文输出与用日文、韩文口述还在规划中。下面介绍的“通过系统输入法上屏”与语言无关，欢迎一起把它适配到简体中文和其他语言。


---

## 为什么做这个工具？

大多数开源语音输入工具是按纯英文键盘环境设计的，靠“写入剪贴板＋模拟按 `Ctrl+V` / `Cmd+V`”上屏。但在**繁体注音、简体拼音、日文假名、韩文**等常驻系统输入法的环境下，模拟按键经常和输入法的组字状态冲突，或者在浏览器、VS Code、Electron 对话框里粘贴不进去。

**NoHandsIME 走系统输入法的原生通道：**

1. **按一下快捷键开始说话，再按一下结束。**
2. **云端高速识别＋口语整理**（Groq Whisper `large-v3` ＋ Qwen 整理；断网时自动退回本机离线模型；支持自定义词汇与同音字纠正）。
3. **通过操作系统标准输入法框架（Linux `IBus`、macOS `Input Method Kit`、Windows `TSF`）把文字直接上屏到光标位置**，几毫秒内自动切回你原本在用的输入法；不污染剪贴板，也不会在密码框里误输入。
4. **翻译输出（v1.3.0）**：在菜单“翻译输出”里选英文、日文或韩文，开口说中文，光标处就直接出现译文（翻译失败时照样送出中文并提醒）。
5. **说英文、英文界面（v1.4.1）**：把菜单“说话语言”改成英文，就能直接用英文口述（不会被转成中文、用半角标点、句尾自动补空格）；菜单、通知、设置页和安装程序跟随系统语言，系统是中文时显示中文，其他语言一律显示英文。

---

## 三平台现状与协作邀请（Roadmap & Help Wanted）

这是作者日常自用并开源分享的工具。各平台成熟度不同，如实列出如下，**非常欢迎熟悉相关领域的朋友提 PR 一起完善**：

| 平台 | 语音识别 | AI 整理 | 文字上屏方式 | 状态与待补强项目（Help Wanted） | 平台说明 |
|---|---|---|---|---|---|
| **macOS**（Apple Silicon, 14+） | Groq Whisper `large-v3`（断网退回本机 `mlx-whisper`） | Groq Qwen（可选 DeepSeek／仅规则整理） | ✅ **Input Method Kit（`WhisperTyperIM`）** 不抢焦点直接上屏；苹果原生应用走智能粘贴 | **日常主力可用**。待补强：Intel Mac 兼容、独立安装包 | [mac/README.md](mac/README.md) |
| **Linux**（Ubuntu / Zorin GNOME Wayland） | Groq Whisper `large-v3`（断网退回本机 `faster-whisper`） | Groq Qwen（可选 DeepSeek／仅规则整理） | ✅ **IBus 输入法引擎**直接上屏（退路：AT-SPI＋粘贴） | **日常主力可用**。🙌 *Help Wanted*：KDE Plasma 与 `fcitx5` 输入法框架支持 | [linux/README.md](linux/README.md) |
| **Windows**（10 / 11） | Groq Whisper `large-v3`（断网退回本机 `faster-whisper`，NVIDIA CUDA / CPU） | Groq Qwen（可选 DeepSeek／仅规则整理） | ✅ **TSF（Text Services Framework）文字服务**直接上屏，和微软输入法并存、不用切换（v1.4.1 起；上屏失败时放剪贴板＋提示窗口） | **可用**。🙌 *Help Wanted*：32 位程序、以管理员身份运行的程序 | [windows/README.md](windows/README.md) |

各平台的说明文件目前只有繁体中文版。

### 未来方向（欢迎参与）
- **🌏 亚洲多语种强化**：完善繁中、简中、日文、韩文等语言的标点习惯、专有名词词库与输入法切换兼容性。
- **🔄 跨语种口述直出（说母语 → 直接输出外文）**：✅ **v1.3.0 已上线**（中文 → 英文／日文／韩文，三个平台都支持）。下一步：更多语言、专有名词的译法（例如自定义词汇里的词要怎么翻）。
- **📦 一键安装**：补齐三平台预编译 Releases 与首次设置引导。

> **关于名称**：本项目原名 WhisperTyper，2026 年 12 月起对外改名为 NoHandsIME。程序内部名称（Mac 应用与输入法 `WhisperTyper`／`WhisperTyperIM`、配置目录 `~/.config/whispertyper`、Linux 服务 `voicetyper`）暂时沿用旧名，避免已安装的用户需要重新设置；之后的版本会统一。

> **维护说明**：本项目是作者业余自用分享的开源工具，欢迎 Fork，或借助 AI 编程助手按自己的环境修改；Issue 与功能需求会在有空时查看，不保证及时回复。

---

## 隐私与密钥（数据去向完全透明）

- **没有中间服务器**：每位用户在自己的电脑上设置免费的 [Groq API Key](https://console.groq.com/)。语音与文字由你的电脑**直接连接 Groq 官方 API**，**绝不经过作者的任何服务器**。
- **完全离线模式**：在菜单的“服務與金鑰…”（服务与密钥）里把语音识别选为“本機”（本机），并关闭云端 AI 整理，录音与文字就全程留在你的电脑上处理。
- 密钥在同一个窗口里输入（只显示圆点，保存时联网验证；使用中失效会弹出提醒），只保存在本机（权限 `600` 或系统钥匙串／Windows 凭据管理器），绝不写入项目或日志文件。
- 录音里没有人声时不送去识别，避免云端识别对着静音“幻听”出字幕，也节省额度。

---

## 快速开始与文档导览

- **普通用户安装教程**：请直接阅读 **[图文使用说明书](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E4%BD%BF%E7%94%A8%E8%AF%B4%E6%98%8E%E4%B9%A6.html)**（[PDF 版](docs/manual/NoHandsIME-使用说明书.pdf)），内附可直接复制给 AI 助手的安装指令（另有繁体中文、英文、日文、韩文版）。
- **开发者与架构文档**（繁体中文）：
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：项目目录、共享模块与三平台程序架构
  - [docs/PLATFORMS.md](docs/PLATFORMS.md)：Linux `IBus` 与 macOS `Input Method Kit` 上屏设计对照
  - [shared/RULES.md](shared/RULES.md)：三平台行为规范与密码框安全防护准则

---

## 致谢

本项目站在许多开源项目的肩膀上：语音识别使用 OpenAI 的 [Whisper](https://github.com/openai/whisper) 模型（云端经 [Groq](https://groq.com/)，本机用 [mlx-whisper](https://github.com/ml-explore/mlx-examples)／[faster-whisper](https://github.com/SYSTRAN/faster-whisper)），整理用 Qwen，人声检测用 [Silero VAD](https://github.com/snakers4/silero-vad)，繁简转换用 [OpenCC](https://github.com/BYVoid/OpenCC)。上屏做法参考了 [openless](https://github.com/Open-Less/openless)、[voice-input](https://github.com/wenck/voice-input)、[openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux) 的公开设计（未复制代码）。完整清单与各自许可证见 **[CREDITS.md](CREDITS.md)**。本项目与 OpenAI、Groq 等公司无隶属关系。

---

## 作者与许可证

- **作者**：BJ Chen
- **许可证**：本项目以 **GNU GPL v3** 发布，详见 [LICENSE](LICENSE)，并依第 7 条附加作者署名保留条款，详见 [ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md)。欢迎自由使用、研究、修改与分享；修改或再发布时，请保留程序“关于”信息与说明文档中的原作者姓名与网站链接。
