# NoHandsIME

[繁體中文](README.md) · [English](README.en.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · **한국어**

> [!IMPORTANT]
> 👉 **처음 오셨거나 코딩을 모르신다면 여기서 시작하세요 → [초보자 설치 안내 (그림 설명서)](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%EC%82%AC%EC%9A%A9%EC%84%A4%EB%AA%85%EC%84%9C.html)**
>
> 아래 코드는 몰라도 됩니다. 설명서에 준비된 문장을 AI 어시스턴트(Claude, ChatGPT 등)에 붙여 넣으면 단계별로 설치해 줍니다. [PDF](docs/manual/NoHandsIME-사용설명서.pdf)

**입력기(IME)를 늘 켜 두고 쓰는 사람을 위한 음성 입력. 말을 마치면 바로 글자가 입력됩니다.**
단축키를 누르고 말하기 → AI가 읽기 좋은 문장으로 다듬기 → 운영체제 입력기를 통해 커서 위치에 바로 입력.
Chrome, VS Code, Electron 앱에서도 입력되고, 클립보드를 건드리지 않으며, 입력기와 충돌하지 않습니다.

![NoHandsIME 데모: 말실수가 섞인 구술이 약 1초 만에 다듬어져 커서 위치에 입력되며, 입력기는 계속 주음(注音) 상태](docs/demo.gif)

<sub>실제 구술(중국어): "음, 내일 오후 3시, 아니 4시 반으로 고쳐서 고객 미팅 있다고 적어 줘, 발표 자료 챙기는 것도 잊지 말고" → 군말을 지우고 고쳐 말한 내용만 남기고 문장 부호를 붙여 약 1초 만에 입력. 입력기는 내내 주음 상태(오른쪽 위 「注」).</sub>

![번역 출력 데모: 중국어로 말하면 커서 위치에 영어, 이어서 일본어가 입력됨](docs/demo-translate.gif)

<sub>v1.3.0 번역 출력 (예시 애니메이션. 번역문은 실제로 Groq에 보내 얻은 결과): 같은 중국어 구술이 메뉴 "翻譯輸出"(번역 출력) 설정에 따라 영어나 일본어로 입력됩니다. "呃", "那個" 같은 군말은 먼저 정리됩니다.</sub>

[![tests](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml/badge.svg)](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

macOS ✅ · Linux (GNOME / IBus) ✅ · Windows ✅ · 무료 Groq API · 완전 오프라인 모드 · GPL-3.0
*Powered by OpenAI Whisper & Groq (비공식 프로젝트)*

> **현재 지원 언어:** 문장 다듬기와 출력은 **대만 중국어(번체)에 맞춰 조정**되어 있어, 한국어로 말해도 지금은 번체 중국어용 처리가 적용됩니다. v1.3.0부터는 「번역 출력」으로 중국어로 말하고 영어·일본어·한국어로 입력할 수 있습니다. v1.4.1부터는 **영어로 말하기**도 지원하며, 메뉴는 시스템 언어를 따릅니다(중국어가 아닌 시스템에서는 영어로 표시). 한국어로 말하기와 간체 중국어 출력은 로드맵에 있습니다. 아래에서 설명하는 "운영체제 입력기를 통한 입력" 방식 자체는 언어와 무관하므로, 한국어 지원에 함께해 주실 분을 환영합니다.


---

## 왜 만들었나요?

대부분의 오픈 소스 음성 입력 도구는 영어 키보드 환경을 기준으로 만들어져, "클립보드에 쓰고 `Ctrl+V` / `Cmd+V`를 가상으로 누르는" 방식으로 입력합니다. 하지만 **주음, 병음, 일본어 가나, 한글** 등 입력기를 늘 켜 두는 환경에서는 가상 키 입력이 입력기의 조합 상태와 충돌하거나, 브라우저·VS Code·Electron 대화 상자에 붙여 넣기가 되지 않는 경우가 많습니다.

**NoHandsIME는 운영체제의 기본 입력기 경로를 사용합니다:**

1. **단축키를 한 번 눌러 말하고, 다시 눌러 끝냅니다.**
2. **빠른 클라우드 인식 + 문장 다듬기** (Groq Whisper `large-v3`와 Qwen. 네트워크가 끊기면 로컬 오프라인 모델로 자동 전환. 사용자 단어장과 동음이의어 교정 지원).
3. **운영체제 표준 입력기 프레임워크(Linux `IBus`, macOS `Input Method Kit`, Windows `TSF`)를 통해 커서 위치에 바로 입력**하고, 몇 밀리초 안에 원래 쓰던 입력기로 자동 복귀합니다. 클립보드를 더럽히지 않고, 비밀번호 칸에 잘못 입력하지도 않습니다.
4. **번역 출력 (v1.3.0)**: 메뉴의 "Translate output"(중국어 화면에서는 "翻譯輸出")에서 영어·일본어·한국어를 고르고 중국어로 말하면 커서 위치에 번역문이 바로 입력됩니다 (번역에 실패하면 중국어 그대로 보내고 알려 줍니다).
5. **영어로 말하기, 영어 화면 (v1.4.1)**: 메뉴의 "Spoken language"(말하는 언어)를 영어로 바꾸면 영어로 바로 말할 수 있습니다 (중국어로 바뀌지 않고, 반각 문장 부호, 문장 끝에 자동으로 공백). 메뉴, 알림, 설정 화면, Windows 설치 프로그램은 시스템 언어를 따라 중국어 시스템에서는 중국어, 그 밖에는 영어로 표시됩니다.

---

## 플랫폼별 현황과 기여 요청 (Roadmap & Help Wanted)

작가가 매일 쓰는 도구를 오픈 소스로 공유하고 있습니다. 플랫폼마다 완성도가 달라 있는 그대로 적었습니다. **이 분야를 잘 아는 분들의 풀 리퀘스트를 환영합니다.**

| 플랫폼 | 음성 인식 | AI 다듬기 | 입력 경로 | 현황 / 도움 요청 (Help Wanted) | 문서 |
|---|---|---|---|---|---|
| **macOS** (Apple Silicon, 14 이상) | Groq Whisper `large-v3` (오프라인 시 로컬 `mlx-whisper`) | Groq Qwen (DeepSeek / 규칙만 선택 가능) | ✅ **Input Method Kit (`WhisperTyperIM`)** 로 포커스를 뺏지 않고 바로 입력, Apple 기본 앱은 스마트 붙여넣기 | **일상 사용 가능.** 할 일: Intel Mac 지원, 단독 설치 파일 | [mac/README.md](mac/README.md) |
| **Linux** (Ubuntu / Zorin, GNOME Wayland) | Groq Whisper `large-v3` (오프라인 시 로컬 `faster-whisper`) | Groq Qwen (DeepSeek / 규칙만 선택 가능) | ✅ **IBus 엔진**으로 바로 입력 (대체 경로: AT-SPI + 붙여넣기) | **일상 사용 가능.** 🙌 *Help Wanted*: KDE Plasma와 `fcitx5` 지원 | [linux/README.md](linux/README.md) |
| **Windows** (10 / 11) | Groq Whisper `large-v3` (오프라인 시 로컬 `faster-whisper`, NVIDIA CUDA / CPU) | Groq Qwen (DeepSeek / 규칙만 선택 가능) | ✅ **TSF (Text Services Framework) 텍스트 서비스**로 직접 입력, 평소 입력기와 함께 동작해 전환 불필요 (v1.4.1부터; 입력할 수 없으면 클립보드 + 알림) | **사용 가능.** 🙌 *Help Wanted*: 32비트 앱, 관리자 권한으로 실행 중인 앱 | [windows/README.md](windows/README.md) |

플랫폼별 문서는 현재 번체 중국어로만 제공됩니다.

### 앞으로의 방향 (참여 환영)
- **🌏 아시아 언어 강화**: 번체·간체 중국어, 일본어, 한국어 등의 문장 부호 습관, 고유 명사 사전, 입력기 전환 호환성 개선.
- **🔄 말한 언어와 다른 언어로 입력**: ✅ **v1.3.0에서 출시** (중국어 → 영어 / 일본어 / 한국어, 세 플랫폼 모두). 다음 과제: 언어 추가, 사용자 단어장 용어의 번역 방식.
- **📦 원클릭 설치**: 세 플랫폼의 빌드된 릴리스와 첫 실행 설정 안내.

> **이름에 대해**: 이 프로젝트의 원래 이름은 WhisperTyper이며, 2026년 12월부터 NoHandsIME로 이름을 바꿨습니다. 프로그램 내부 이름(Mac 앱과 입력기 `WhisperTyper` / `WhisperTyperIM`, 설정 폴더 `~/.config/whispertyper`, Linux 서비스 `voicetyper`)은 기존 사용자가 다시 설정하지 않도록 당분간 그대로 둡니다. 이후 버전에서 통일할 예정입니다.

> **유지 관리**: 작가가 본업 틈틈이 직접 쓰려고 만들어 공유하는 도구입니다. Fork하거나 AI 코딩 어시스턴트로 자신의 환경에 맞게 고쳐 쓰는 것을 환영합니다. 이슈와 기능 요청은 시간이 날 때 확인하며, 빠른 답변은 보장하지 못합니다.

---

## 개인정보와 API 키

- **중간 서버 없음**: 사용자마다 자신의 컴퓨터에서 무료 [Groq API 키](https://console.groq.com/)를 설정합니다. 음성과 텍스트는 컴퓨터에서 **Groq 공식 API로 직접 전송**되며, **작가의 서버를 거치지 않습니다**.
- **완전 오프라인 모드**: 메뉴의 「服務與金鑰…」(서비스와 키)에서 음성 인식을 「本機」(로컬)로 바꾸고 클라우드 AI 다듬기를 끄면, 녹음과 텍스트가 모두 컴퓨터 안에서만 처리됩니다.
- 키는 같은 창에서 입력합니다 (입력 중에는 점으로만 표시, 저장할 때 온라인으로 검증, 사용 중 키가 무효가 되면 알림). 키는 컴퓨터에만 저장되며(권한 `600`, 또는 시스템 키체인 / Windows 자격 증명 관리자), 프로젝트나 로그 파일에는 절대 기록되지 않습니다.
- 사람 목소리가 없는 녹음은 인식 서버로 보내지 않습니다. 무음에 대해 클라우드 인식이 자막 같은 가짜 문장을 만들어 내는 것을 막고, 사용량도 아낍니다.

---

## 시작하기와 문서

- **일반 사용자 설치 안내**: **[그림 설명서](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%EC%82%AC%EC%9A%A9%EC%84%A4%EB%AA%85%EC%84%9C.html)** ([PDF](docs/manual/NoHandsIME-사용설명서.pdf))를 보세요. AI 어시스턴트에게 그대로 붙여 넣으면 되는 설치 안내가 들어 있습니다 (영어·중국어·일본어판도 있습니다).
- **개발자·아키텍처 문서** (번체 중국어):
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): 디렉터리 구조, 공통 모듈, 플랫폼별 구조
  - [docs/PLATFORMS.md](docs/PLATFORMS.md): Linux `IBus`와 macOS `Input Method Kit` 입력 방식 비교
  - [shared/RULES.md](shared/RULES.md): 세 플랫폼 공통 동작 규칙과 비밀번호 칸 보호 원칙

---

## 감사의 말

이 프로젝트는 많은 오픈 소스 덕분에 만들어졌습니다. 음성 인식은 OpenAI의 [Whisper](https://github.com/openai/whisper) 모델(클라우드는 [Groq](https://groq.com/), 로컬은 [mlx-whisper](https://github.com/ml-explore/mlx-examples) / [faster-whisper](https://github.com/SYSTRAN/faster-whisper)), 문장 다듬기는 Qwen, 음성 감지는 [Silero VAD](https://github.com/snakers4/silero-vad), 번체·간체 변환은 [OpenCC](https://github.com/BYVoid/OpenCC)를 사용합니다. 입력 방식은 [openless](https://github.com/Open-Less/openless), [voice-input](https://github.com/wenck/voice-input), [openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux)의 공개된 설계를 참고했습니다(코드는 복사하지 않았습니다). 전체 목록과 각 라이선스는 **[CREDITS.md](CREDITS.md)** 에 있습니다. 이 프로젝트는 OpenAI, Groq 등 어떤 회사와도 관련이 없습니다.

---

## 작가와 라이선스

- **작가**: BJ Chen
- **라이선스**: **GNU GPL v3**로 공개합니다([LICENSE](LICENSE) 참고). 제7조에 따른 작가 표시 추가 조항이 있습니다([ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md) 참고). 자유롭게 사용·연구·수정·공유할 수 있으며, 수정하거나 재배포할 때는 프로그램의 "정보" 화면과 문서에 있는 원작자 이름과 웹사이트 링크를 남겨 주세요.
