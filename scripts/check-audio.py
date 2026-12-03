#!/usr/bin/env python3
"""Check LAZUR audio routing: devices + BlackHole signal level."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import sounddevice as sd

from core.audio.capture import find_device, list_input_devices, stereo_to_mono, SYSTEM_HINTS, MIC_HINTS
from core.config import settings


def main() -> int:
    print("═══ LAZUR Audio Check ═══\n")
    print(f"system_source: {settings.system_source}\n")

    if settings.system_source == "tap":
        print("Режим Core Audio Tap — BlackHole не нужен.")
        print("Запусти LAZUR.app, нажми «Слушать», разреши «Запись системного звука».")
        print("Проверка уровня «Собеседник» — в UI LAZUR во время звонка.\n")
        return 0

    print("Режим BlackHole (legacy)\n")

    print("Входные устройства:")
    for d in list_input_devices():
        print(f"  [{d.index}] {d.name} ({d.channels} ch)")

    system = find_device(SYSTEM_HINTS, settings.system_device)
    mic = find_device(MIC_HINTS, settings.mic_device)

    print("\nАвтовыбор LAZUR:")
    print(f"  Собеседник (them): {system.name if system else 'НЕ НАЙДЕН'}")
    print(f"  Я (you):           {mic.name if mic else 'НЕ НАЙДЕН'}")

    if not system:
        print("\n❌ BlackHole не найден.")
        print("   Установи: brew install --cask blackhole-2ch")
        print("   После установки может понадобиться перезагрузка.")
        return 1

    print(f"\nСлушаю {system.name} 5 сек — включи звук в Zoom/Meet/YouTube…")
    print("(Вывод macOS должен быть BlackHole 2ch или Multi-Output с BlackHole)\n")

    peaks: list[float] = []
    block = int(settings.sample_rate * 0.05)
    channels = min(2, system.channels) if system.channels > 1 else 1

    def callback(indata, frames, time_info, status) -> None:
        mono = stereo_to_mono(indata)
        boosted = np.clip(mono * settings.system_gain, -1.0, 1.0)
        peaks.append(float(np.abs(boosted).max()))

    with sd.InputStream(
        device=system.index,
        channels=channels,
        samplerate=settings.sample_rate,
        blocksize=block,
        callback=callback,
        dtype="float32",
    ):
        time.sleep(5)

    max_peak = max(peaks) if peaks else 0.0
    avg_peak = float(np.mean(peaks)) if peaks else 0.0
    ui_level = min(1.0, max_peak * 10)

    print(f"  Пик сигнала:     {max_peak:.4f}  (полоска UI ≈ {ui_level:.2f})")
    print(f"  Средний уровень: {avg_peak:.4f}")
    print(f"  system_gain:     {settings.system_gain}")

    if max_peak < 0.001:
        print("\n❌ BlackHole молчит — звук не маршрутизируется.")
        print("\nНастройка (5 минут):")
        print("  1. Открой «Audio MIDI Setup» (Программы → Утилиты)")
        print("  2. Нажми «+» внизу слева → «Создать агрегатное устройство» НЕ нужно для LAZUR")
        print("  3. Нажми «+» → «Создать устройство с несколькими выходами» (Multi-Output):")
        print("     ✓ BlackHole 2ch")
        print("     ✓ твои наушники / MacBook Pro Speakers (чтобы слышать звонок)")
        print("  4. Системные настройки → Звук → Вывод → выбери Multi-Output")
        print("  5. В Zoom / Google Meet / браузере: динамик = BlackHole 2ch")
        print("  6. Запусти этот скрипт снова во время звука в звонке")
        return 2

    if max_peak < 0.01:
        print("\n⚠️  Сигнал очень слабый — LAZUR может не распознать речь.")
        print("   Проверь громкость в звонке и system_gain в config.yaml")
        return 0

    print("\n✓ BlackHole слышит звук — канал «Собеседник» должен работать.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
