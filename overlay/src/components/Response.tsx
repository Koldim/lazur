import { MarkdownContent } from "./MarkdownContent";

interface Props {
  text: string;
  isGenerating: boolean;
  elapsedMs: number | null;
}

export function Response({ text, isGenerating, elapsedMs }: Props) {
  if (!text && !isGenerating) {
    return (
      <div className="empty-state small">
        <div className="empty-icon">✦</div>
        <p>Нажми «Ответ», чтобы получить подсказку по обсуждению</p>
      </div>
    );
  }

  return (
    <div className="response-area">
      <div className="response-text">
        <MarkdownContent text={text} />
        {isGenerating && <span className="cursor">▌</span>}
      </div>
      {elapsedMs !== null && !isGenerating && (
        <div className="response-footer">{elapsedMs} ms</div>
      )}
    </div>
  );
}
