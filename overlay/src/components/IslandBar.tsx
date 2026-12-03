import { getCurrentWindow } from "@tauri-apps/api/window";
import { AudioLevels } from "./AudioLevels";
import { startWindowDrag } from "../hooks/useIslandWindow";

interface Props {
  expanded: boolean;
  sessionActive: boolean;
  connected: boolean;
  status: string;
  audioLevels: { you: number; them: number };
  profileActive?: boolean;
  onToggle: () => void;
  onStart: () => void;
  onStop: () => void;
  onOpenProfile: () => void;
}

export function IslandBar({
  expanded,
  sessionActive,
  connected,
  status,
  audioLevels,
  profileActive,
  onToggle,
  onStart,
  onStop,
  onOpenProfile,
}: Props) {
  const appWindow = getCurrentWindow();

  return (
    <div
      className={`island-bar ${expanded ? "expanded" : "collapsed"}`}
      onMouseDown={startWindowDrag}
    >
      <div className="island-pill">
        <div className="logo-mark small">L</div>
        <span className="island-title">LAZUR</span>
        {sessionActive && <span className="rec-badge">LIVE</span>}
        <span className={`status-dot ${connected ? "on" : "off"}`} />
        <span className="island-status" title={status}>
          {expanded ? status : shortStatus(status)}
        </span>
        <AudioLevels
          you={audioLevels.you}
          them={audioLevels.them}
          active={sessionActive}
          compact={!expanded}
        />
        <button className="island-chevron" onClick={onToggle} title="Развернуть (⌘⇧E)">
          {expanded ? "▴" : "▾"}
        </button>
        <button
          className={`island-profile-btn ${profileActive ? "active" : ""}`}
          onClick={onOpenProfile}
          title="Профиль (⌘⇧P)"
        >
          ☰
        </button>
      </div>

      <div className="island-quick">
        {!sessionActive ? (
          <button
            className="island-btn"
            onClick={onStart}
            disabled={!connected}
            title="Слушать"
          >
            ●
          </button>
        ) : (
          <button className="island-btn stop" onClick={onStop} title="Стоп">
            ■
          </button>
        )}
        <button
          className="win-btn"
          onClick={() => appWindow.minimize()}
          title="Свернуть"
        >
          ─
        </button>
        <button
          className="win-btn close"
          onClick={() => appWindow.hide()}
          title="Скрыть"
        >
          ×
        </button>
      </div>
    </div>
  );
}

function shortStatus(status: string): string {
  const known: Record<string, string> = {
    "Слушаю": "слушаю",
    "Готов": "готов",
    "Генерация...": "генерация",
    "Подключение...": "подключение",
    "Запуск...": "запуск",
    "Выделите область на экране": "выдели область",
  };
  if (known[status]) return known[status];
  if (status.startsWith("Экран")) return "экран";
  if (status.startsWith("Говорите")) return "говорите";
  if (status.length > 24) return status.slice(0, 22) + "…";
  return status.toLowerCase();
}
