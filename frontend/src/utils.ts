export function formatDays(days: number | null | undefined): string {
  if (days === null || days === undefined) return "No burn";
  if (days >= 90) return "90+ days";
  return `${days.toFixed(1)}d`;
}

export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: value >= 100 ? 0 : 2,
  }).format(value);
}

export function badgeClassForStatus(status: string): string {
  const s = status.toLowerCase();
  if (s === "critical" || s === "expired" || s === "immediate" || s === "blocking" || s === "rejected") {
    return "badge badge-critical";
  }
  if (s === "high" || s === "low" || s === "at_risk" || s === "warning" || s === "pending" || s === "edited") {
    return "badge badge-high";
  }
  if (s === "medium" || s === "scheduled" || s === "info" || s === "proposed") {
    return "badge badge-medium";
  }
  if (s === "surplus" || s === "executed") {
    return "badge badge-surplus";
  }
  if (s === "healthy" || s === "safe" || s === "positive" || s === "normal" || s === "approved") {
    return "badge badge-healthy";
  }
  return "badge badge-muted";
}

export function humanizeCode(code: string): string {
  return code.replace(/_/g, " ");
}
