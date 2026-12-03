import { useRef } from "react";
import { MarkdownContent } from "./MarkdownContent";
import type { ResponseHistoryItem } from "../types";

interface Props {
  items: ResponseHistoryItem[];
  index: number;
  isGenerating: boolean;
  onNavigate: (index: number) => void;
}

const SWIPE_THRESHOLD = 48;

export function ResponseCarousel({ items, index, isGenerating, onNavigate }: Props) {
  const touchStart = useRef<{ x: number; y: number } | null>(null);

  if (items.length === 0 && !isGenerating) {
    return (
      <div className="empty-state small">
        <div className="empty-icon">✦</div>
        <p>Нажми «Ответ», чтобы получить подсказку по обсуждению</p>
      </div>
    );
  }

  const canPrev = index > 0;
  const canNext = index < items.length - 1;

  const handleTouchStart = (e: React.TouchEvent) => {
    const t = e.touches[0];
    touchStart.current = { x: t.clientX, y: t.clientY };
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    const start = touchStart.current;
    touchStart.current = null;
    if (!start || isGenerating) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - start.x;
    const dy = t.clientY - start.y;
    if (Math.abs(dx) < SWIPE_THRESHOLD || Math.abs(dx) < Math.abs(dy)) return;
    if (dx < 0 && canNext) onNavigate(index + 1);
    else if (dx > 0 && canPrev) onNavigate(index - 1);
  };

  const offsets = [-1, 0, 1] as const;

  return (
    <div
      className="response-carousel"
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
    >
      <div className="response-carousel-stage">
        {offsets.map((offset) => {
          const i = index + offset;
          if (i < 0 || i >= items.length) return null;
          const item = items[i];
          const isActive = offset === 0;
          const side = offset < 0 ? "prev" : offset > 0 ? "next" : "active";

          return (
            <article
              key={`${item.id}-${i}`}
              className={`response-carousel-card ${side}${item.reused && isActive ? " reused" : ""}`}
              onClick={() => {
                if (!isActive && !isGenerating) onNavigate(i);
              }}
              aria-hidden={!isActive}
            >
              <div className="response-carousel-card-inner">
                {item.question && (
                  <div className="response-carousel-question" title={item.question}>
                    <div className="response-carousel-question-head">
                      {item.questionLabel && (
                        <span className="response-carousel-source">{item.questionLabel}</span>
                      )}
                      {item.reused && isActive && (
                        <span className="response-carousel-badge">из истории</span>
                      )}
                    </div>
                    {item.reused && isActive && item.matchedQuestion && item.matchedQuestion !== item.question && (
                      <div className="response-carousel-matched" title={item.matchedQuestion}>
                        было: {item.matchedQuestion}
                      </div>
                    )}
                    <div className="response-carousel-question-text">{item.question}</div>
                  </div>
                )}
                <div className="response-text">
                  <MarkdownContent text={item.text} />
                  {isActive && item.streaming && <span className="cursor">▌</span>}
                </div>
                {isActive && !item.streaming && item.elapsedMs > 0 && (
                  <div className="response-footer">{item.elapsedMs} ms</div>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
