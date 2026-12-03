export interface ResponseHistoryItem {
  id: number;
  text: string;
  question: string;
  elapsedMs: number;
  streaming?: boolean;
  reused?: boolean;
  questionLabel?: string;
  questionSpeaker?: string;
  matchedQuestion?: string;
}

export interface AudioLevelsState {
  you: number;
  them: number;
}

export interface TranscriptItem {
  id: number;
  speaker: string;
  label: string;
  text: string;
  sttMs?: number;
  contentKind?: "text" | "code";
  language?: string;
}

export type LazurMode = "call";

export const MODE_LABELS: Record<LazurMode, string> = {
  call: "Созвон",
};

export interface WsMessage {
  event: string;
  data: Record<string, unknown>;
}

export interface ContextDocument {
  id: string;
  label: string;
  kind: "document" | "case";
  exists?: boolean;
  template?: boolean;
}

export type AppView = "session" | "profile";

export interface SelectionRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PromptStats {
  mode: string;
  system_chars: number;
  prompt_file: string | null;
  prompt_chars: number;
  profile_chars: number;
  case_count: number;
  case_files: string[];
  included_in_llm: {
    prompt: boolean;
    profile: boolean;
    cases: boolean;
  };
}
