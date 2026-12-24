import { ChatKit, useChatKit } from "@openai/chatkit-react";
import type { StartScreenPrompt } from "@openai/chatkit";

import type { CustomerProfile } from "../hooks/useCustomerContext";
import type { ColorScheme } from "../hooks/useColorScheme";
import {
  SUPPORT_CHATKIT_API_DOMAIN_KEY,
  SUPPORT_CHATKIT_API_URL,
} from "../lib/config";
import { IMAGE_ATTACHMENT_ACCEPT, MAX_UPLOAD_BYTES } from "../lib/uploads";

export type ChatKitInstance = ReturnType<typeof useChatKit>;

type ChatKitPanelProps = {
  theme: ColorScheme;
  greeting: string;
  prompts: StartScreenPrompt[];
  onThreadChange: (threadId: string | null) => void;
  onProfileUpdate: (profile: CustomerProfile, threadId: string) => void;
  onChatKitReady?: (chatkit: ChatKitInstance) => void;
};

export function ChatKitPanel({
  theme,
  greeting,
  prompts,
  onThreadChange,
  onProfileUpdate,
  onChatKitReady,
}: ChatKitPanelProps) {
  const chatkit = useChatKit({
    api: {
      url: SUPPORT_CHATKIT_API_URL,
      domainKey: SUPPORT_CHATKIT_API_DOMAIN_KEY,
      uploadStrategy: { type: "two_phase" },
    },
    theme: {
      colorScheme: theme,
      color: {
        grayscale: {
          hue: 220,
          tint: 6,
          shade: theme === "dark" ? -1 : -4,
        },
        accent: {
          primary: theme === "dark" ? "#f8fafc" : "#0f172a",
          level: 1,
        },
      },
      radius: "round",
    },
    startScreen: {
      greeting,
      prompts,
    },
    composer: {
      placeholder: "Ask the concierge a question",
      attachments: {
        enabled: true,
        maxSize: MAX_UPLOAD_BYTES,
        accept: IMAGE_ATTACHMENT_ACCEPT,
      },
      dictation: { enabled: true },
    },
    threadItemActions: {
      feedback: false,
    },
    onThreadChange: ({ threadId }) => {
      onThreadChange(threadId ?? null);
    },
    onError: ({ error }) => {
      console.error("ChatKit error", error);
    },
    onReady: () => {
      onChatKitReady?.(chatkit);
    },
    onEffect: ({ name, data }) => {
      if (name === "customer_profile/update" && data?.profile && typeof data.threadId === "string") {
        onProfileUpdate(data.profile as CustomerProfile, data.threadId);
      }
    },
  });

  return (
    <div className="relative h-full w-full overflow-hidden border border-slate-200/60 bg-white shadow-card dark:border-slate-800/70 dark:bg-slate-900">
      <ChatKit control={chatkit.control} className="block h-full w-full" />
    </div>
  );
}
