import { Mail, Phone } from "lucide-react";
import clsx from "clsx";
import { useRef, useState } from "react";
import type { ReactNode } from "react";

import type { CustomerProfile } from "../hooks/useCustomerContext";
import type { BookingDestinationCard, SupportView } from "../types/support";
import type { ChatKitInstance } from "./ChatKitPanel";
import { DEFAULT_DESTINATIONS } from "../lib/destinations";
import { IMAGE_ATTACHMENT_ACCEPT, MAX_UPLOAD_BYTES, MAX_UPLOAD_SIZE_MB } from "../lib/uploads";
import { DestinationIdeasShelf } from "./customer-context/DestinationIdeasShelf";
import { LoyaltyView } from "./customer-context/LoyaltyView";
import { formatDate } from "./customer-context/utils";
import { TripsView } from "./customer-context/TripsView";

type CustomerContextPanelProps = {
  profile: CustomerProfile | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  view: SupportView;
  onViewChange: (view: SupportView) => void;
  chatkit: ChatKitInstance | null;
};

const NAV_ITEMS: { id: SupportView; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "trips", label: "Trips" },
  { id: "loyalty", label: "Loyalty" },
];

export function CustomerContextPanel({
  profile,
  loading,
  error,
  onRetry,
  view,
  onViewChange,
  chatkit,
}: CustomerContextPanelProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  if (loading && !profile) {
    return (
      <section className="flex h-full flex-col gap-4 rounded-3xl border border-slate-200/60 bg-white/80 p-6 shadow-[0_45px_90px_-45px_rgba(15,23,42,0.5)] ring-1 ring-slate-200/60 backdrop-blur dark:border-slate-800/70 dark:bg-slate-900/70 dark:shadow-[0_45px_95px_-55px_rgba(15,23,42,0.85)] dark:ring-slate-800/60">
        <header>
          <h2 className="text-xl font-semibold text-slate-800 dark:text-slate-100">
            Customer profile
          </h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-300">
            Loading customer data…
          </p>
        </header>
        <div className="flex flex-1 items-center justify-center">
          <span className="text-sm text-slate-500 dark:text-slate-400">
            Fetching the latest itinerary and services…
          </span>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="flex h-full flex-col gap-4 rounded-3xl border border-rose-200 bg-rose-50/60 p-6 text-rose-700 shadow-sm dark:border-rose-900/60 dark:bg-rose-950/40 dark:text-rose-200">
        <header>
          <h2 className="text-xl font-semibold">Customer profile</h2>
        </header>
        <p className="text-sm">{error}</p>
        <button type="button" className="self-start text-sm font-medium underline" onClick={onRetry}>
          Retry
        </button>
      </section>
    );
  }

  if (!profile) {
    return (
      <section className="flex h-full flex-col gap-4 rounded-3xl border border-slate-200/60 bg-white/80 p-6 text-slate-600 shadow-[0_45px_90px_-45px_rgba(15,23,42,0.5)] ring-1 ring-slate-200/60 backdrop-blur dark:border-slate-800/70 dark:bg-slate-900/70 dark:text-slate-300 dark:shadow-[0_45px_95px_-55px_rgba(15,23,42,0.85)] dark:ring-slate-800/60">
        <header>
          <h2 className="text-xl font-semibold text-slate-800 dark:text-slate-100">
            Customer profile
          </h2>
        </header>
        <div className="flex flex-1 items-center justify-center">
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Start a chat to load the traveler&apos;s account context.
          </p>
        </div>
      </section>
    );
  }

  const inspirationDestinations = DEFAULT_DESTINATIONS;

  const attachDestinationImage = async (
    destination: BookingDestinationCard
  ) => {
    if (!chatkit) {
      setUploadError("Open the chat to attach inspiration.");
      return;
    }
    setUploadError(null);
    try {
      const file = await imageUrlToFile(
        destination.preview_data_url ?? destination.image_url,
        `${destination.name}.webp`
      );
      if (file.size > MAX_UPLOAD_BYTES) {
        setUploadError(
          `Choose an image up to ${MAX_UPLOAD_SIZE_MB} MB.`
        );
        return;
      }
      await chatkit.setComposerValue({
        text: `Let's explore flights to ${destination.name}.`,
        files: [file]
      });
      await chatkit.focusComposer();
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : "Unable to attach that destination.";
      setUploadError(message);
    }
  };

  const handleCustomUpload = async (file: File) => {
    if (!Object.hasOwn(IMAGE_ATTACHMENT_ACCEPT, file.type)) {
      setUploadError("Choose a PNG, JPEG or WebP image.");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setUploadError(
        `Choose an image up to ${MAX_UPLOAD_SIZE_MB} MB.`
      );
      return;
    }
    if (!chatkit) {
      setUploadError("Open the chat to attach inspiration.");
      return;
    }
    setUploadError(null);
    try {
      await chatkit.setComposerValue({
        text: "Book a flight to this destination.",
        files: [file]
      });
      await chatkit.focusComposer();
    } catch (uploadErr) {
      const message =
        uploadErr instanceof Error
          ? uploadErr.message
          : "Unable to attach that photo.";
      setUploadError(message);
    }
  };

  const headerContent = (
    <header className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.25em] text-blue-500 dark:text-blue-300">
            Demo · {formatDate(profile.scenario_date)}
          </p>
          <h2 className="text-2xl font-semibold text-slate-800 dark:text-slate-100">
            {profile.name}
          </h2>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-sm text-slate-600 dark:text-slate-300">
            <span className="inline-flex items-center gap-1.5">
              <Mail className="h-4 w-4" aria-hidden />
              {profile.email}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Phone className="h-4 w-4" aria-hidden />
              {profile.phone}
            </span>
          </div>
        </div>
        <div className="rounded-2xl border border-blue-200 bg-blue-50 px-4 py-2 text-sm font-medium text-blue-700 dark:border-blue-900/60 dark:bg-blue-950/30 dark:text-blue-200">
          {profile.loyalty_status} · {profile.loyalty_id}
        </div>
      </div>
      <nav className="flex flex-wrap gap-2 text-sm">
        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => onViewChange(item.id)}
            className={clsx(
              "rounded-full px-4 py-2 font-medium transition",
              view === item.id
                ? "bg-slate-900 text-white shadow-lg dark:bg-slate-100 dark:text-slate-900"
                : "bg-slate-100 text-slate-500 hover:text-slate-800 dark:bg-slate-900/70 dark:text-slate-400"
            )}
          >
            {item.label}
          </button>
        ))}
      </nav>
    </header>
  );

  let bodyContent: ReactNode = null;
  if (view === "trips") {
    bodyContent = <TripsView profile={profile} />;
  } else if (view === "loyalty") {
    bodyContent = <LoyaltyView profile={profile} />;
  }

  return (
    <section className="flex h-full flex-col overflow-hidden rounded-3xl border border-slate-200/60 bg-white/80 p-6 shadow-[0_45px_90px_-45px_rgba(15,23,42,0.5)] ring-1 ring-slate-200/60 backdrop-blur dark:border-slate-800/70 dark:bg-slate-900/70 dark:shadow-[0_45px_95px_-55px_rgba(15,23,42,0.85)] dark:ring-slate-800/60">
      {headerContent}
      <div className="mt-5 flex-1 overflow-y-auto pr-1 space-y-6">
        {bodyContent}
        {view === "overview" ? (
          <DestinationIdeasShelf
            destinations={inspirationDestinations}
            uploadError={uploadError}
            onAttachDestination={attachDestinationImage}
            fileInputRef={fileInputRef}
          />
        ) : null}
      </div>
      <input
        type="file"
        accept={Object.keys(IMAGE_ATTACHMENT_ACCEPT).join(",")}
        ref={fileInputRef}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (!file) {
            return;
          }
          void handleCustomUpload(file);
          event.target.value = "";
        }}
      />
    </section>
  );
}

async function imageUrlToFile(url: string, filename: string): Promise<File> {
  const response = await fetch(url);
  if (!response.ok) throw new Error("Unable to load the destination photo.");
  const blob = await response.blob();
  const mimeType = blob.type || "image/webp";
  return new File([blob], filename, { type: mimeType });
}
