import { useState } from "react";
import type { ContextDocument, PromptStats } from "../types";

interface Props {
  documents: ContextDocument[];
  promptStats: PromptStats | null;
  selectedId: string;
  content: string;
  dirty: boolean;
  loading: boolean;
  saving: boolean;
  saveStatus: "idle" | "saved" | "error";
  error: string | null;
  onSelect: (id: string) => void;
  onChange: (text: string) => void;
  onSave: () => void;
  onCreateCase: (name: string) => void;
  onDeleteCase: (id: string) => void;
}

export function ProfileEditor({
  documents,
  promptStats,
  selectedId,
  content,
  dirty,
  loading,
  saving,
  saveStatus,
  error,
  onSelect,
  onChange,
  onSave,
  onCreateCase,
  onDeleteCase,
}: Props) {
  const [showNewCase, setShowNewCase] = useState(false);
  const [newCaseName, setNewCaseName] = useState("novyj-kejs");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const fixedDocs = documents.filter((d) => d.kind === "document");
  const caseDocs = documents.filter((d) => d.kind === "case");
  const selected = documents.find((d) => d.id === selectedId);
  const isDeletableCase =
    selected?.kind === "case" && !selected.template && !selected.id.includes("_template");

  const handleCreateCase = () => {
    onCreateCase(newCaseName);
    setShowNewCase(false);
    setNewCaseName("novyj-kejs");
  };

  const handleDelete = () => {
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    onDeleteCase(selectedId);
    setConfirmDelete(false);
  };

  return (
    <div className="profile-editor">
      <nav className="profile-nav">
        <div className="profile-nav-group">
          <span className="profile-nav-title">Данные</span>
          {fixedDocs.map((doc) => (
            <button
              key={doc.id}
              className={`profile-nav-item ${selectedId === doc.id ? "active" : ""}`}
              onClick={() => onSelect(doc.id)}
            >
              {doc.label}
            </button>
          ))}
        </div>

        <div className="profile-nav-group">
          <div className="profile-nav-row">
            <span className="profile-nav-title">Заметки</span>
            <button
              className="profile-nav-add"
              onClick={() => setShowNewCase((v) => !v)}
              title="Новая заметка"
            >
              +
            </button>
          </div>
          {showNewCase && (
            <div className="profile-new-case">
              <input
                className="profile-new-case-input"
                value={newCaseName}
                onChange={(e) => setNewCaseName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleCreateCase();
                  if (e.key === "Escape") setShowNewCase(false);
                }}
                placeholder="название-заметки"
                autoFocus
              />
              <button className="profile-new-case-btn" onClick={handleCreateCase}>
                OK
              </button>
            </div>
          )}
          {caseDocs.map((doc) => (
            <button
              key={doc.id}
              className={`profile-nav-item ${selectedId === doc.id ? "active" : ""} ${doc.template ? "template" : ""}`}
              onClick={() => onSelect(doc.id)}
            >
              {doc.label}
            </button>
          ))}
        </div>
      </nav>

      <div className="profile-main">
        <div className="profile-toolbar">
          <span className="profile-doc-title">{selected?.label ?? "Документ"}</span>
          <div className="profile-toolbar-actions">
            {dirty && <span className="profile-dirty">есть изменения</span>}
            {saveStatus === "saved" && <span className="profile-saved">сохранено</span>}
            {error && <span className="profile-error">{error}</span>}
            {isDeletableCase && (
              <button
                className={`profile-btn ${confirmDelete ? "danger" : ""}`}
                onClick={handleDelete}
                onBlur={() => setConfirmDelete(false)}
                title="Удалить заметку"
              >
                {confirmDelete ? "Точно?" : "Удалить"}
              </button>
            )}
            <button
              className="profile-btn primary"
              onClick={onSave}
              disabled={!dirty || saving || loading}
            >
              {saving ? "Сохранение..." : "Сохранить"}
            </button>
          </div>
        </div>

        {loading ? (
          <div className="profile-loading">Загрузка...</div>
        ) : (
          <textarea
            className="profile-textarea"
            value={content}
            onChange={(e) => onChange(e.target.value)}
            spellCheck={false}
            placeholder="Заполни шаблон — LAZUR использует это в ответах"
          />
        )}

        {promptStats && (
          <div className="profile-prompt-stats">
            В LLM (system): ~{promptStats.system_chars.toLocaleString()} симв.
            {promptStats.included_in_llm.prompt && ` · промпт ${promptStats.prompt_chars}`}
            {promptStats.included_in_llm.profile && ` · профиль ${promptStats.profile_chars}`}
            {promptStats.case_count > 0 && ` · ${promptStats.case_count} заметок`}
          </div>
        )}
      </div>
    </div>
  );
}
