import { API_BASE_URL, getStoredAccessToken } from "./api";
import type { WsServerEvent } from "./types";

function buildWsUrl(conversationId: string, token: string): string {
  const wsBase = API_BASE_URL.replace(/^http/, "ws");
  return `${wsBase}/api/v1/ws/conversations/${encodeURIComponent(conversationId)}?token=${encodeURIComponent(token)}`;
}

export interface ChatSocket {
  sendQuestion: (question: string, documentIds?: string[]) => void;
  cancel: () => void;
  close: () => void;
}

export function openChatSocket(
  conversationId: string,
  handlers: {
    onEvent: (event: WsServerEvent) => void;
    onOpen?: () => void;
    onClose?: (code: number) => void;
    onError?: () => void;
  },
): ChatSocket | null {
  const token = getStoredAccessToken();
  if (!token) return null;

  const ws = new WebSocket(buildWsUrl(conversationId, token));

  ws.onopen = () => handlers.onOpen?.();
  ws.onclose = (ev) => handlers.onClose?.(ev.code);
  ws.onerror = () => handlers.onError?.();
  ws.onmessage = (ev) => {
    try {
      const parsed = JSON.parse(String(ev.data)) as WsServerEvent;
      handlers.onEvent(parsed);
    } catch {
      // ignore malformed frames
    }
  };

  return {
    sendQuestion(question: string, documentIds?: string[]) {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(
          JSON.stringify({
            type: "message",
            question,
            document_ids: documentIds && documentIds.length > 0 ? documentIds : undefined,
          }),
        );
      }
    },
    cancel() {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "cancel" }));
      }
    },
    close() {
      if (
        ws.readyState === WebSocket.OPEN ||
        ws.readyState === WebSocket.CONNECTING
      ) {
        ws.close();
      }
    },
  };
}
