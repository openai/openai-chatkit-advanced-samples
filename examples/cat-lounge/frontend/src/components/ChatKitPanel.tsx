import { ChatKit, useChatKit } from "@openai/chatkit-react";
import clsx from "clsx";
import type { Command } from "@openai/chatkit";
import { useLayoutEffect, useMemo, useRef } from "react";

import {
  CHATKIT_API_DOMAIN_KEY,
  CHATKIT_API_URL,
  GREETING,
  STARTER_PROMPTS,
  getPlaceholder,
} from "../lib/config";
import { useAppStore } from "../store/useAppStore";

export type ChatKit = ReturnType<typeof useChatKit>;

type ChatKitPanelProps = {
  onChatKitReady: (chatkit: ChatKit) => void;
  className?: string;
};

const CARE_COMMAND: Command = {
  id: "care",
  label: "Care for the cat",
  description: "Feed, play with, or clean the cat",
  icon: "sparkle",
};

const commandMatchesQuery = (command: Command, query: string) => {
  const normalizedQuery = query.trim().toLowerCase();
  return (
    normalizedQuery.length === 0 ||
    command.id.toLowerCase().includes(normalizedQuery) ||
    command.label.toLowerCase().includes(normalizedQuery) ||
    command.description?.toLowerCase().includes(normalizedQuery)
  );
};

export function ChatKitPanel({
  onChatKitReady,
  className,
}: ChatKitPanelProps) {
  const chatkitRef = useRef<ReturnType<typeof useChatKit> | null>(null);

  // Select state
  const theme = useAppStore((state) => state.scheme);
  const setThreadId = useAppStore((state) => state.setThreadId);
  const cat = useAppStore((state) => state.cat);
  const onEffect = useAppStore((state) => state.onEffect);

  const careCommands = useMemo<Command[]>(
    () => [
      {
        id: "care-feed",
        label: "Feed the cat",
        description: `Restore energy (currently ${cat.energy}/10)`,
        icon: "sparkle",
      },
      {
        id: "care-play",
        label: "Play with the cat",
        description: `Boost happiness (currently ${cat.happiness}/10)`,
        icon: "confetti",
      },
      {
        id: "care-clean",
        label: "Clean the cat",
        description: `Improve cleanliness (currently ${cat.cleanliness}/10)`,
        icon: "check-circle",
      },
    ],
    [cat.cleanliness, cat.energy, cat.happiness]
  );

  const chatkit = useChatKit({
    api: { url: CHATKIT_API_URL, domainKey: CHATKIT_API_DOMAIN_KEY },
    theme: {
      density: "spacious",
      colorScheme: theme,
      color: {
        grayscale: {
          hue: 220,
          tint: 6,
          shade: theme === "dark" ? -1 : -4,
        },
        accent: {
          primary: theme === "dark" ? "#f1f5f9" : "#0f172a",
          level: 1,
        },
      },
      radius: "round",
    },
    startScreen: {
      greeting: GREETING,
      prompts: STARTER_PROMPTS,
    },
    composer: {
      placeholder: getPlaceholder(cat.name),
    },
    commands: {
      enabled: true,
      onSearch: (query) =>
        Promise.resolve(commandMatchesQuery(CARE_COMMAND, query) ? [CARE_COMMAND] : []),
      onSelect: async (command) => {
        switch (command.id) {
          case "care":
            return { type: "menu", commands: careCommands };
          case "care-feed":
            await chatkitRef.current?.sendUserMessage({
              text: "Please feed the cat something tasty.",
            });
            return;
          case "care-play":
            await chatkitRef.current?.sendUserMessage({
              text: "Please play with the cat using a fun toy.",
            });
            return;
          case "care-clean":
            await chatkitRef.current?.sendUserMessage({
              text: "Please clean and freshen up the cat.",
            });
            return;
        }
      },
    },
    threadItemActions: {
      feedback: false,
    },
    widgets: {
      onAction: async (action) => {
        if (action.type === "cats.more_names") {
          await chatkitRef.current?.sendUserMessage({ text: "More name suggestions, please" });
        }
      },
    },
    onThreadChange: ({ threadId }) => void setThreadId(threadId),
    onError: ({ error }) => {
      // ChatKit handles displaying the error to the user
      console.error("ChatKit error", error);
    },
    onReady: () => {
      onChatKitReady?.(chatkit);
    },
    onEffect,
  });
  useLayoutEffect(() => {
    chatkitRef.current = chatkit;
  }, [chatkit]);

  return (
    <div className={clsx("relative min-h-80 w-full overflow-hidden", className)}>
      <ChatKit control={chatkit.control} className="block h-full w-full" />
    </div>
  );
}
