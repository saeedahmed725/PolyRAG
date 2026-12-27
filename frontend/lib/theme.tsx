"use client";

import React, { createContext, useContext, useEffect, useState } from "react";

export type ThemeMode = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";
export type DirectionMode = "auto" | "rtl" | "ltr";

interface ThemeContextValue {
  theme: ThemeMode;
  resolvedTheme: ResolvedTheme;
  setTheme: (mode: ThemeMode) => void;
  direction: DirectionMode;
  setDirection: (dir: DirectionMode) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

const THEME_KEY = "polyrag_theme";
const DIR_KEY = "polyrag_dir";

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>("light");
  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>("light");
  const [direction, setDirectionState] = useState<DirectionMode>("auto");

  useEffect(() => {
    const savedTheme = window.localStorage.getItem(THEME_KEY) as ThemeMode | null;
    if (savedTheme === "light" || savedTheme === "dark" || savedTheme === "system") {
      setThemeState(savedTheme);
    }
    const savedDir = window.localStorage.getItem(DIR_KEY) as DirectionMode | null;
    if (savedDir === "auto" || savedDir === "rtl" || savedDir === "ltr") {
      setDirectionState(savedDir);
    }
  }, []);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const next: ResolvedTheme =
        theme === "system" ? (mq.matches ? "dark" : "light") : theme;
      setResolvedTheme(next);
      document.documentElement.setAttribute("data-theme", next);
    };
    apply();
    if (theme === "system") {
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
  }, [theme]);

  useEffect(() => {
    if (direction === "auto") {
      document.documentElement.removeAttribute("dir");
    } else {
      document.documentElement.setAttribute("dir", direction);
    }
  }, [direction]);

  const setTheme = (mode: ThemeMode) => {
    setThemeState(mode);
    window.localStorage.setItem(THEME_KEY, mode);
  };

  const setDirection = (dir: DirectionMode) => {
    setDirectionState(dir);
    window.localStorage.setItem(DIR_KEY, dir);
  };

  return (
    <ThemeContext.Provider
      value={{ theme, resolvedTheme, setTheme, direction, setDirection }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used inside ThemeProvider");
  }
  return ctx;
}
