# NoHandsIME

[繁體中文](README.md) · [English](README.en.md) · [简体中文](README.zh-CN.md) · **日本語** · [한국어](README.ko.md)

> [!IMPORTANT]
> 👉 **はじめての方・プログラミングをしない方はここから → [かんたんインストールガイド（図解マニュアル）](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E5%8F%96%E6%89%B1%E8%AA%AC%E6%98%8E%E6%9B%B8.html)**
>
> 下のコードを理解する必要はありません。マニュアルに用意された文章を AI アシスタント（Claude、ChatGPT など）に貼り付ければ、手順どおりにインストールしてくれます。[PDF 版](docs/manual/NoHandsIME-取扱説明書.pdf)

**IME を常用する人のための音声入力。話し終えたら、そのまま文字が入ります。**
ホットキーを押して話す → AI が読みやすい文章に整える → OS の入力メソッド経由でカーソル位置に直接確定入力。
Chrome、VS Code、Electron アプリにも入力でき、クリップボードを書き換えず、IME ともぶつかりません。

![NoHandsIME のデモ：言い間違いを含む口述が約 1 秒で整えられ、カーソル位置に入力される。IME は注音のまま](docs/demo.gif)

<sub>実際の口述（中国語）：「えーと、明日の午後 3 時、あ、違う、4 時半にお客さんと打ち合わせ、資料を持っていくのを忘れずに」→ フィラーを削除し、言い直した後の内容だけを残し、句読点を補って約 1 秒で入力。IME はずっと注音のまま（右上の「注」）。</sub>

![翻訳出力のデモ：中国語で話すとカーソル位置に英語、続いて日本語が入る](docs/demo-translate.gif)

<sub>v1.3.0 の翻訳出力（イメージ動画。訳文は実際に Groq に送って得た結果）：同じ中国語の口述が、メニュー「翻譯輸出」の設定に応じて英語や日本語で入力されます。「呃」「那個」のようなつなぎ言葉は先に取り除かれます。</sub>

