import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import type { LazurMode, ResponseHistoryItem, TranscriptItem, WsMessage } from "../types";

const WS_URL = import.meta.env.VITE_WS_URL || "ws://127.0.0.1:8765/ws";

function focusFromData(data: Record<string, unknown>) {
  return {
    questionLabel: typeof data.question_label === "string" ? data.question_label : undefined,
    questionSpeaker: typeof data.question_speaker === "string" ? data.question_speaker : undefined,
  };
}

export function useWebSocket() {
  const wsRef = useRef<WebSocket | null>(null);
  const sessionActiveRef = useRef(false);
  const modeRef = useRef<LazurMode>("call");
  const mountedRef = useRef(true);

  const [connected, setConnected] = useState(false);
  const [sessionActive, setSessionActive] = useState(false);
  const [transcripts, setTranscripts] = useState<TranscriptItem[]>([]);
  const [responseHistory, setResponseHistory] = useState<ResponseHistoryItem[]>([]);
  const [responseIndex, setResponseIndex] = useState(-1);
  const [response, setResponse] = useState("");
  const [isGenerating, setIsGenerating] = useState(false);
  const [streamingIndex, setStreamingIndex] = useState<number | null>(null);
  const [currentQuestion, setCurrentQuestion] = useState("");
  const [currentQuestionLabel, setCurrentQuestionLabel] = useState("");
  const [mode, setMode] = useState<LazurMode>("call");
  const [status, setStatus] = useState("Запуск...");
  const [elapsedMs, setElapsedMs] = useState<number | null>(null);
  const [audioLevels, setAudioLevels] = useState({ you: 0, them: 0 });
  const idRef = useRef(0);
  const responseIndexRef = useRef(-1);
  const responseHistoryLengthRef = useRef(0);
  const followLatestRef = useRef(true);
  const captureScreenRef = useRef<() => void>(() => {});
  const extraListenersRef = useRef<Set<(event: string, data: Record<string, unknown>) => void>>(new Set());

  const registerListener = useCallback(
    (fn: (event: string, data: Record<string, unknown>) => void) => {
      extraListenersRef.current.add(fn);
      return () => {
        extraListenersRef.current.delete(fn);
      };
    },
    [],
  );

  const setSession = useCallback((active: boolean) => {
    sessionActiveRef.current = active;
    setSessionActive(active);
  }, []);

  const tapStartPendingRef = useRef(false);

  const wasViewingLatest = useCallback((historyLen: number, index: number): boolean => {
    if (historyLen === 0) return true;
    return index === historyLen - 1;
  }, []);

  useEffect(() => {
    responseHistoryLengthRef.current = responseHistory.length;
  }, [responseHistory]);

  const startSystemAudioTap = useCallback(async (): Promise<boolean> => {
    try {
      await invoke("start_system_audio_tap");
      tapStartPendingRef.current = false;
      return true;
    } catch (e) {
      const msg = String(e);
      setStatus(`Собеседник: ${msg}`);
      console.warn("system audio tap:", e);
      return false;
    }
  }, []);

  const send = useCallback((event: string, data: Record<string, unknown> = {}): boolean => {
    const ws = wsRef.current;
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ event, data }));
      return true;
    }
    setStatus("Нет связи с сервером");
    return false;
  }, []);

  useEffect(() => {
    mountedRef.current = true;

    const handleMessage = (ev: MessageEvent) => {
      const msg: WsMessage = JSON.parse(ev.data);
      const { event, data } = msg;

      extraListenersRef.current.forEach((listener) => {
        try {
          listener(event, data);
        } catch {
          // ignore listener errors
        }
      });

      switch (event) {
        case "status":
          if (typeof data.message === "string") {
            const m = data.message;
            if (m === "session started") {
              setSession(true);
              const hint =
                typeof data.hint === "string" && data.hint.trim() ? data.hint.trim() : null;
              if (tapStartPendingRef.current) {
                void (async () => {
                  const tapOk = await startSystemAudioTap();
                  if (tapOk) {
                    setStatus(hint ?? "Слушаю");
                  }
                })();
              } else {
                setStatus(hint ?? "Слушаю");
              }
            } else if (m === "session stopped") {
              setSession(false);
              setAudioLevels({ you: 0, them: 0 });
              setStatus("Готов");
            } else if (m === "no transcript yet") {
              setStatus(
                sessionActiveRef.current
                  ? "Говорите и сделайте паузу ~0.5 сек"
                  : "Нет речи — сначала нажмите Слушать",
              );
            } else if (
              m === "screen capturing" ||
              m === "screen captured" ||
              m === "screen cancelled" ||
              m.startsWith("Экран") ||
              m.startsWith("Выделите") ||
              m.startsWith("Сначала выдели") ||
              m.startsWith("Скрин готов")
            ) {
              setStatus(
                m === "screen capturing"
                  ? "OCR экрана..."
                  : m === "screen captured"
                    ? sessionActiveRef.current
                      ? "Слушаю"
                      : "Готов"
                    : m === "screen cancelled"
                      ? sessionActiveRef.current
                        ? "Слушаю"
                        : "Готов"
                      : m,
              );
            } else if (m.startsWith("Микрофон не слышит") || m.startsWith("Собеседник:")) {
              setStatus(m);
            } else if (m.startsWith("LLM error") || m.startsWith("Ошибка")) {
              setStatus(m);
              setSession(false);
            } else if (m.startsWith("hint:")) {
              // don't overwrite "Слушаю"
            } else if (m === "LAZUR connected") {
              if (!sessionActiveRef.current) setStatus("Готов");
            } else if (!sessionActiveRef.current) {
              setStatus(m);
            }
          }
          if (data.mode === "call") {
            setMode("call");
            modeRef.current = "call";
          }
          break;

        case "request_capture":
          setStatus("Выделите код на экране");
          void captureScreenRef.current();
          break;

        case "audio_levels":
          setAudioLevels({
            you: typeof data.you === "number" ? data.you : 0,
            them: typeof data.them === "number" ? data.them : 0,
          });
          break;

        case "session_cleared":
          setTranscripts([]);
          setResponseHistory([]);
          setResponseIndex(-1);
          responseIndexRef.current = -1;
          followLatestRef.current = true;
          setResponse("");
          setStreamingIndex(null);
          setCurrentQuestion("");
          setCurrentQuestionLabel("");
          setElapsedMs(null);
          setStatus(sessionActiveRef.current ? "Слушаю" : "Готов");
          break;

        case "round_started":
          setTranscripts([]);
          setCurrentQuestion("");
          setCurrentQuestionLabel("");
          setStatus(sessionActiveRef.current ? "Новый раунд" : "Готов");
          break;

        case "transcript":
          if (data.replace_previous === true && String(data.speaker) === "screen") {
            setTranscripts((prev) => prev.filter((t) => t.speaker !== "screen"));
          }
          idRef.current += 1;
          setTranscripts((prev) => [
            ...prev,
            {
              id: idRef.current,
              speaker: String(data.speaker),
              label: String(data.label),
              text: String(data.text),
              sttMs: data.stt_ms as number | undefined,
              contentKind:
                data.content_kind === "code" ? "code" : data.content_kind === "text" ? "text" : undefined,
              language: typeof data.language === "string" ? data.language : undefined,
            },
          ]);
          break;

        case "response_start":
          setIsGenerating(true);
          setResponse("");
          setElapsedMs(null);
          setStatus("Генерация...");
          if (typeof data.question === "string") setCurrentQuestion(data.question);
          {
            const focus = focusFromData(data);
            if (focus.questionLabel) setCurrentQuestionLabel(focus.questionLabel);
          }
          if (typeof data.history_index === "number") {
            const newIdx = data.history_index;
            const historyLen = responseHistoryLengthRef.current;
            const follow = wasViewingLatest(historyLen, responseIndexRef.current);
            followLatestRef.current = follow;
            setStreamingIndex(newIdx);
            if (follow) {
              setResponseIndex(newIdx);
              responseIndexRef.current = newIdx;
            }
          }
          break;

        case "response_token":
          setResponse((prev) => prev + String(data.token));
          break;

        case "response_reuse": {
          const idx = typeof data.history_index === "number" ? data.history_index : -1;
          const text = typeof data.text === "string" ? data.text : "";
          const question =
            typeof data.question === "string"
              ? data.question
              : typeof data.matched_question === "string"
                ? data.matched_question
                : "";
          const matchedQuestion =
            typeof data.matched_question === "string" ? data.matched_question : "";
          const focus = focusFromData(data);
          if (idx >= 0 && text) {
            const historyLen = responseHistoryLengthRef.current;
            const follow = wasViewingLatest(historyLen, responseIndexRef.current);
            setResponseHistory((prev) =>
              prev.map((item, i) =>
                i === idx
                  ? {
                      ...item,
                      reused: true,
                      question,
                      matchedQuestion: matchedQuestion || item.matchedQuestion,
                      questionLabel: focus.questionLabel ?? item.questionLabel,
                      questionSpeaker: focus.questionSpeaker ?? item.questionSpeaker,
                    }
                  : { ...item, reused: false },
              ),
            );
            if (follow) {
              followLatestRef.current = true;
              setResponseIndex(idx);
              responseIndexRef.current = idx;
              setResponse(text);
              setCurrentQuestion(question);
              setCurrentQuestionLabel(focus.questionLabel ?? "");
              if (typeof data.elapsed_ms === "number") setElapsedMs(data.elapsed_ms);
            }
          }
          setIsGenerating(false);
          setStreamingIndex(null);
          setStatus(sessionActiveRef.current ? "Слушаю" : "Готов");
          break;
        }

        case "response_end": {
          const text = typeof data.text === "string" ? data.text : "";
          const idx = typeof data.history_index === "number" ? data.history_index : -1;
          const id = typeof data.id === "number" ? data.id : Date.now();
          const question = typeof data.question === "string" ? data.question : "";
          const elapsed = typeof data.elapsed_ms === "number" ? data.elapsed_ms : 0;
          const focus = focusFromData(data);

          setIsGenerating(false);
          setStreamingIndex(null);
          setStatus(sessionActiveRef.current ? "Слушаю" : "Готов");

          if (text && idx >= 0) {
            setResponseHistory((prev) => {
              const next = [...prev];
              next[idx] = {
                id,
                text,
                question,
                elapsedMs: elapsed,
                streaming: false,
                reused: false,
                questionLabel: focus.questionLabel,
                questionSpeaker: focus.questionSpeaker,
              };
              return next;
            });
            if (responseIndexRef.current === idx) {
              setResponse(text);
              setElapsedMs(elapsed);
            }
          }
          break;
        }
      }
    };

    const connect = () => {
      if (!mountedRef.current) return;
      if (wsRef.current?.readyState === WebSocket.OPEN) return;
      if (wsRef.current?.readyState === WebSocket.CONNECTING) return;

      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.onerror = null;
        wsRef.current.onmessage = null;
        wsRef.current.close();
      }

      setStatus("Подключение...");
      const ws = new WebSocket(WS_URL);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!mountedRef.current) return;
        setConnected(true);
        setStatus(sessionActiveRef.current ? "Слушаю" : "Готов");
        ws.send(JSON.stringify({ event: "set_mode", data: { mode: modeRef.current } }));
      };

      ws.onclose = () => {
        if (!mountedRef.current) return;
        setConnected(false);
        setSession(false);
        setStatus("Сервер недоступен");
        wsRef.current = null;
      };

      ws.onerror = () => {
        if (!mountedRef.current) return;
        setStatus("Ошибка подключения");
      };

      ws.onmessage = handleMessage;
    };

    connect();
    const interval = setInterval(() => {
      if (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED) connect();
    }, 3000);

    return () => {
      mountedRef.current = false;
      clearInterval(interval);
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [setSession, startSystemAudioTap, wasViewingLatest]);

  const startSession = useCallback(() => {
    tapStartPendingRef.current = true;
    if (!send("start_session")) {
      tapStartPendingRef.current = false;
      return;
    }
    setSession(true);
    setStatus("Запуск...");
  }, [send, setSession]);

  const stopSession = useCallback(async () => {
    tapStartPendingRef.current = false;
    send("stop_session");
    try {
      await invoke("stop_system_audio_tap");
    } catch {
      // ignore outside Tauri
    }
    setSession(false);
    setStatus("Готов");
  }, [send, setSession]);

  const generate = useCallback((instruction?: string) => {
    if (instruction?.trim()) {
      return send("generate", { instruction: instruction.trim(), force: true });
    }
    return send("generate", { force: true });
  }, [send]);

  const generateShorter = useCallback(
    () => generate("Сделай ответ короче: 2–4 предложения, только самое важное, разговорным тоном."),
    [generate],
  );

  const generateExpanded = useCallback(
    () => generate("Сделай ответ расширеннее: добавь полезные детали и контекст, но оставь живой разговорный тон."),
    [generate],
  );

  const generateCheatSheet = useCallback(
    () =>
      generate(
        "Режим шпаргалки для live-coding: план, сигнатуры функций и типов, ключевые шаги — без полной реализации.",
      ),
    [generate],
  );

  const captureScreen = useCallback(async () => {
    try {
      setStatus("Выделите область мышью");
      await invoke("start_region_capture");
    } catch (e) {
      setStatus(`Экран: ${e}`);
    }
  }, []);

  useEffect(() => {
    captureScreenRef.current = () => {
      void captureScreen();
    };
  }, [captureScreen]);

  useEffect(() => {
    const unsubs: Array<() => void> = [];

    listen<string>("capture-error", (ev) => {
      setStatus(`Экран: ${ev.payload}`);
    }).then((u) => unsubs.push(u));

    listen("capture-done", () => {
      setStatus("OCR экрана...");
    }).then((u) => unsubs.push(u));

    listen("capture-cancelled", () => {
      setStatus((prev) =>
        prev.startsWith("Экран:") ? prev : sessionActiveRef.current ? "Слушаю" : "Готов",
      );
    }).then((u) => unsubs.push(u));

    listen("request_capture", () => {
      void captureScreen();
    }).then((u) => unsubs.push(u));

    return () => {
      unsubs.forEach((u) => u());
    };
  }, [captureScreen]);

  const setSessionMode = useCallback(
    (m: LazurMode) => {
      setMode(m);
      modeRef.current = m;
      send("set_mode", { mode: m });
    },
    [send],
  );
  const clearTranscripts = useCallback(() => setTranscripts([]), []);
  const clearResponse = useCallback(() => {
    setResponse("");
    setElapsedMs(null);
    setResponseHistory([]);
    setResponseIndex(-1);
    responseIndexRef.current = -1;
    followLatestRef.current = true;
    setStreamingIndex(null);
    setCurrentQuestion("");
    setCurrentQuestionLabel("");
  }, []);
  const clearSession = useCallback(() => {
    send("clear_session");
    clearTranscripts();
    clearResponse();
  }, [send, clearTranscripts, clearResponse]);

  const newRound = useCallback(() => {
    send("new_round");
    setTranscripts([]);
    setCurrentQuestion("");
    setCurrentQuestionLabel("");
  }, [send]);

  const navigateResponse = useCallback(
    (index: number) => {
      if (isGenerating || index < 0 || index >= responseHistory.length) return;
      const item = responseHistory[index];
      setResponse(item.text);
      setElapsedMs(item.elapsedMs);
      setCurrentQuestion(item.question);
      setCurrentQuestionLabel(item.questionLabel ?? "");
      setResponseIndex(index);
      responseIndexRef.current = index;
      followLatestRef.current = index === responseHistory.length - 1;
      setResponseHistory((prev) =>
        prev.map((it, i) => ({ ...it, reused: i === index ? it.reused : false })),
      );
    },
    [isGenerating, responseHistory],
  );

  const carouselItems = (() => {
    if (isGenerating && streamingIndex !== null) {
      const streaming: ResponseHistoryItem = {
        id: -1,
        text: response,
        question: currentQuestion,
        questionLabel: currentQuestionLabel || undefined,
        elapsedMs: 0,
        streaming: true,
      };
      const copy = [...responseHistory];
      if (streamingIndex < copy.length) {
        copy[streamingIndex] = streaming;
      } else {
        copy.push(streaming);
      }
      return copy;
    }
    return responseHistory;
  })();

  const carouselIndex =
    isGenerating && streamingIndex !== null && followLatestRef.current
      ? streamingIndex
      : Math.max(0, responseIndex);

  const carouselTotal = carouselItems.length;
  const carouselPosition = carouselTotal > 0 ? carouselIndex + 1 : 0;

  return {
    connected,
    sessionActive,
    transcripts,
    response,
    responseHistory,
    responseIndex,
    carouselItems,
    carouselIndex,
    carouselPosition,
    carouselTotal,
    isGenerating,
    mode,
    status,
    elapsedMs,
    audioLevels,
    startSession,
    stopSession,
    generate,
    generateShorter,
    generateExpanded,
    generateCheatSheet,
    captureScreen,
    setStatus,
    setSessionMode,
    clearTranscripts,
    clearResponse,
    clearSession,
    newRound,
    navigateResponse,
    send,
    registerListener,
  };
}
