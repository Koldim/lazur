import { useEffect, useRef, useState } from "react";
import { register, unregisterAll } from "@tauri-apps/plugin-global-shortcut";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { IslandBar } from "./components/IslandBar";
import { Transcript } from "./components/Transcript";
import { ResponseCarousel } from "./components/ResponseCarousel";
import { Controls } from "./components/Controls";
import { ProfileEditor } from "./components/ProfileEditor";
import { useWebSocket } from "./hooks/useWebSocket";
import { useContextEditor } from "./hooks/useContextEditor";
import { useIslandWindow } from "./hooks/useIslandWindow";
import type { AppView } from "./types";
import { MODE_LABELS } from "./types";

export default function App() {
  const ws = useWebSocket();
  const [expanded, setExpanded] = useState(false);
  const [view, setView] = useState<AppView>("session");
  const [compactMode, setCompactMode] = useState(false);
  const [transcriptOpen, setTranscriptOpen] = useState(true);
  const [responseOpen, setResponseOpen] = useState(true);
  const compactToggleAtRef = useRef(0);
  const appRef = useRef<HTMLDivElement>(null);
  const hasFolded =
    expanded && (view === "session" || compactMode) && (!transcriptOpen || !responseOpen);

  const profile = useContextEditor(ws.connected, ws.send, ws.registerListener);

  useIslandWindow(
    {
      expanded,
      view,
      compactMode,
      transcriptOpen,
      responseOpen,
    },
    appRef,
  );

  useEffect(() => {
    const setup = async () => {
      try {
        await register("CommandOrControl+Shift+G", () => ws.generate());
        await register("CommandOrControl+Shift+J", () => ws.generateShorter());
        await register("CommandOrControl+Shift+K", () => ws.generateExpanded());
        await register("CommandOrControl+Shift+L", () => ws.generateCheatSheet());
        await register("CommandOrControl+Shift+S", () => {
          ws.captureScreen();
          setExpanded(true);
          setView("session");
        });
        await register("CommandOrControl+Shift+H", async () => {
          const win = getCurrentWindow();
          if (await win.isVisible()) await win.hide();
          else await win.show();
        });
        await register("CommandOrControl+Shift+E", () => setExpanded((v) => !v));
        await register("CommandOrControl+ArrowLeft", () => {
          if (ws.carouselIndex > 0) ws.navigateResponse(ws.carouselIndex - 1);
        });
        await register("CommandOrControl+ArrowRight", () => {
          if (ws.carouselIndex < ws.carouselTotal - 1) {
            ws.navigateResponse(ws.carouselIndex + 1);
          }
        });
        await register("CommandOrControl+Shift+P", () => {
          setExpanded(true);
          setView("profile");
        });
        await register("CommandOrControl+Shift+M", () => {
          const now = Date.now();
          if (now - compactToggleAtRef.current < 500) return;
          compactToggleAtRef.current = now;
          setExpanded(true);
          setView("session");
          setCompactMode((v) => !v);
        });
      } catch {
        // shortcuts unavailable outside Tauri
      }
    };
    setup();
    return () => {
      unregisterAll().catch(() => {});
    };
  }, [ws.generate, ws.generateShorter, ws.generateExpanded, ws.generateCheatSheet, ws.captureScreen, ws.navigateResponse, ws.carouselIndex, ws.carouselTotal]);

  const handleClear = () => {
    ws.clearSession();
  };

  const openProfile = () => {
    setExpanded(true);
    setView("profile");
  };

  return (
    <div
      ref={appRef}
      className={`app ${expanded ? "island-expanded" : "island-collapsed"}${hasFolded ? " has-folded" : ""}`}
    >
      <IslandBar
        expanded={expanded}
        sessionActive={ws.sessionActive}
        connected={ws.connected}
        status={ws.status}
        audioLevels={ws.audioLevels}
        onToggle={() => setExpanded((v) => !v)}
        onStart={ws.startSession}
        onStop={ws.stopSession}
        onOpenProfile={openProfile}
        profileActive={view === "profile"}
      />

      {expanded && (
        <>
          {!compactMode && (
            <div className="view-tabs">
              <button
                className={`view-tab ${view === "session" ? "active" : ""}`}
                onClick={() => setView("session")}
              >
                Сессия
              </button>
              <button
                className={`view-tab ${view === "profile" ? "active" : ""}`}
                onClick={() => setView("profile")}
              >
                Профиль
              </button>
            </div>
          )}

          {(view === "session" || compactMode) ? (
            <>
              <div className={`content ${compactMode ? "compact" : ""}`}>
                <section className={`panel ${transcriptOpen ? "" : "folded"}`}>
                  <div className="panel-header">
                    <span className="panel-title">Транскрипт</span>
                    <div className="panel-header-right">
                      {ws.sessionActive && (
                        <span className="mode-badge">{MODE_LABELS[ws.mode]}</span>
                      )}
                      <span className="panel-count">{ws.transcripts.length}</span>
                      <button
                        type="button"
                        className="panel-fold"
                        title={transcriptOpen ? "Свернуть транскрипт" : "Развернуть транскрипт"}
                        onClick={() => setTranscriptOpen((v) => !v)}
                      >
                        {transcriptOpen ? "▾" : "▸"}
                      </button>
                    </div>
                  </div>
                  {transcriptOpen && <Transcript items={ws.transcripts} />}
                </section>

                <section className={`panel panel-response ${responseOpen ? "" : "folded"}`}>
                  <div className="panel-header">
                    <span className="panel-title">AI</span>
                    <div className="panel-header-right">
                      {ws.carouselTotal > 0 && (
                        <span className="panel-count">
                          {ws.carouselPosition} / {ws.carouselTotal}
                        </span>
                      )}
                      {ws.isGenerating && <span className="panel-live">стрим</span>}
                      <button
                        type="button"
                        className="panel-fold"
                        title={responseOpen ? "Свернуть ответ" : "Развернуть ответ"}
                        onClick={() => setResponseOpen((v) => !v)}
                      >
                        {responseOpen ? "▾" : "▸"}
                      </button>
                    </div>
                  </div>
                  {responseOpen && (
                    <ResponseCarousel
                      items={ws.carouselItems}
                      index={ws.carouselIndex}
                      isGenerating={ws.isGenerating}
                      onNavigate={ws.navigateResponse}
                    />
                  )}
                </section>
              </div>

              {!compactMode && (
                <Controls
                  connected={ws.connected}
                  sessionActive={ws.sessionActive}
                  isGenerating={ws.isGenerating}
                  audioLevels={ws.audioLevels}
                  onStart={ws.startSession}
                  onStop={ws.stopSession}
                  onGenerate={ws.generate}
                  onGenerateShorter={ws.generateShorter}
                  onGenerateExpanded={ws.generateExpanded}
                  onGenerateCheatSheet={ws.generateCheatSheet}
                  onClear={handleClear}
                  onNewRound={ws.newRound}
                  onCaptureScreen={ws.captureScreen}
                />
              )}
            </>
          ) : (
            <ProfileEditor
              documents={profile.documents}
              promptStats={profile.promptStats}
              selectedId={profile.selectedId}
              content={profile.content}
              dirty={profile.dirty}
              loading={profile.loading}
              saving={profile.saving}
              saveStatus={profile.saveStatus}
              error={profile.error}
              onSelect={profile.selectDocument}
              onChange={profile.setContent}
              onSave={profile.saveDocument}
              onCreateCase={profile.createCase}
              onDeleteCase={profile.deleteCase}
            />
          )}
        </>
      )}
    </div>
  );
}
