import { useCallback, useEffect, useRef, useState } from "react";
import type { ContextDocument, PromptStats } from "../types";

type SendFn = (event: string, data?: Record<string, unknown>) => boolean;
type MessageListener = (event: string, data: Record<string, unknown>) => void;

export function useContextEditor(
  connected: boolean,
  send: SendFn,
  registerListener: (fn: MessageListener) => () => void,
) {
  const [documents, setDocuments] = useState<ContextDocument[]>([]);
  const [promptStats, setPromptStats] = useState<PromptStats | null>(null);
  const [selectedId, setSelectedId] = useState("profile");
  const [content, setContent] = useState("");
  const [loadedContent, setLoadedContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveStatus, setSaveStatus] = useState<"idle" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  const selectedIdRef = useRef(selectedId);
  const contentRef = useRef(content);
  const loadedContentRef = useRef(loadedContent);
  selectedIdRef.current = selectedId;
  contentRef.current = content;
  loadedContentRef.current = loadedContent;

  const dirty = content !== loadedContent;

  useEffect(() => {
    return registerListener((event, data) => {
      switch (event) {
        case "context_list":
          setDocuments((data.documents as ContextDocument[]) || []);
          if (data.prompt_stats) {
            setPromptStats(data.prompt_stats as PromptStats);
          }
          break;

        case "context_content":
          if (data.id === selectedIdRef.current) {
            const text = String(data.content ?? "");
            setContent(text);
            setLoadedContent(text);
            setLoading(false);
            setError(null);
          }
          break;

        case "context_saved":
          if (data.id === selectedIdRef.current) {
            setLoadedContent(contentRef.current);
            setSaving(false);
            setSaveStatus("saved");
            setTimeout(() => setSaveStatus("idle"), 2000);
          }
          send("context_list");
          break;

        case "context_case_created": {
          const doc = data as unknown as ContextDocument;
          if (doc.id) {
            setSelectedId(doc.id);
          }
          setError(null);
          break;
        }

        case "context_case_deleted":
          setDocuments((prev) => prev.filter((d) => d.id !== data.id));
          if (selectedIdRef.current === data.id) {
            setSelectedId("profile");
          }
          send("context_list");
          break;

        case "context_error":
          setLoading(false);
          setSaving(false);
          setSaveStatus("error");
          setError(String(data.message ?? "Ошибка"));
          break;
      }
    });
  }, [registerListener, send]);

  const refreshList = useCallback(() => {
    if (!connected) return;
    send("context_list");
  }, [connected, send]);

  const fetchDocument = useCallback(
    (id: string) => {
      if (!connected) return;
      setLoading(true);
      setError(null);
      setSaveStatus("idle");
      send("context_get", { id });
    },
    [connected, send],
  );

  const selectDocument = useCallback(
    (id: string) => {
      if (id === selectedId) return;
      if (contentRef.current !== loadedContentRef.current) {
        const ok = window.confirm("Есть несохранённые изменения. Перейти без сохранения?");
        if (!ok) return;
      }
      setSelectedId(id);
    },
    [selectedId],
  );

  const saveDocument = useCallback(() => {
    if (!connected || contentRef.current === loadedContentRef.current) return;
    setSaving(true);
    setSaveStatus("idle");
    setError(null);
    send("context_save", { id: selectedIdRef.current, content: contentRef.current });
  }, [connected, send]);

  const createCase = useCallback(
    (name: string) => {
      if (!connected) return;
      const trimmed = name.trim();
      if (!trimmed) {
        setError("Введите название заметки");
        return;
      }
      setError(null);
      send("context_create_case", { name: trimmed });
    },
    [connected, send],
  );

  const deleteCase = useCallback(
    (id: string) => {
      if (!connected) return;
      send("context_delete_case", { id });
    },
    [connected, send],
  );

  useEffect(() => {
    if (connected) refreshList();
  }, [connected, refreshList]);

  useEffect(() => {
    if (connected && selectedId) fetchDocument(selectedId);
  }, [connected, selectedId, fetchDocument]);

  return {
    documents,
    promptStats,
    selectedId,
    content,
    setContent,
    dirty,
    loading,
    saving,
    saveStatus,
    error,
    selectDocument,
    saveDocument,
    createCase,
    deleteCase,
    refreshList,
  };
}
