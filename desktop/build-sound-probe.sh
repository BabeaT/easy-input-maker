#!/bin/sh
# The firmware's sound code as a program, for test_sound_kit.py.
set -e
cd "$(dirname "$0")"
mkdir -p .venv
S=../features/speaker_assets
g++ -O2 -std=c++17 "$@" -pthread -I$S/include sound_probe.cpp \
  $S/speaker_assets_flash_runner.cpp $S/speaker_assets_store_executor.cpp $S/speaker_assets_runtime.cpp \
  $S/speaker_assets_session.cpp $S/speaker_assets_protocol.cpp $S/sound_asset_reader.cpp \
  $S/sound_asset_crypto.cpp $S/sound_asset_format.cpp $S/sound_asset_store.cpp -o .venv/sound_probe.exe
