"use client";

import {
  FolderPlus,
  Library,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  Trash2,
  X,
} from "lucide-react";
import React, { useMemo, useState } from "react";
import type { Conversation, User, Workspace } from "@/lib/types";

interface SidebarProps {
  user: User;
  workspaces: Workspace[];
  activeWorkspaceId: string | null;
  conversations: Conversation[];
  activeConversationId: string | null;
  view: "chat" | "library";
  collapsed: boolean;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
  onToggleCollapse: () => void;
  onSelectView: (view: "chat" | "library") => void;
  onNewChat: () => void;
  onSelectWorkspace: (workspaceId: string) => void;
  onCreateWorkspace: (name: string) => Promise<void>;
  onDeleteWorkspace: (workspaceId: string) => Promise<void>;
  onSelectConversation: (conversationId: string) => void;
  onDeleteConversation: (conversationId: string) => Promise<void>;
  onOpenSettings: () => void;
  onSignOut: () => void;
}

export function Sidebar({
  user,
  workspaces,
  activeWorkspaceId,
  conversations,
  activeConversationId,
  view,
  collapsed,
  mobileOpen = false,
  onCloseMobile,
  onToggleCollapse,
  onSelectView,
  onNewChat,
  onSelectWorkspace,
  onCreateWorkspace,
  onDeleteWorkspace,
  onSelectConversation,
  onDeleteConversation,
  onOpenSettings,
  onSignOut,
}: SidebarProps) {
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [creatingWorkspace, setCreatingWorkspace] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);

  const filteredConversations = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter((c) => c.title.toLowerCase().includes(q));
  }, [conversations, query]);

  const handleWorkspaceSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = newWorkspaceName.trim();
    if (!trimmed) return;
    await onCreateWorkspace(trimmed);
    setNewWorkspaceName("");
    setCreatingWorkspace(false);
  };

  const initial = (user.email[0] || "U").toUpperCase();

  const fullSidebarContent = (isMobileDrawer: boolean) => (
    <>
      {/* Top bar */}
      <div className="flex items-center justify-between px-3 pt-3 pb-2">
        <div className="flex items-center gap-1.5">
          {isMobileDrawer ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close sidebar"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              <X size={17} />
            </button>
          ) : (
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse sidebar"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              <PanelLeftClose size={17} />
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              setSearchOpen((v) => !v);
              setQuery("");
            }}
            aria-label="Search chats"
            className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
          >
            <Search size={16} />
          </button>
        </div>
        <span className="text-xs font-semibold tracking-tight text-[var(--text-secondary)]">
          PolyRAG
        </span>
      </div>

      {searchOpen && (
        <div className="px-3 pb-2">
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter chats..."
            className="w-full rounded-xl border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5 text-xs text-[var(--text)] outline-none focus:border-[var(--border-strong)]"
          />
        </div>
      )}

      {/* Primary actions */}
      <div className="space-y-1 px-2.5">
        <button
          type="button"
          onClick={onNewChat}
          className="flex w-full items-center gap-2.5 rounded-full border border-[var(--border)] bg-[var(--bg-elevated)] px-3 py-2 text-sm font-medium text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
        >
          <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[var(--accent-blue)] text-white">
            <Plus size={13} strokeWidth={2.5} />
          </span>
          New chat
        </button>

        <button
          type="button"
          onClick={() => onSelectView("library")}
          className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition ${
            view === "library"
              ? "bg-[var(--bg-active)] font-medium text-[var(--text)]"
              : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
          }`}
        >
          <Library size={16} />
          Library
        </button>
      </div>

      {/* Scrollable workspaces & chats */}
      <div className="mt-4 flex-1 overflow-y-auto px-2.5">
        {/* Workspaces */}
        <div className="mb-1 flex items-center justify-between px-2">
          <span className="text-[11px] font-medium text-[var(--text-muted)]">
            Workspaces
          </span>
        </div>
        <div className="space-y-0.5">
          {workspaces.map((ws) => {
            const active = ws.id === activeWorkspaceId;
            return (
              <div
                key={ws.id}
                className={`group flex items-center justify-between rounded-xl px-2.5 py-1.5 text-sm transition ${
                  active
                    ? "bg-[var(--bg-active)] font-medium text-[var(--text)]"
                    : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectWorkspace(ws.id)}
                  className="flex-1 truncate text-start"
                >
                  {ws.name}
                </button>
                {workspaces.length > 1 && (
                  <button
                    type="button"
                    onClick={() => onDeleteWorkspace(ws.id)}
                    aria-label={`Delete workspace ${ws.name}`}
                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] hover:text-[var(--danger)] sm:hidden sm:group-hover:flex"
                  >
                    <Trash2 size={13} />
                  </button>
                )}
              </div>
            );
          })}

          {creatingWorkspace ? (
            <form onSubmit={handleWorkspaceSubmit} className="mt-1 px-1">
              <input
                type="text"
                autoFocus
                value={newWorkspaceName}
                onChange={(e) => setNewWorkspaceName(e.target.value)}
                onBlur={() => {
                  if (!newWorkspaceName.trim()) setCreatingWorkspace(false);
                }}
                placeholder="Workspace name..."
                className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg)] px-2.5 py-1 text-xs text-[var(--text)] outline-none"
              />
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setCreatingWorkspace(true)}
              className="flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-xs text-[var(--text-secondary)] transition hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              <FolderPlus size={14} />
              New workspace
            </button>
          )}
        </div>

        {/* Chats */}
        <div className="mt-5 mb-1 px-2">
          <span className="text-[11px] font-medium text-[var(--text-muted)]">
            Chats
          </span>
        </div>
        <div className="space-y-0.5 pb-4">
          {filteredConversations.length === 0 ? (
            <p className="px-2.5 py-2 text-xs text-[var(--text-muted)]">
              No chats yet
            </p>
          ) : (
            filteredConversations.map((convo) => {
              const active = view === "chat" && convo.id === activeConversationId;
              return (
                <div
                  key={convo.id}
                  className={`group flex items-center justify-between rounded-xl px-2.5 py-1.5 text-sm transition ${
                    active
                      ? "bg-[var(--bg-active)] font-medium text-[var(--text)]"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
                  }`}
                >
                  <button
                    type="button"
                    dir="auto"
                    onClick={() => onSelectConversation(convo.id)}
                    className="flex-1 truncate text-start"
                  >
                    {convo.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => onDeleteConversation(convo.id)}
                    aria-label={`Delete chat ${convo.title}`}
                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] hover:text-[var(--danger)] sm:hidden sm:group-hover:flex"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* Bottom user pill */}
      <div className="relative border-t border-[var(--border)] p-2.5">
        {menuOpen && (
          <>
            <div
              className="fixed inset-0 z-10"
              onClick={() => setMenuOpen(false)}
            />
            <div className="absolute bottom-14 start-2.5 end-2.5 z-20 rounded-2xl border border-[var(--border)] bg-[var(--bg-elevated)] p-1.5 shadow-[var(--shadow)]">
              <div className="border-b border-[var(--border)] px-3 py-2">
                <p className="truncate text-xs font-medium text-[var(--text)]">
                  {user.email}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onOpenSettings();
                }}
                className="mt-1 flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm text-[var(--text)] hover:bg-[var(--bg-hover)]"
              >
                <Settings size={15} />
                Settings
              </button>
              <button
                type="button"
                onClick={() => {
                  setMenuOpen(false);
                  onSignOut();
                }}
                className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm text-[var(--danger)] hover:bg-[var(--bg-hover)]"
              >
                <LogOut size={15} />
                Sign out
              </button>
            </div>
          </>
        )}

        <button
          type="button"
          onClick={() => setMenuOpen((v) => !v)}
          className="flex w-full items-center gap-2.5 rounded-full px-2 py-1.5 transition hover:bg-[var(--bg-hover)]"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-xs font-semibold text-[var(--accent-fg)]">
            {initial}
          </span>
          <span className="truncate text-sm text-[var(--text)]">
            {user.email.split("@")[0]}
          </span>
        </button>
      </div>
    </>
  );

  return (
    <>
      {/* Mobile overlay drawer */}
      {mobileOpen && (
        <>
          <div
            className="fixed inset-0 z-30 bg-black/40 md:hidden"
            onClick={onCloseMobile}
          />
          <aside className="fixed inset-y-0 start-0 z-40 flex h-full w-72 max-w-[85vw] flex-col border-e border-[var(--border)] bg-[var(--bg-sidebar)] shadow-xl select-none md:hidden">
            {fullSidebarContent(true)}
          </aside>
        </>
      )}

      {/* Desktop sidebar */}
      {collapsed ? (
        <aside className="hidden h-full w-14 shrink-0 flex-col items-center border-e border-[var(--border)] bg-[var(--bg-sidebar)] py-3 md:flex">
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label="Expand sidebar"
            className="flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
          >
            <PanelLeftOpen size={18} />
          </button>
          <button
            type="button"
            onClick={onNewChat}
            aria-label="New chat"
            className="mt-3 flex h-9 w-9 items-center justify-center rounded-full bg-[var(--accent-blue)] text-white hover:opacity-90"
          >
            <Plus size={18} />
          </button>
          <button
            type="button"
            onClick={() => onSelectView("library")}
            aria-label="Library"
            className={`mt-2 flex h-9 w-9 items-center justify-center rounded-xl transition ${
              view === "library"
                ? "bg-[var(--bg-active)] text-[var(--text)]"
                : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
            }`}
          >
            <Library size={18} />
          </button>
          <div className="mt-auto">
            <button
              type="button"
              onClick={onOpenSettings}
              aria-label="Settings"
              className="flex h-9 w-9 items-center justify-center rounded-xl text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
            >
              <Settings size={17} />
            </button>
          </div>
        </aside>
      ) : (
        <aside className="hidden h-full w-64 shrink-0 flex-col border-e border-[var(--border)] bg-[var(--bg-sidebar)] select-none md:flex">
          {fullSidebarContent(false)}
        </aside>
      )}
    </>
  );
}
