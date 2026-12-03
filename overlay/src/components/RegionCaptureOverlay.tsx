import { useEffect, useRef, useState } from "react";
import type { SelectionRect } from "../types";

interface Props {
  onComplete: (rect: SelectionRect) => void;
  onCancel: () => void;
}

export function RegionCaptureOverlay({ onComplete, onCancel }: Props) {
  const [start, setStart] = useState<{ x: number; y: number } | null>(null);
  const [current, setCurrent] = useState<{ x: number; y: number } | null>(null);
  const dragging = useRef(false);
  const startRef = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);

  const rect = start && current ? normalize(start, current) : null;

  const finish = (endX: number, endY: number) => {
    const origin = startRef.current;
    dragging.current = false;
    setStart(null);
    setCurrent(null);
    startRef.current = null;

    if (!origin) {
      onCancel();
      return;
    }

    const r = normalize(origin, { x: endX, y: endY });
    if (r.width >= 4 && r.height >= 4) {
      onComplete(r);
    } else {
      onCancel();
    }
  };

  return (
    <div
      className="region-capture-overlay"
      onMouseDown={(e) => {
        dragging.current = true;
        const p = { x: e.clientX, y: e.clientY };
        startRef.current = p;
        setStart(p);
        setCurrent(p);
      }}
      onMouseMove={(e) => {
        if (!dragging.current) return;
        setCurrent({ x: e.clientX, y: e.clientY });
      }}
      onMouseUp={(e) => {
        if (!dragging.current) return;
        finish(e.clientX, e.clientY);
      }}
    >
      <div className="region-capture-hint">Выделите область · Esc — отмена</div>
      {rect && (
        <div
          className="region-capture-box"
          style={{
            left: rect.x,
            top: rect.y,
            width: rect.width,
            height: rect.height,
          }}
        />
      )}
    </div>
  );
}

function normalize(a: { x: number; y: number }, b: { x: number; y: number }): SelectionRect {
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    width: Math.abs(b.x - a.x),
    height: Math.abs(b.y - a.y),
  };
}
