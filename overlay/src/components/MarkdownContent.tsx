import { CodeBlock } from "./CodeBlock";

type Segment =
  | { type: "text"; content: string }
  | { type: "code"; lang: string; content: string; open: boolean };

function parseSegments(text: string): Segment[] {
  const segments: Segment[] = [];
  const re = /```(\w*)\n([\s\S]*?)```/g;
  let last = 0;
  let match: RegExpExecArray | null;

  while ((match = re.exec(text)) !== null) {
    if (match.index > last) {
      segments.push({ type: "text", content: text.slice(last, match.index) });
    }
    segments.push({
      type: "code",
      lang: match[1] || "",
      content: match[2].replace(/\n$/, ""),
      open: false,
    });
    last = match.index + match[0].length;
  }

  const tail = text.slice(last);
  const openIdx = tail.indexOf("```");
  if (openIdx >= 0) {
    const before = tail.slice(0, openIdx);
    if (before) segments.push({ type: "text", content: before });
    const rest = tail.slice(openIdx + 3);
    const nl = rest.indexOf("\n");
    const lang = nl >= 0 ? rest.slice(0, nl).trim() : "";
    const code = nl >= 0 ? rest.slice(nl + 1) : "";
    segments.push({ type: "code", lang, content: code, open: true });
  } else if (tail) {
    segments.push({ type: "text", content: tail });
  }

  return segments;
}

interface Props {
  text: string;
  className?: string;
}

export function MarkdownContent({ text, className = "" }: Props) {
  const segments = parseSegments(text);

  return (
    <div className={`md-content ${className}`.trim()}>
      {segments.map((seg, i) => {
        if (seg.type === "code") {
          return (
            <CodeBlock
              key={i}
              code={seg.content}
              language={seg.lang || undefined}
              className={seg.open ? "streaming" : ""}
            />
          );
        }
        if (!seg.content.trim()) return null;
        return (
          <p key={i} className="md-text">
            {seg.content.trim()}
          </p>
        );
      })}
    </div>
  );
}
