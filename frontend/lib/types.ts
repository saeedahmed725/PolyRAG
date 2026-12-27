export type DocumentStatus =
  | "pending"
  | "processing"
  | "ready"
  | "failed"
  | "needs_ocr";

export interface User {
  id: string;
  email: string;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface Workspace {
  id: string;
  owner_id: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentItem {
  id: string;
  workspace_id: string;
  file_name: string;
  file_type: string;
  file_size: number;
  status: DocumentStatus;
  processing_stage: string;
  detected_language: string | null;
  error_message: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  id: string;
  workspace_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ThinkingStep {
  type: "thinking";
  content: string;
  duration_ms: number;
}

export interface ToolCallStep {
  type: "tool_call";
  id?: string;
  name: string;
  args: Record<string, unknown>;
  sources_count: number;
  duration_ms: number;
}

export type AgentStep = ThinkingStep | ToolCallStep;

export interface SourceCitation {
  point_id?: string | null;
  chunk_id: string | null;
  document_id?: string | null;
  file_name?: string | null;
  page_start?: number | null;
  page_end?: number | null;
  section?: string | null;
  excerpt?: string | null;
  text?: string | null;
  retrieval_score: number;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  steps?: AgentStep[] | null;
  sources: SourceCitation[];
  created_at: string;
  isStreaming?: boolean;
  liveThinking?: string;
  liveToolName?: string | null;
  liveToolQuery?: string | null;
}

export type WsServerEvent =
  | { event: "thinking"; data: { text: string } }
  | { event: "thinking_done"; data: ThinkingStep }
  | {
      event: "tool_start";
      data: { id: string; name: string; args: Record<string, unknown> };
    }
  | { event: "sources"; data: { sources: SourceCitation[] } }
  | { event: "tool_end"; data: ToolCallStep }
  | { event: "token"; data: { text: string } }
  | {
      event: "done";
      data: {
        message_id: string;
        cancelled?: boolean;
        steps: AgentStep[];
        sources: SourceCitation[];
      };
    }
  | {
      event: "title_updated";
      data: { conversation_id: string; title: string };
    }
  | { event: "pong"; data: Record<string, never> }
  | { event: "error"; data: { detail: string } };