[![tests](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml/badge.svg)](https://github.com/bjchen-pixel/NoHandsIME/actions/workflows/test.yml) [![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

macOS ✅ · Linux（GNOME / IBus）✅ · Windows ✅ · 無料の Groq API · 完全オフラインモードあり · GPL-3.0
*Powered by OpenAI Whisper & Groq（非公式プロジェクト）*

> **現在の対応言語について：** 文章の整形と出力は**台湾華語（繁体字中国語）向けに調整**されており、日本語で話しても現状は繁体字中国語向けの処理がかかります。v1.3.0 からは「翻訳出力」で、中国語で話して英語・日本語・韓国語で入力できます。v1.4.1 からは**英語での口述**にも対応し、メニューはシステムの言語に従います（中国語以外のシステムでは英語表示）。日本語での口述や簡体字中国語の出力はロードマップにあります。以下で説明する「OS の入力メソッド経由で確定入力する仕組み」自体は言語に依存しないので、日本語への対応にご協力いただける方を歓迎します。


---

## なぜ作ったのか

多くのオープンソース音声入力ツールは英語キーボード環境を前提に作られており、「クリップボードに書き込んで `Ctrl+V` / `Cmd+V` を擬似的に押す」方式で入力します。しかし、**注音・ピンイン・日本語かな・韓国語ハングル**などの IME を常に使っている環境では、擬似キー入力が IME の変換状態と衝突したり、ブラウザや VS Code、Electron のダイアログに貼り付けられなかったりします。

**NoHandsIME は OS ネイティブの入力メソッド経路を使います：**

1. **ホットキーを 1 回押して話し始め、もう 1 回押して終了。**
2. **高速なクラウド認識＋文章整形**（Groq Whisper `large-v3` と Qwen による整形。ネットワークが切れたらローカルのオフラインモデルに自動で切り替え。ユーザー辞書と同音異字の修正に対応）。
3. **OS 標準の入力メソッドフレームワーク（Linux の `IBus`、macOS の `Input Method Kit`、Windows の `TSF`）を通じてカーソル位置に直接確定入力**し、数ミリ秒以内に元の入力メソッドへ自動で戻します。クリップボードを汚さず、パスワード欄に誤入力することもありません。
4. **翻訳出力（v1.3.0）**：メニューの「Translate output」（中国語画面では「翻譯輸出」）で英語・日本語・韓国語を選び、中国語で話すと、カーソル位置に訳文が直接入ります（翻訳に失敗したときは中国語のまま送り、通知します）。
5. **英語で口述、英語の画面（v1.4.1）**：メニューの「Spoken language」（話す言語）を English にすると、英語でそのまま口述できます（中国語に変換されず、半角の句読点、文末に自動でスペース）。メニュー、通知、設定画面、インストーラーはシステムの言語に従い、中国語のシステムでは中国語、それ以外では英語で表示されます。

---

## プラットフォームごとの状況と協力のお願い（Roadmap & Help Wanted）

作者が日常的に使っているツールをオープンソースで公開しています。プラットフォームごとに完成度が異なるため、正直に記載します。**この分野に詳しい方からのプルリクエストを大歓迎します。**

| プラットフォーム | 音声認識 | AI 整形 | 文字の入力経路 | 状況／募集中の作業（Help Wanted） | 説明 |
|---|---|---|---|---|---|
| **macOS**（Apple Silicon、14 以降） | Groq Whisper `large-v3`（オフライン時はローカルの `mlx-whisper`） | Groq Qwen（DeepSeek／ルールのみも選択可） | ✅ **Input Method Kit（`WhisperTyperIM`）** でフォーカスを奪わず直接入力。Apple 純正アプリはスマートペースト | **常用可能**。今後：Intel Mac 対応、単体インストーラー | [mac/README.md](mac/README.md) |
| **Linux**（Ubuntu / Zorin、GNOME Wayland） | Groq Whisper `large-v3`（オフライン時はローカルの `faster-whisper`） | Groq Qwen（DeepSeek／ルールのみも選択可） | ✅ **IBus エンジン**で直接入力（代替経路：AT-SPI＋貼り付け） | **常用可能**。🙌 *Help Wanted*：KDE Plasma と `fcitx5` への対応 | [linux/README.md](linux/README.md) |
| **Windows**（10 / 11） | Groq Whisper `large-v3`（オフライン時はローカルの `faster-whisper`、NVIDIA CUDA / CPU） | Groq Qwen（DeepSeek／ルールのみも選択可） | ✅ **TSF（Text Services Framework）テキストサービス**で直接入力、普段の IME と併用で切り替え不要（v1.4.1 から。入力できない場合はクリップボード＋通知） | **利用可能**。🙌 *Help Wanted*：32 ビットアプリ、管理者として実行中のアプリ | [windows/README.md](windows/README.md) |

各プラットフォームの説明文書は現在、繁体字中国語のみです。

### 今後の方向性（参加歓迎）
- **🌏 アジア言語の強化**：繁体字・簡体字中国語、日本語、韓国語などの句読点の習慣、固有名詞辞書、IME 切り替えの互換性を改善。
- **🔄 話した言語と別の言語で入力**：✅ **v1.3.0 で実装済み**（中国語 → 英語／日本語／韓国語、3 プラットフォーム対応）。次の課題：対応言語の追加、ユーザー辞書の語の訳し方。
- **📦 ワンステップのインストール**：3 プラットフォームのビルド済みリリースと初回設定ガイド。

> **名前について**：本プロジェクトの旧名は WhisperTyper で、2026 年 12 月から NoHandsIME に改名しました。プログラム内部の名前（Mac アプリと入力メソッドの `WhisperTyper`／`WhisperTyperIM`、設定フォルダ `~/.config/whispertyper`、Linux サービス `voicetyper`）は、既存ユーザーが再設定しなくて済むよう当面そのままにしています。今後のバージョンで統一します。

> **メンテナンスについて**：作者が仕事の合間に自分用に作って公開しているツールです。Fork や、AI コーディングアシスタントを使った自分の環境向けの改造を歓迎します。Issue や機能要望は時間のあるときに確認しますが、すぐに返信できるとは限りません。

---

## プライバシーと API キー

- **中継サーバーなし**：各ユーザーが自分のパソコンで無料の [Groq API キー](https://console.groq.com/)を設定します。音声とテキストはパソコンから **Groq の公式 API へ直接送られ**、**作者のサーバーを経由することは一切ありません**。
- **完全オフラインモード**：メニューの「服務與金鑰…」（サービスとキー）で音声認識を「本機」（ローカル）にし、クラウドの AI 整形をオフにすれば、録音もテキストもすべてパソコン内で処理されます。
- キーは同じウィンドウで入力します（入力中は黒丸表示、保存時にオンラインで検証。使用中に無効になると通知）。保存先はパソコン内のみ（権限 `600`、またはシステムのキーチェーン／Windows 資格情報マネージャー）で、プロジェクトやログには一切書き込みません。
- 人の声が入っていない録音は認識に送りません。無音に対してクラウド認識が字幕のような幻の文章を出すのを防ぎ、利用枠も節約します。

---

## はじめ方とドキュメント

- **一般ユーザー向けインストール手順**：**[図解ユーザーマニュアル](https://bjchen-pixel.github.io/NoHandsIME/manual/NoHandsIME-%E5%8F%96%E6%89%B1%E8%AA%AC%E6%98%8E%E6%9B%B8.html)**（[PDF 版](docs/manual/NoHandsIME-取扱説明書.pdf)）をご覧ください。AI アシスタントにそのまま貼り付けられるインストール手順付きです（英語・中国語・韓国語版もあります）。
- **開発者・アーキテクチャ文書**（繁体字中国語）：
  - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：ディレクトリ構成、共通モジュール、各プラットフォームの構造
  - [docs/PLATFORMS.md](docs/PLATFORMS.md)：Linux `IBus` と macOS `Input Method Kit` による入力方式の比較
  - [shared/RULES.md](shared/RULES.md)：3 プラットフォーム共通の動作ルールとパスワード欄の保護方針

---

## 謝辞

本プロジェクトは多くのオープンソースに支えられています。音声認識には OpenAI の [Whisper](https://github.com/openai/whisper) モデル（クラウドは [Groq](https://groq.com/) 経由、ローカルは [mlx-whisper](https://github.com/ml-explore/mlx-examples)／[faster-whisper](https://github.com/SYSTRAN/faster-whisper)）、文章整形には Qwen、音声検出には [Silero VAD](https://github.com/snakers4/silero-vad)、繁体字・簡体字変換には [OpenCC](https://github.com/BYVoid/OpenCC) を使っています。入力方式は [openless](https://github.com/Open-Less/openless)、[voice-input](https://github.com/wenck/voice-input)、[openVoiceInput_linux](https://github.com/SidUParis/openVoiceInput_linux) の公開された設計を参考にしています（コードの複製はしていません）。一覧と各ライセンスは **[CREDITS.md](CREDITS.md)** にあります。本プロジェクトは OpenAI、Groq などの企業とは関係ありません。

---

## 作者とライセンス

- **作者**：BJ Chen
- **ライセンス**：**GNU GPL v3** で公開しています（[LICENSE](LICENSE) 参照）。第 7 条に基づく作者表示の追加条項があります（[ADDITIONAL-TERMS.md](ADDITIONAL-TERMS.md) 参照）。自由に使用・研究・改変・共有できます。改変や再配布の際は、プログラムの「バージョン情報」と説明文書にある原作者名とウェブサイトのリンクを残してください。
