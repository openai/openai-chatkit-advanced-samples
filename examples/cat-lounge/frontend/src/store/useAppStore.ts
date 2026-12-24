import { create } from "zustand";

import { CAT_STATE_API_URL, THEME_STORAGE_KEY } from "../lib/config";
import type { CatSpeechPayload, CatStatePayload } from "../lib/cat";
import { DEFAULT_CAT_STATE } from "../lib/cat";
import confetti from "canvas-confetti";

export type ColorScheme = "light" | "dark";

type SpeechState = (CatSpeechPayload & { id: number }) | null;

type AppState = {
  scheme: ColorScheme;
  setScheme: (scheme: ColorScheme) => void;
  setThreadId: (threadId: string | null) => Promise<void>;
  cat: CatStatePayload;
  speech: SpeechState;
  flashMessage: string | null;
  onEffect: (effect: { name: string; data?: Record<string, unknown> }) => void;
};

function getInitialScheme(): ColorScheme {
  if (typeof window === "undefined") {
    return "light";
  }
  const stored = window.localStorage.getItem(THEME_STORAGE_KEY) as ColorScheme | null;
  if (stored === "light" || stored === "dark") {
    return stored;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function syncSchemeWithDocument(scheme: ColorScheme) {
  if (typeof document === "undefined" || typeof window === "undefined") {
    return;
  }
  const root = document.documentElement;
  if (scheme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
  window.localStorage.setItem(THEME_STORAGE_KEY, scheme);
}

function celebrate(previous: CatStatePayload, cat: CatStatePayload) {
  if (typeof document === "undefined") return;
  if (previous.name === "Unnamed Cat" && cat.name !== previous.name) {
    void confetti({ particleCount: 50, spread: 100, origin: { y: 0.7 }, zIndex: 1000, scalar: 0.9 });
  }

  const happy = (state: CatStatePayload) =>
    state.energy === 10 && state.happiness === 10 && state.cleanliness === 10;
  if (!happy(previous) && happy(cat)) {
    const heart = confetti.shapeFromText({ text: "❤️", scalar: 2 });
    void confetti({
      scalar: 2,
      particleCount: 10,
      flat: true,
      gravity: 0.5,
      spread: 120,
      origin: { y: 0.7 },
      zIndex: 1000,
      shapes: [heart],
    });
  }
}

export const useAppStore = create<AppState>((set, get) => {
  let pending: AbortController | undefined;
  let messageTimer: ReturnType<typeof setTimeout> | undefined;
  const initialScheme = getInitialScheme();
  syncSchemeWithDocument(initialScheme);

  function showCat(cat: CatStatePayload) {
    const previous = get().cat;
    set({ cat });
    celebrate(previous, cat);
  }

  return {
    scheme: initialScheme,
    setScheme: (scheme) => {
      syncSchemeWithDocument(scheme);
      set({ scheme });
    },
    cat: DEFAULT_CAT_STATE,
    speech: null,
    flashMessage: null,
    setThreadId: async (threadId) => {
      if (get().cat.threadId === threadId) return;
      pending?.abort();
      clearTimeout(messageTimer);
      set({ cat: { ...DEFAULT_CAT_STATE, threadId }, speech: null, flashMessage: null });
      if (!threadId) return;

      pending = new AbortController();
      const { signal } = pending;
      try {
        const url = `${CAT_STATE_API_URL}/${encodeURIComponent(threadId)}`;
        const response = await fetch(url, { signal });
        if (!response.ok) throw new Error(`Failed to load cat state (${response.status})`);
        const { cat } = (await response.json()) as { cat?: CatStatePayload };
        if (!signal.aborted && cat?.threadId === threadId) showCat(cat);
      } catch (error) {
        if (!signal.aborted) console.error("Failed to fetch cat state", error);
      }
    },
    onEffect: ({ name, data = {} }) => {
      const cat = data.state as CatStatePayload | undefined;
      if (!cat?.threadId || cat.threadId !== get().cat.threadId) return;

      if (name === "update_cat_status") {
        // The server sent the full cat, so an earlier load is now obsolete.
        pending?.abort();
        showCat(cat);
        if (typeof data.flash !== "string" || !data.flash) return;
        set({ flashMessage: data.flash, speech: null });
      } else if (name === "cat_say" && typeof data.message === "string" && data.message) {
        set({ speech: { message: data.message, id: Date.now() }, flashMessage: null });
      } else {
        return;
      }
      clearTimeout(messageTimer);
      messageTimer = setTimeout(() => set({ speech: null, flashMessage: null }), 10_000);
    },
  };
});
