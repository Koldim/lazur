import { useEffect, useRef, useState } from "react";
import type { TranscriptItem } from "../types";

import { CodeBlock } from "./CodeBlock";

interface Props {
  items: TranscriptItem[];
}

const VISIBLE_COUNT = 8;

export function Transcript({ items }: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);

  const hiddenCount = items.length > VISIBLE_COUNT && !expanded ? items.length - VISIBLE_COUNT : 0;
  const visibleItems = hiddenCount > 0 ? items.slice(-VISIBLE_COUNT) : items;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [items, expanded]);

  if (items.length === 0) {
    return (
      <div className="empty-state">
        <div className="empty-icon">🎙</div>
        <p>Нажми «Слушать» и начни говорить</p>
        <p className="empty-hint">⌘⇧S — выделить область с кодом</p>
      </div>
    );
  }

  return (
    <div className="transcript-list">
      {hiddenCount > 0 && (
        <button type="button" className="transcript-expand" onClick={() => setExpanded(true)}>
          ↑ ещё {hiddenCount} {hiddenCount === 1 ? "реплика" : hiddenCount < 5 ? "реплики" : "реплик"}
        </button>
      )}
      {expanded && items.length > VISIBLE_COUNT && (
        <button type="button" className="transcript-expand" onClick={() => setExpanded(false)}>
          Свернуть
        </button>
      )}
      {(expanded ? items : visibleItems).map((item) => (
        <div key={item.id} className={`bubble ${item.speaker}`}>
          <div className="bubble-header">
            <span className="bubble-label">{item.label}</span>
            {item.sttMs && <span className="bubble-meta">{item.sttMs}ms</span>}
          </div>
          {item.contentKind === "code" ? (
            <CodeBlock code={item.text} language={item.language} className="bubble-code" />
          ) : (
            <div className="bubble-text">{item.text}</div>
          )}
        </div>
      ))}
      <div ref={bottomRef} />
    </div>
  );
}
