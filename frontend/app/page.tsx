"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AuthScreen } from "@/components/auth/AuthScreen";
import { ChatView } from "@/components/chat/ChatView";
import { Sidebar } from "@/components/layout/Sidebar";
import { SettingsModal } from "@/components/settings/SettingsModal";
import { SourceDrawer } from "@/components/sources/SourceDrawer";
import { LibraryView } from "@/components/upload/LibraryView";
import { api, clearTokens, getStoredAccessToken } from "@/lib/api";
import type {
  AgentStep,
  ChatMessage,
  Conversation,
  DocumentItem,
  SourceCitation,
  User,
  Workspace,
  WsServerEvent,
} from "@/lib/types";
import { type ChatSocket, openChatSocket } from "@/lib/ws";

export default function HomePage() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);

  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);

  const [view, setView] = useState<"chat" | "library">("chat");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activeSource, setActiveSource] = useState<SourceCitation | null>(null);

  const [isStreaming, setIsStreaming] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const socketRef = useRef<ChatSocket | null>(null);
  const socketConvIdRef = useRef<string | null>(null);
  const intentionalCloseRef = useRef(false);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const activeConvIdRef = useRef<string | null>(null);
  const viewRef = useRef<"chat" | "library">("chat");

  useEffect(() => {
    activeConvIdRef.current = activeConversationId;
  }, [activeConversationId]);

  useEffect(() => {
    viewRef.current = view;
  }, [view]);

  const closeCurrentSocket = useCallback(() => {
    if (reconnectTimerRef.current !== null) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    intentionalCloseRef.current = true;
    socketRef.current?.close();
    socketRef.current = null;
    socketConvIdRef.current = null;
  }, []);

  const loadWorkspaceData = useCallback(async (workspaceId: string) => {
    const [docs, convos] = await Promise.all([
      api.listDocuments(workspaceId),
      api.listConversations(workspaceId),
    ]);
    setDocuments(docs);
    setConversations(convos);
    setSelectedDocIds([]);
    setActiveConversationId((prev) =>
      prev && convos.some((c) => c.id === prev) ? prev : null,
    );
  }, []);

  const bootstrap = useCallback(async () => {
    if (!getStoredAccessToken()) {
      setUser(null);
      setBooting(false);
      return;
    }
    try {
      const me = await api.me();
      setUser(me);
      const wsList = await api.listWorkspaces();
      setWorkspaces(wsList);
      if (wsList.length > 0) {
        const firstId = wsList[0].id;
        setActiveWorkspaceId(firstId);
        await loadWorkspaceData(firstId);
      }
    } catch {
      clearTokens();
      setUser(null);
    } finally {
      setBooting(false);
    }
  }, [loadWorkspaceData]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  // Poll documents while any is pending/processing.
  useEffect(() => {
    if (!activeWorkspaceId) return;
    const hasPending = documents.some(
      (d) => d.status === "pending" || d.status === "processing",
    );
    if (!hasPending) return;
    const timer = setInterval(() => {
      void api.listDocuments(activeWorkspaceId).then(setDocuments);
    }, 2500);
    return () => clearInterval(timer);
  }, [activeWorkspaceId, documents]);

  // Close socket on unmount.
  useEffect(() => {
    return () => {
      closeCurrentSocket();
    };
  }, [closeCurrentSocket]);

  const handleSignOut = () => {
    closeCurrentSocket();
    clearTokens();
    setUser(null);
    setWorkspaces([]);
    setActiveWorkspaceId(null);
    setDocuments([]);
    setConversations([]);
    setActiveConversationId(null);
    setMessages([]);
    setSelectedDocIds([]);
    setActiveSource(null);
  };

  const handleSelectWorkspace = async (workspaceId: string) => {
    if (workspaceId === activeWorkspaceId) return;
    closeCurrentSocket();
    setActiveWorkspaceId(workspaceId);
    setMessages([]);
    setChatError(null);
    await loadWorkspaceData(workspaceId);
  };

  const handleCreateWorkspace = async (name: string) => {
    const ws = await api.createWorkspace(name);
    setWorkspaces((prev) => [ws, ...prev]);
    await handleSelectWorkspace(ws.id);
  };

  const handleDeleteWorkspace = async (workspaceId: string) => {
    await api.deleteWorkspace(workspaceId);
    const remaining = workspaces.filter((w) => w.id !== workspaceId);
    setWorkspaces(remaining);
    if (activeWorkspaceId === workspaceId) {
      const next = remaining[0]?.id ?? null;
      setActiveWorkspaceId(next);
      setMessages([]);
      if (next) await loadWorkspaceData(next);
    }
  };

  const handleSelectConversation = async (conversationId: string) => {
    setView("chat");
    setMobileSidebarOpen(false);
    setChatError(null);
    setActiveConversationId(conversationId);
    const history = await api.listMessages(conversationId);
    setMessages(history);
  };

  const handleNewChat = () => {
    closeCurrentSocket();
    setView("chat");
    setMobileSidebarOpen(false);
    setActiveConversationId(null);
    setMessages([]);
    setChatError(null);
    setActiveSource(null);
  };

  const handleDeleteConversation = async (conversationId: string) => {
    await api.deleteConversation(conversationId);
    setConversations((prev) => prev.filter((c) => c.id !== conversationId));
    if (activeConversationId === conversationId) {
      handleNewChat();
    }
  };

  const handleUploadFile = async (file: File) => {
    if (!activeWorkspaceId) return;
    const uploaded = await api.uploadDocument(activeWorkspaceId, file);
    setDocuments((prev) => [uploaded, ...prev]);
  };

  const handleAddUrl = async (url: string) => {
    if (!activeWorkspaceId) return;
    const uploaded = await api.uploadDocumentUrl(activeWorkspaceId, url);
    setDocuments((prev) => [uploaded, ...prev]);
  };

  const handleRetryDocument = async (documentId: string) => {
    const updated = await api.retryDocument(documentId);
    setDocuments((prev) => prev.map((d) => (d.id === documentId ? updated : d)));
  };

  const handleDeleteDocument = async (documentId: string) => {
    await api.deleteDocument(documentId);
    setDocuments((prev) => prev.filter((d) => d.id !== documentId));
    setSelectedDocIds((prev) => prev.filter((id) => id !== documentId));
  };

  const handleToggleDocument = (documentId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(documentId)
        ? prev.filter((id) => id !== documentId)
        : [...prev, documentId],
    );
  };

  const ensureSocket = useCallback(
    (conversationId: string): Promise<ChatSocket> => {
      if (
        socketRef.current &&
        socketRef.current.isOpen() &&
        socketConvIdRef.current === conversationId
      ) {
        return Promise.resolve(socketRef.current);
      }
      closeCurrentSocket();
      intentionalCloseRef.current = false;
      return new Promise((resolve, reject) => {
        const handleEvent = (ev: WsServerEvent) => {
          if (ev.event === "pong") return;
          if (ev.event === "title_updated") {
            setConversations((prev) =>
              prev.map((c) =>
                c.id === ev.data.conversation_id
                  ? { ...c, title: ev.data.title }
                  : c,
              ),
            );
            return;
          }

          setMessages((prev) => {
            if (prev.length === 0) return prev;
            const last = prev[prev.length - 1];
            if (last.role !== "assistant" || !last.isStreaming) return prev;

            const updated: ChatMessage = { ...last };
            switch (ev.event) {
              case "thinking":
                updated.liveThinking = (updated.liveThinking || "") + ev.data.text;
                break;
              case "thinking_done":
                updated.liveThinking = "";
                updated.steps = [...(updated.steps || []), ev.data];
                break;
              case "tool_start":
                updated.liveToolName = ev.data.name;
                updated.liveToolQuery =
                  typeof ev.data.args?.query === "string"
                    ? ev.data.args.query
                    : null;
                break;
              case "sources": {
                const existing = updated.sources || [];
                const seen = new Set(
                  existing.map((s: SourceCitation) => `${s.chunk_id}:${s.document_id}`),
                );
                const merged = [...existing];
                for (const s of ev.data.sources) {
                  const key = `${s.chunk_id}:${s.document_id}`;
                  if (!seen.has(key)) {
                    seen.add(key);
                    merged.push(s);
                  }
                }
                updated.sources = merged;
                break;
              }
              case "tool_end":
                updated.liveToolName = null;
                updated.liveToolQuery = null;
                updated.steps = [...(updated.steps || []), ev.data as AgentStep];
                break;
              case "token":
                updated.content += ev.data.text;
                break;
              case "done":
                updated.id = ev.data.message_id || updated.id;
                updated.steps = ev.data.steps;
                updated.sources = ev.data.sources;
                updated.isStreaming = false;
                updated.liveThinking = "";
                updated.liveToolName = null;
                updated.liveToolQuery = null;
                break;
              case "error":
                updated.isStreaming = false;
                setChatError(ev.data.detail);
                break;
            }
            return [...prev.slice(0, -1), updated];
          });

          if (ev.event === "done" || ev.event === "error") {
            setIsStreaming(false);
          }
        };

        const sock = openChatSocket(conversationId, {
          onEvent: handleEvent,
          onOpen: () => {
            if (!sock) {
              reject(new Error("Missing access token"));
              return;
            }
            socketRef.current = sock;
            socketConvIdRef.current = conversationId;
            resolve(sock);
          },
          onError: () => {
            setIsStreaming(false);
            setChatError("WebSocket connection error");
            reject(new Error("WebSocket connection error"));
          },
          onClose: () => {
            const wasIntentional = intentionalCloseRef.current;
            if (socketRef.current === sock) {
              socketRef.current = null;
              socketConvIdRef.current = null;
            }
            setIsStreaming(false);
            let droppedWhileStreaming = false;
            setMessages((prev) => {
              const hasStreaming = prev.some((m) => m.isStreaming);
              if (!hasStreaming) return prev;
              droppedWhileStreaming = true;
              return prev.map((m) =>
                m.isStreaming
                  ? {
                      ...m,
                      isStreaming: false,
                      liveThinking: "",
                      liveToolName: null,
                      liveToolQuery: null,
                    }
                  : m,
              );
            });
            if (droppedWhileStreaming) {
              setChatError(
                "Connection lost — please retry or check the backend.",
              );
            }
            if (
              !wasIntentional &&
              viewRef.current === "chat" &&
              activeConvIdRef.current === conversationId
            ) {
              if (reconnectTimerRef.current !== null) {
                clearTimeout(reconnectTimerRef.current);
              }
              reconnectTimerRef.current = setTimeout(() => {
                reconnectTimerRef.current = null;
                if (
                  viewRef.current === "chat" &&
                  activeConvIdRef.current === conversationId
                ) {
                  void ensureSocket(conversationId).catch(() => {
                    // will retry on next user action
                  });
                }
              }, 2000);
            }
          },
        });
        if (!sock) {
          reject(new Error("Missing access token"));
        }
      });
    },
    [closeCurrentSocket],
  );

  // Keep WebSocket connected proactively while a chat conversation is open.
  useEffect(() => {
    if (!user || view !== "chat" || !activeConversationId) return;
    void ensureSocket(activeConversationId).catch(() => {
      // handled on send / retry
    });
  }, [user, view, activeConversationId, ensureSocket]);

  const handleSend = async (question: string) => {
    if (!activeWorkspaceId) return;
    setChatError(null);

    let conversationId = activeConversationId;
    if (!conversationId) {
      const title = question.slice(0, 60);
      const created = await api.createConversation(activeWorkspaceId, title);
      setConversations((prev) => [created, ...prev]);
      conversationId = created.id;
      setActiveConversationId(created.id);
    }

    const now = new Date().toISOString();
    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      conversation_id: conversationId,
      role: "user",
      content: question,
      sources: [],
      created_at: now,
    };
    const assistantPlaceholder: ChatMessage = {
      id: `assistant-${Date.now()}`,
      conversation_id: conversationId,
      role: "assistant",
      content: "",
      steps: [],
      sources: [],
      created_at: now,
      isStreaming: true,
    };
    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);
    setIsStreaming(true);

    try {
      const sock = await ensureSocket(conversationId);
      sock.sendQuestion(question, selectedDocIds);
    } catch (err) {
      setIsStreaming(false);
      setChatError(err instanceof Error ? err.message : "Failed to send message");
    }
  };

  const handleCancel = () => {
    socketRef.current?.cancel();
    setIsStreaming(false);
  };

  const readyDocuments = useMemo(
    () => documents.filter((d) => d.status === "ready"),
    [documents],
  );

  const activeConversationTitle = useMemo(() => {
    if (!activeConversationId) return null;
    return conversations.find((c) => c.id === activeConversationId)?.title ?? null;
  }, [activeConversationId, conversations]);

  if (booting) {
    return (
      <div className="flex h-[100dvh] items-center justify-center bg-[var(--bg)] text-sm text-[var(--text-secondary)]">
        Loading PolyRAG...
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={() => void bootstrap()} />;
  }

  return (
    <div className="flex h-[100dvh] w-screen overflow-hidden bg-[var(--bg)] text-[var(--text)]">
      <Sidebar
        user={user}
        workspaces={workspaces}
        activeWorkspaceId={activeWorkspaceId}
        conversations={conversations}
        activeConversationId={activeConversationId}
        view={view}
        collapsed={sidebarCollapsed}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onToggleCollapse={() => setSidebarCollapsed((v) => !v)}
        onSelectView={(nextView) => {
          setView(nextView);
          setMobileSidebarOpen(false);
        }}
        onNewChat={handleNewChat}
        onSelectWorkspace={(id) => {
          setMobileSidebarOpen(false);
          void handleSelectWorkspace(id);
        }}
        onCreateWorkspace={handleCreateWorkspace}
        onDeleteWorkspace={handleDeleteWorkspace}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onDeleteConversation={handleDeleteConversation}
        onOpenSettings={() => {
          setMobileSidebarOpen(false);
          setSettingsOpen(true);
        }}
        onSignOut={handleSignOut}
      />

      {view === "library" ? (
        <LibraryView
          documents={documents}
          onOpenMobileSidebar={() => setMobileSidebarOpen(true)}
          onUploadFile={handleUploadFile}
          onAddUrl={handleAddUrl}
          onRetryDocument={handleRetryDocument}
          onDeleteDocument={handleDeleteDocument}
        />
      ) : (
        <div className="flex h-full min-w-0 flex-1 overflow-hidden">
          <ChatView
            title={activeConversationTitle}
            messages={messages}
            readyDocuments={readyDocuments}
            selectedDocumentIds={selectedDocIds}
            onOpenMobileSidebar={() => setMobileSidebarOpen(true)}
            onToggleDocument={handleToggleDocument}
            onClearDocuments={() => setSelectedDocIds([])}
            onUploadFile={handleUploadFile}
            onAddUrl={handleAddUrl}
            onSend={(q) => void handleSend(q)}
            onCancel={handleCancel}
            onSelectSource={setActiveSource}
            isStreaming={isStreaming}
            error={chatError}
          />
          <SourceDrawer
            source={activeSource}
            onClose={() => setActiveSource(null)}
            onOpenInLibrary={() => {
              setActiveSource(null);
              setView("library");
            }}
          />
        </div>
      )}

      <SettingsModal
        open={settingsOpen}
        user={user}
        onClose={() => setSettingsOpen(false)}
        onSignOut={handleSignOut}
      />
    </div>
  );
}
