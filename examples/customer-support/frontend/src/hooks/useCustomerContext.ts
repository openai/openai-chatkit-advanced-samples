import { useCallback, useEffect, useRef, useState } from "react";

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
  const [result, setResult] = useState<{
    threadId: string | null;
    profile: CustomerProfile | null;
    error: string | null;
  } | null>(null);
  const currentRequest = useRef<AbortController | null>(null);

  const fetchProfile = useCallback(() => {
    currentRequest.current?.abort();
    const controller = new AbortController();
    currentRequest.current = controller;
    return loadProfile(threadId, controller.signal)
      .then((profile) => {
        if (!controller.signal.aborted) setResult({ threadId, profile, error: null });
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const error = err instanceof Error ? err.message : String(err);
        setResult({ threadId, profile: null, error });
      });
  }, [threadId]);

  useEffect(() => {
    void fetchProfile();
    return () => currentRequest.current?.abort();
  }, [fetchProfile]);

  const applyProfileUpdate = useCallback((profile: CustomerProfile) => {
    currentRequest.current?.abort();
    setResult({ threadId, profile, error: null });
  }, [threadId]);

  const current = result?.threadId === threadId ? result : null;
  return {
    profile: current?.profile ?? null,
    loading: !current,
    error: current?.error ?? null,
    refresh: fetchProfile,
    setProfile: applyProfileUpdate,
  };
}
