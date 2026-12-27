"use client";

import { LogOut, Monitor, Moon, Palette, Sun, User as UserIcon, X } from "lucide-react";
import React, { useState } from "react";
import { type DirectionMode, type ThemeMode, useTheme } from "@/lib/theme";
import type { User } from "@/lib/types";

interface SettingsModalProps {
  open: boolean;
  user: User;
  onClose: () => void;
  onSignOut: () => void;
}

export function SettingsModal({ open, user, onClose, onSignOut }: SettingsModalProps) {
  const { theme, setTheme, direction, setDirection } = useTheme();
  const [tab, setTab] = useState<"account" | "appearance">("account");

  if (!open) return null;

  const themeOptions: { value: ThemeMode; label: string; icon: React.ReactNode }[] = [
    { value: "light", label: "Light", icon: <Sun size={16} /> },
    { value: "dark", label: "Dark", icon: <Moon size={16} /> },
    { value: "system", label: "System", icon: <Monitor size={16} /> },
  ];

  const dirOptions: { value: DirectionMode; label: string }[] = [
    { value: "auto", label: "Auto (per message)" },
    { value: "rtl", label: "RTL (Arabic)" },
    { value: "ltr", label: "LTR (English)" },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[2px]">
      <div className="relative flex h-[420px] w-full max-w-2xl overflow-hidden rounded-3xl border border-[var(--border)] bg-[var(--bg-elevated)] shadow-[var(--shadow)]">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close settings"
          className="absolute top-4 end-4 z-10 flex h-8 w-8 items-center justify-center rounded-full text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text)]"
        >
          <X size={16} />
        </button>

        {/* Left nav */}
        <nav className="w-48 shrink-0 border-e border-[var(--border)] bg-[var(--bg-sidebar)] p-4">
          <h2 className="mb-4 px-2 text-sm font-semibold text-[var(--text)]">
            Settings
          </h2>
          <div className="space-y-1">
            <button
              type="button"
              onClick={() => setTab("account")}
              className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition ${
                tab === "account"
                  ? "bg-[var(--bg-active)] font-medium text-[var(--text)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <UserIcon size={15} />
              Account
            </button>
            <button
              type="button"
              onClick={() => setTab("appearance")}
              className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition ${
                tab === "appearance"
                  ? "bg-[var(--bg-active)] font-medium text-[var(--text)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
              }`}
            >
              <Palette size={15} />
              Appearance
            </button>
          </div>
        </nav>

        {/* Right content */}
        <div className="flex-1 overflow-y-auto p-6">
          {tab === "account" ? (
            <div>
              <h3 className="text-base font-semibold text-[var(--text)]">Account</h3>
              <div className="mt-5 flex items-center justify-between rounded-2xl border border-[var(--border)] p-4">
                <div className="flex items-center gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[var(--accent)] text-sm font-semibold text-[var(--accent-fg)]">
                    {(user.email[0] || "U").toUpperCase()}
                  </span>
                  <div>
                    <p className="text-sm font-medium text-[var(--text)]">
                      {user.email.split("@")[0]}
                    </p>
                    <p className="text-xs text-[var(--text-secondary)]">{user.email}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onSignOut();
                  }}
                  className="flex items-center gap-1.5 rounded-full border border-[var(--border)] px-3.5 py-1.5 text-xs font-medium text-[var(--text)] transition hover:bg-[var(--bg-hover)]"
                >
                  <LogOut size={13} />
                  Sign out
                </button>
              </div>
              <div className="mt-4 flex items-center justify-between border-b border-[var(--border)] py-3 text-sm">
                <span className="text-[var(--text-secondary)]">Member since</span>
                <span className="text-[var(--text)]">
                  {new Date(user.created_at).toLocaleDateString()}
                </span>
              </div>
            </div>
          ) : (
            <div>
              <h3 className="text-base font-semibold text-[var(--text)]">
                Appearance
              </h3>
              <div className="mt-5">
                <p className="mb-2.5 text-xs font-medium text-[var(--text-secondary)]">
                  Theme
                </p>
                <div className="grid grid-cols-3 gap-2.5">
                  {themeOptions.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setTheme(opt.value)}
                      className={`flex flex-col items-center gap-2 rounded-2xl border p-3.5 text-xs font-medium transition ${
                        theme === opt.value
                          ? "border-[var(--accent)] bg-[var(--bg-surface)] text-[var(--text)]"
                          : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      {opt.icon}
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="mt-6">
                <p className="mb-2.5 text-xs font-medium text-[var(--text-secondary)]">
                  Layout direction
                </p>
                <div className="grid grid-cols-3 gap-2.5">
                  {dirOptions.map((opt) => (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setDirection(opt.value)}
                      className={`rounded-2xl border px-3 py-2.5 text-xs font-medium transition ${
                        direction === opt.value
                          ? "border-[var(--accent)] bg-[var(--bg-surface)] text-[var(--text)]"
                          : "border-[var(--border)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
