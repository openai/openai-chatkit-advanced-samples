import { create } from "zustand";

import { X_UNIT, Y_UNIT, type MetroMap } from "../lib/map";
import type { ReactFlowInstance } from "@xyflow/react";

type InteractionMode = "select" | "pan";

type MapState = {
  map: MetroMap | null;
  setMap: (map: MetroMap | null) => void;
  reactFlow: ReactFlowInstance | null;
  setReactFlow: (instance: ReactFlowInstance | null) => void;
  fitView: () => void;
  focusStation: (stationId: string, map?: MetroMap) => void;
  locationSelectLineId: string | null;
  setLocationSelectLineId: (lineId: string | null) => void;
  clearLocationSelectMode: () => void;
  selectedStationId: string | null;
  selectedStationIds: string[];
  setSelectedStationId: (stationId: string | null) => void;
  setSelectedStationIds: (stationIds: string[]) => void;
  interactionLocked: boolean;
  lockInteraction: () => void;
  unlockInteraction: () => void;
  interactionMode: InteractionMode;
  setInteractionMode: (mode: InteractionMode) => void;
};

export const useMapStore = create<MapState>((set, get) => ({
  map: null,
  setMap: (map) => {
    // Stations can only be added. Ignore older responses that arrive late.
    if (map && map.stations.length < (get().map?.stations.length ?? 0)) return;
    set({ map });
  },
  reactFlow: null,
  setReactFlow: (instance) => set({ reactFlow: instance }),
  fitView: () => {
    const instance = get().reactFlow;
    if (!instance) return;
    void instance.fitView({
      padding: "10%",
      maxZoom: 1.4,
      duration: 800,
    });
  },
  focusStation: (stationId, currentMap) => {
    const instance = get().reactFlow;
    const map = currentMap ?? get().map;
    if (!instance || !map) return;

    const station = map.stations.find((entry) => entry.id === stationId);
    if (!station) return;

    set({ selectedStationId: stationId, selectedStationIds: stationId ? [stationId] : [] });

    const x = station.x * X_UNIT;
    const y = station.y * Y_UNIT;
    const zoom = Math.max(1.05, Math.min(1.3, instance.getZoom() + 0.1));

    void instance.setCenter(x, y, { zoom, duration: 800 });
  },
  locationSelectLineId: null,
  setLocationSelectLineId: (lineId) => {
    set({ locationSelectLineId: lineId, selectedStationId: null, selectedStationIds: [] });
    if (lineId) {
      get().fitView();
    }
  },
  clearLocationSelectMode: () => {
    if (get().locationSelectLineId !== null) get().setLocationSelectLineId(null);
  },
  selectedStationId: null,
  selectedStationIds: [],
  setSelectedStationId: (stationId) =>
    set({
      selectedStationId: stationId,
      selectedStationIds: stationId ? [stationId] : [],
    }),
  setSelectedStationIds: (stationIds) =>
    set({
      selectedStationIds: stationIds,
      selectedStationId: stationIds[0] ?? null,
    }),
  interactionLocked: false,
  lockInteraction: () => set({ interactionLocked: true }),
  unlockInteraction: () => set({ interactionLocked: false }),
  interactionMode: "select",
  setInteractionMode: (mode) => {
    if (mode === get().interactionMode) return;
    set({ interactionMode: mode, selectedStationId: null, selectedStationIds: [] });
  },
}));
