import { AudioLevels } from "./AudioLevels";

interface Props {
  connected: boolean;
  sessionActive: boolean;
  isGenerating: boolean;
  audioLevels: { you: number; them: number };
  onStart: () => void;
  onStop: () => void;
  onGenerate: () => void;
  onGenerateShorter: () => void;
  onGenerateExpanded: () => void;
  onGenerateCheatSheet: () => void;
  onClear: () => void;
  onNewRound: () => void;
  onCaptureScreen: () => void;
}

export function Controls({
  connected,
  sessionActive,
  isGenerating,
  audioLevels,
  onStart,
  onStop,
  onGenerate,
  onGenerateShorter,
  onGenerateExpanded,
  onGenerateCheatSheet,
  onClear,
  onNewRound,
  onCaptureScreen,
}: Props) {
  return (
    <div className="controls">
      <AudioLevels
        you={audioLevels.you}
        them={audioLevels.them}
        active={sessionActive}
      />

      <div className="action-row">
        {!sessionActive ? (
          <button className="btn btn-start" onClick={onStart} disabled={!connected}>
            <span className="btn-icon">●</span>
            Слушать
          </button>
        ) : (
          <button className="btn btn-stop" onClick={onStop}>
            <span className="btn-icon">■</span>
            Стоп
          </button>
        )}
        <button
          className="btn btn-generate"
          onClick={onGenerate}
          disabled={!connected || isGenerating}
          title="Ответ (⌘⇧G)"
        >
          {isGenerating ? "Думаю..." : "Ответ"}
        </button>
        <button
          className="btn btn-tool"
          onClick={onGenerateShorter}
          disabled={!connected || isGenerating}
          title="Укоротить ответ (⌘⇧J)"
          aria-label="Укоротить ответ"
        >
          −
        </button>
        <button
          className="btn btn-tool"
          onClick={onGenerateExpanded}
          disabled={!connected || isGenerating}
          title="Сделать расширеннее (⌘⇧K)"
          aria-label="Сделать расширеннее"
        >
          +
        </button>
        <button
          className="btn btn-tool"
          onClick={onGenerateCheatSheet}
          disabled={!connected || isGenerating}
          title="Шпаргалка: план и сигнатуры (⌘⇧L)"
          aria-label="Шпаргалка для live-coding"
        >
          ⚡
        </button>
        <button
          className="btn btn-tool btn-screen"
          onClick={onCaptureScreen}
          disabled={!connected}
          title="Выделить область (⌘⇧S)"
        >
          ⎘
        </button>
      </div>

      <div className="clear-row">
        <button
          className="btn-clear"
          onClick={onNewRound}
          disabled={!connected || !sessionActive}
          title="Очистить транскрипт, сохранить ответы"
        >
          Новый раунд
        </button>
        <button className="btn-clear" onClick={onClear} disabled={!connected}>
          Очистить
        </button>
      </div>
    </div>
  );
}
