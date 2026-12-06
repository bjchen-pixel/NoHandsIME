"""Optional real-model check using generated speech, never microphone audio.

Run from project root: venv/bin/python tests/real_model_smoke.py path/to/16k.wav
Loads a separate ASR instance without restarting the running app/service.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from whisper_server import WhisperEngine


def main():
    engine = WhisperEngine()
    engine.warmup()
    if not engine.warmed:
        raise RuntimeError(engine.warmup_error)
    results = []
    for mode in ["clean", "ai", "raw", "clean"]:
        result = engine.transcribe_file(sys.argv[1], mode=mode, request_id=f"synthetic-{len(results)}")
        assert result["raw_text"].strip(), f"Empty ASR output: {mode}"
        assert result["text"].strip(), f"Empty processed output: {mode}"
        assert result["mode"] == mode
        results.append(result)
    print(json.dumps({"input": "macOS generated speech, not microphone", "results": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
