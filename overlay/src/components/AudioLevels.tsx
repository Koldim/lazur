interface Props {
  you: number;
  them: number;
  active: boolean;
  compact?: boolean;
}

export function AudioLevels({ you, them, active, compact = false }: Props) {
  if (!active) return null;

  return (
    <div className={`audio-levels ${compact ? "compact" : ""}`}>
      <LevelBar label="Я" level={you} tone="you" />
      <LevelBar label="Собеседник" level={them} tone="them" />
    </div>
  );
}

function LevelBar({
  label,
  level,
  tone,
}: {
  label: string;
  level: number;
  tone: "you" | "them";
}) {
  const pct = Math.round(Math.min(1, Math.max(0, level)) * 100);

  return (
    <div className={`audio-level audio-level-${tone}`} title={`${label}: ${pct}%`}>
      <span className="audio-level-label">{label}</span>
      <div className="audio-level-track">
        <div className="audio-level-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
