export function formatDate(value: string): string {
  try {
    return new Date(value).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      // Date-only strings parse at midnight UTC. Keep their calendar day.
      timeZone: /^\d{4}-\d{2}-\d{2}$/.test(value) ? "UTC" : undefined,
    });
  } catch {
    return value;
  }
}

