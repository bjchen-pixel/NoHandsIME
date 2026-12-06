#!/bin/bash
echo "Stopping WhisperTyper and Whisper server..."
pkill -x "WhisperTyper" 2>/dev/null || true
pkill -f "whisper_server.py" 2>/dev/null || true
echo "WhisperTyper stopped."
