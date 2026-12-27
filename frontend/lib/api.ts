import type {
  ChatMessage,
  Conversation,
  DocumentItem,
  TokenResponse,
  User,
  Workspace,
} from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

const ACCESS_TOKEN_KEY = "polyrag_access_token";
const REFRESH_TOKEN_KEY = "polyrag_refresh_token";

export function getStoredAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getStoredRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function storeTokens(tokens: TokenResponse): void {
  window.localStorage.setItem(ACCESS_TOKEN_KEY, tokens.access_token);
  window.localStorage.setItem(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

export function clearTokens(): void {
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function tryRefreshTokens(): Promise<boolean> {
  const refreshToken = getStoredRefreshToken();
  if (!refreshToken) return false;
  const res = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refreshToken }),
  });
  if (!res.ok) {
    clearTokens();
    return false;
  }
  const tokens = (await res.json()) as TokenResponse;
  storeTokens(tokens);
  return true;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retry = true,
): Promise<T> {
  const headers = new Headers(options.headers);
  const token = getStoredAccessToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 401 && retry && !path.startsWith("/api/v1/auth/")) {
    const refreshed = await tryRefreshTokens();
    if (refreshed) {
      return request<T>(path, options, false);
    }
  }

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  async register(email: string, password: string): Promise<TokenResponse> {
    const tokens = await request<TokenResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    storeTokens(tokens);
    return tokens;
  },

  async login(email: string, password: string): Promise<TokenResponse> {
    const tokens = await request<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    storeTokens(tokens);
    return tokens;
  },

  me(): Promise<User> {
    return request<User>("/api/v1/auth/me");
  },

  listWorkspaces(): Promise<Workspace[]> {
    return request<Workspace[]>("/api/v1/workspaces");
  },

  createWorkspace(name: string): Promise<Workspace> {
    return request<Workspace>("/api/v1/workspaces", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
  },

  deleteWorkspace(workspaceId: string): Promise<void> {
    return request<void>(`/api/v1/workspaces/${workspaceId}`, {
      method: "DELETE",
    });
  },

  listDocuments(workspaceId: string): Promise<DocumentItem[]> {
    return request<DocumentItem[]>(
      `/api/v1/documents?workspace_id=${encodeURIComponent(workspaceId)}`,
    );
  },

  uploadDocument(workspaceId: string, file: File): Promise<DocumentItem> {
    const formData = new FormData();
    formData.append("workspace_id", workspaceId);
    formData.append("file", file);
    return request<DocumentItem>("/api/v1/documents", {
      method: "POST",
      body: formData,
    });
  },

  uploadDocumentUrl(workspaceId: string, url: string): Promise<DocumentItem> {
    return request<DocumentItem>("/api/v1/documents/url", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, url }),
    });
  },

  retryDocument(documentId: string): Promise<DocumentItem> {
    return request<DocumentItem>(`/api/v1/documents/${documentId}/retry`, {
      method: "POST",
    });
  },

  deleteDocument(documentId: string): Promise<void> {
    return request<void>(`/api/v1/documents/${documentId}`, {
      method: "DELETE",
    });
  },

  listConversations(workspaceId: string): Promise<Conversation[]> {
    return request<Conversation[]>(
      `/api/v1/conversations?workspace_id=${encodeURIComponent(workspaceId)}`,
    );
  },

  createConversation(workspaceId: string, title: string): Promise<Conversation> {
    return request<Conversation>("/api/v1/conversations", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, title }),
    });
  },

  deleteConversation(conversationId: string): Promise<void> {
    return request<void>(`/api/v1/conversations/${conversationId}`, {
      method: "DELETE",
    });
  },

  listMessages(conversationId: string): Promise<ChatMessage[]> {
    return request<ChatMessage[]>(`/api/v1/conversations/${conversationId}/messages`);
  },
};
