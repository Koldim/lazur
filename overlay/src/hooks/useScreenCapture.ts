import { useCallback, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import {
  currentMonitor,
  getCurrentWindow,
  PhysicalPosition,
  PhysicalSize,
  primaryMonitor,
} from "@tauri-apps/api/window";

export interface SelectionRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

interface Options {
  connected: boolean;
  send: (event: string, data?: Record<string, unknown>) => boolean;
  setStatus: (status: string) => void;
  sessionActive: boolean;
  onExpand: () => void;
}

export function useScreenCapture({
  connected,
  send,
  setStatus,
  sessionActive,
  onExpand,
}: Options) {
  const [active, setActive] = useState(false);
  const savedLayout = useRef<{ x: number; y: number; width: number; height: number } | null>(
    null,
  );

  const restoreWindow = useCallback(async () => {
    try {
      const win = getCurrentWindow();
      const saved = savedLayout.current;
      if (saved) {
        await win.setSize(new PhysicalSize(saved.width, saved.height));
        await win.setPosition(new PhysicalPosition(saved.x, saved.y));
      }
    } catch {
      // not in Tauri
    }
    savedLayout.current = null;
    setActive(false);
  }, []);

  const startCapture = useCallback(async () => {
    if (!connected) {
      setStatus("Нет связи с сервером");
      return;
    }

    try {
      onExpand();
      const win = getCurrentWindow();
      const pos = await win.outerPosition();
      const size = await win.outerSize();
      savedLayout.current = { x: pos.x, y: pos.y, width: size.width, height: size.height };

      const monitor = (await currentMonitor()) ?? (await primaryMonitor());
      if (monitor) {
        await win.setPosition(new PhysicalPosition(monitor.position.x, monitor.position.y));
        await win.setSize(new PhysicalSize(monitor.size.width, monitor.size.height));
      }

      setStatus("Выделите область мышью");
      setActive(true);
    } catch {
      setStatus("Захват недоступен");
      await restoreWindow();
    }
  }, [connected, onExpand, restoreWindow, setStatus]);

  const completeCapture = useCallback(
    async (rect: SelectionRect) => {
      setActive(false);
      try {
        const win = getCurrentWindow();
        const monitor = (await currentMonitor()) ?? (await primaryMonitor());
        const scale = await win.scaleFactor();

        if (!monitor || rect.width < 4 || rect.height < 4) {
          setStatus(sessionActive ? "Слушаю" : "Готов");
          await restoreWindow();
          return;
        }

        const payload = {
          x: monitor.position.x + Math.round(rect.x * scale),
          y: monitor.position.y + Math.round(rect.y * scale),
          width: Math.round(rect.width * scale),
          height: Math.round(rect.height * scale),
        };

        setStatus("OCR экрана...");
        const imagePath = await invoke<string>("capture_screen_rect", { rect: payload });

        await restoreWindow();

        if (!send("capture_screen", { image_path: imagePath })) {
          setStatus("Нет связи с сервером");
        }
      } catch (e) {
        await restoreWindow();
        const msg = String(e);
        if (msg.includes("permission")) {
          setStatus("Экран: дай разрешение LAZUR → Запись экрана");
        } else if (msg.includes("cancelled") || msg.includes("too small")) {
          setStatus(sessionActive ? "Слушаю" : "Готов");
        } else if (msg.includes("empty") || msg.includes("failed")) {
          setStatus("Экран пустой или нет доступа");
        } else {
          setStatus(`Экран: ${msg}`);
        }
      }
    },
    [restoreWindow, send, sessionActive, setStatus],
  );

  const cancelCapture = useCallback(async () => {
    setStatus(sessionActive ? "Слушаю" : "Готов");
    await restoreWindow();
  }, [restoreWindow, sessionActive, setStatus]);

  return {
    regionCaptureActive: active,
    startCapture,
    completeCapture,
    cancelCapture,
  };
}
