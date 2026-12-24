import { useLayoutEffect, useMemo, useState } from "react";

import { SUPPORT_CUSTOMER_URL } from "../lib/config";

export type FlightSegment = {
  segment_id: string;
  flight_number: string;
  date: string;
  origin: string;
  destination: string;
  departure_time: string;
  arrival_time: string;
  seat: string;
  status: string;
};

export type TimelineEntry = {
  timestamp: string;
  kind: string;
  entry: string;
};

export type LoyaltyProgress = {
  current_tier: string;
  next_tier: string;
  points_earned: number;
  points_required: number;
  segments_flown: number;
  segments_required: number;
  renewal_date: string;
};

export type CustomerProfile = {
  scenario_date: string;
  customer_id: string;
  name: string;
  loyalty_status: string;
  loyalty_id: string;
  email: string;
  phone: string;
  home_airport: string;
  preferred_routes: string[];
  travel_summary: string;
  tier_benefits: string[];
  loyalty_progress: LoyaltyProgress;
  segments: FlightSegment[];
  bags_checked: number;
  meal_preference: string | null;
  special_assistance: string | null;
  timeline: TimelineEntry[];
  spotlight: string[];
};

type CustomerResponse = {
  customer: CustomerProfile;
};

async function loadProfile(threadId: string | null, signal: AbortSignal) {
  const url = threadId
    ? `${SUPPORT_CUSTOMER_URL}?thread_id=${encodeURIComponent(threadId)}`
    : SUPPORT_CUSTOMER_URL;
  const response = await fetch(url, { headers: { Accept: "application/json" }, signal });
  if (!response.ok) {
    throw new Error(`Failed to load customer context (${response.status})`);
  }
  const payload = (await response.json()) as CustomerResponse;
  return payload.customer;
}

type Result = {
  threadId: string | null;
  profile: CustomerProfile | null;
  error: string | null;
};

// Each visit gets its own loader, even when returning to the same thread.
export function createProfileLoader(
  threadId: string | null,
  display: (result: Result | null) => void
) {
  let request: AbortController | undefined;

  async function load() {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    display(null);
    try {
      const profile = await loadProfile(threadId, signal);
      if (!signal.aborted) display({ threadId, profile, error: null });
    } catch (error) {
      if (signal.aborted) return;
      const message = error instanceof Error ? error.message : String(error);
      display({ threadId, profile: null, error: message });
    }
  }

  return {
    start() {
      void load();
      return () => {
        request?.abort();
        request = undefined;
      };
    },
    refresh: () => (request ? load() : Promise.resolve()),
    setProfile: (profile: CustomerProfile, sourceThread: string) => {
      if (!request || threadId !== sourceThread) return;
      // The server already sent the new profile. Ignore the older snapshot.
      request.abort();
      display({ threadId, profile, error: null });
    },
  };
}

export function useCustomerContext(threadId: string | null) {
  const [result, setResult] = useState<Result | null>(null);
  const loader = useMemo(() => createProfileLoader(threadId, setResult), [threadId]);
  useLayoutEffect(() => loader.start(), [loader]);

  // Hide the last profile on the very first render of a new thread.
  const current = result?.threadId === threadId ? result : null;
  return {
    profile: current?.profile ?? null,
    loading: !current,
    error: current?.error ?? null,
    refresh: loader.refresh,
    setProfile: loader.setProfile,
  };
}
