import { getCurrentWindow } from "@tauri-apps/api/window";

interface Props {
  sessionActive: boolean;
  connected: boolean;
  status: string;
}

export function Header({ sessionActive, connected, status }: Props) {
  const appWindow = getCurrentWindow();

  return (
    <div className="header" data-tauri-drag-region>
      <div className="header-left">
        <div className="logo-mark">L</div>
        <div className="logo-text">
          <span className="logo-name">LAZUR</span>
          <span className="logo-mode">Созвон</span>
        </div>
        {sessionActive && <span className="rec-badge">LIVE</span>}
      </div>
      <div className="header-right">
        <div className="status-pill">
          <span className={`status-dot ${connected ? "on" : "off"}`} />
          <span className="status-label">{status}</span>
        </div>
        <button className="win-btn" onClick={() => appWindow.minimize()} title="Свернуть">
          ─
        </button>
        <button className="win-btn close" onClick={() => appWindow.hide()} title="Скрыть">
          ×
        </button>
      </div>
    </div>
  );
}
