// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { vi, it, expect, beforeEach, afterEach } from "vitest";

import { ChatKitPanel } from "./ChatKitPanel";
import { useAppStore } from "../store/useAppStore";
import { DEFAULT_CAT_STATE } from "../lib/cat";

type Options = {
  widgets: {
    onAction: (action: { type: string }, item: { id: string }) => Promise<void>;
  };
  onEffect: (event: { name: string; data: Record<string, unknown> }) => void;
};

const chat = vi.hoisted(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  return {
    sendCustomAction: vi.fn<() => Promise<void>>(),
    useChatKit: vi.fn<(opts: Options) => unknown>(),
  };
});

vi.mock("@openai/chatkit-react", () => ({
  ChatKit: () => null,
  useChatKit: chat.useChatKit,
}));
vi.mock("canvas-confetti", () => ({ default: vi.fn() }));

let root: Root;
const state = useAppStore.getState;
const options = () => chat.useChatKit.mock.lastCall![0];
const cat = (threadId: string) => ({
  ...DEFAULT_CAT_STATE,
  threadId,
  name: "Cat " + threadId,
});

beforeEach(async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(Response.json({ cat: cat(url.split("/").pop()!) })),
    ),
  );
  chat.useChatKit.mockReturnValue(chat);
  root = createRoot(document.createElement("div"));
  useAppStore.setState({ threadId: "A", cat: cat("A") });
  await act<void>(() => root.render(<ChatKitPanel onChatKitReady={vi.fn()} />));
});

afterEach(async () => {
  await act<void>(() => root.unmount());
  state().setThreadId(null);
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

it("ignores both the state and the flash from another thread", async () => {
  await act<void>(() => state().setThreadId("B"));
  await act<void>(() =>
    options().onEffect({
      name: "update_cat_status",
      data: { state: cat("A"), flash: "A was fed" },
    }),
  );
  expect(state().cat.name).toBe("Cat B");
  expect(state().flashMessage).toBeNull();
});

it("ignores speech from a different cat", async () => {
  await act<void>(() => state().setThreadId("B"));
  await act<void>(() =>
    options().onEffect({
      name: "cat_say",
      data: { state: cat("A"), message: "A meows" },
    }),
  );
  expect(state().speech).toBeNull();
});

it("displays matching status and speech effects", async () => {
  await act<void>(() =>
    options().onEffect({
      name: "update_cat_status",
      data: { state: { ...cat("A"), energy: 9 }, flash: "A was fed" },
    }),
  );
  expect(state().cat.energy).toBe(9);
  expect(state().flashMessage).toBe("A was fed");
  await act<void>(() =>
    options().onEffect({
      name: "cat_say",
      data: { state: cat("A"), message: "A meows" },
    }),
  );
  expect(state().speech?.message).toBe("A meows");
});

it("does not refresh or announce a rename in the next thread", async () => {
  let release!: () => void;
  chat.sendCustomAction.mockReturnValueOnce(
    new Promise<void>((resolve) => {
      release = resolve;
    }),
  );
  const pending = options().widgets.onAction(
    { type: "cats.select_name" },
    { id: "widget" },
  );
  await act<void>(() => state().setThreadId("B"));
  await act(async () => {
    release();
    await pending;
  });
  expect(fetch).toHaveBeenCalledOnce();
  expect(state().cat.name).toBe("Cat B");
  expect(state().flashMessage).toBeNull();
});

it("announces the new name in the active thread", async () => {
  chat.sendCustomAction.mockResolvedValueOnce(undefined);
  await act(() =>
    options().widgets.onAction({ type: "cats.select_name" }, { id: "widget" }),
  );
  expect(state().flashMessage).toBe("Now called Cat A");
});
