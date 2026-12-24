import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";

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

export function useCustomerContext(threadId: string | null) {
  // Returning to a thread starts a new visit. Old callbacks must stay inactive.
  const visit = useMemo(() => ({ threadId }), [threadId]);
  const activeVisit = useRef<typeof visit | null>(null);
  const currentRequest = useRef<AbortController | null>(null);
  const [result, setResult] = useState<{
    visit: typeof visit;
    profile: CustomerProfile | null;
    error: string | null;
  } | null>(null);

  const fetchProfile = useCallback(() => {
    if (activeVisit.current !== visit) return Promise.resolve();
    currentRequest.current?.abort();
    const controller = new AbortController();
    currentRequest.current = controller;
    return loadProfile(visit.threadId, controller.signal)
      .then((profile) => {
        if (!controller.signal.aborted) setResult({ visit, profile, error: null });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const error = err instanceof Error ? err.message : String(err);
        setResult({ visit, profile: null, error });
      });
  }, [visit]);

  useLayoutEffect(() => {
    activeVisit.current = visit;
    void fetchProfile();
    return () => {
      activeVisit.current = null;
      currentRequest.current?.abort();
    };
  }, [visit, fetchProfile]);

  const refresh = useCallback(() => {
    if (activeVisit.current === visit) {
      setResult((previous) => (previous?.error ? null : previous));
    }
    return fetchProfile();
  }, [visit, fetchProfile]);

  const setProfile = useCallback((profile: CustomerProfile, sourceThread: string) => {
    if (activeVisit.current !== visit || sourceThread !== visit.threadId) return;
    currentRequest.current?.abort();
    setResult({ visit, profile, error: null });
  }, [visit]);

  const current = result?.visit === visit ? result : null;
  return {
    profile: current?.profile ?? null,
    loading: !current,
    error: current?.error ?? null,
    refresh,
    setProfile,
  };
}
