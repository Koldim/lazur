import { useCallback, useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { RegionCaptureOverlay } from "./components/RegionCaptureOverlay";
import type { SelectionRect } from "./types";

interface RegionCaptureContext {
  origin_x: number;
  origin_y: number;
  origin_px_x: number;
  origin_px_y: number;
  scale: number;
  width: number;
  height: number;
}

export function CaptureApp() {
  const [ctx, setCtx] = useState<RegionCaptureContext | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onCancel = useCallback(async () => {
    try {
      await invoke("cancel_capture");
    } catch {
      // ignore
    }
    setCtx(null);
    setError(null);
  }, []);

  useEffect(() => {
    const unsubs: Array<() => void> = [];

    listen<RegionCaptureContext>("capture-region-ready", (ev) => {
      setError(null);
      setCtx(ev.payload);
    }).then((u) => unsubs.push(u));

    listen("capture-region-reset", () => {
      setCtx(null);
      setError(null);
    }).then((u) => unsubs.push(u));

    return () => {
      unsubs.forEach((u) => u());
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") void onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);

  const onComplete = useCallback(
    async (rect: SelectionRect) => {
      if (!ctx) {
        await onCancel();
        return;
      }

      try {
        const payload = {
          // Send global logical points; Rust passes them to screencapture -R.
          x: Math.round(ctx.origin_x + rect.x),
          y: Math.round(ctx.origin_y + rect.y),
          width: Math.round(rect.width),
          height: Math.round(rect.height),
        };
        await invoke("process_capture_rect", { rect: payload });
      } catch (e) {
        console.error("capture failed", e);
        const msg = String(e);
        setError(msg.includes("rect") ? "Ошибка захвата — попробуй ещё раз" : msg);
      }
    },
    [ctx, onCancel],
  );

  if (error) {
    return (
      <div className="region-capture-overlay" onClick={() => void onCancel()}>
        <div className="region-capture-hint">
          {error}
          <br />
          Esc или клик — закрыть
        </div>
      </div>
    );
  }

  if (!ctx) {
    return (
      <div className="region-capture-overlay" onClick={() => void onCancel()}>
        <div className="region-capture-hint">Выделите область · Esc — отмена</div>
      </div>
    );
  }

  return <RegionCaptureOverlay onComplete={onComplete} onCancel={onCancel} />;
}
