import tokyoImageUrl from "../assets/tokyo.webp";
import santoriniImageUrl from "../assets/santorini.webp";
import parisImageUrl from "../assets/paris.webp";
import type { BookingDestinationCard } from "../types/support";

export const DEFAULT_DESTINATIONS: BookingDestinationCard[] = [
  {
    id: "tokyo",
    name: "Tokyo",
    headline: "Shibuya light trails & Daikanyama studios",
    description:
      "Jordan keeps pinning midnight art residencies around Omotesandō and ramen crawls for inspo.",
    airport: "HND",
    season: "Spring bloom · April",
    image_url: tokyoImageUrl,
    accent: "#fb7185",
  },
  {
    id: "santorini",
    name: "Santorini",
    headline: "Cycladic galleries & cliffside studios",
    description:
      "Matches the loyalty offer Jordan saved for Mediterranean design tours with sea-view suites.",
    airport: "JTR",
    season: "Shoulder summer · September",
    image_url: santoriniImageUrl,
    accent: "#0ea5e9",
  },
  {
    id: "paris",
    name: "Paris",
    headline: "Left Bank ateliers & Seine-side salons",
    description:
      "Their concierge dossier includes couture previews and jazz picnics leading into Bastille week.",
    airport: "CDG",
    season: "Early summer · June",
    image_url: parisImageUrl,
    accent: "#facc15",
  },
];
