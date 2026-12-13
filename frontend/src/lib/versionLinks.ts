// Links that open a chosen analysis / strategy version on the matter page. The latest version is
// the default, so its number is left out of the URL (no stale links after a new run).

export function versionHref(
  analysis: number | null,
  strategy: number | null,
  latest: { analysis: number | null; strategy: number | null },
): string {
  const params = new URLSearchParams({ tab: "analysis" });
  if (analysis !== null && analysis !== latest.analysis) params.set("av", String(analysis));
  if (strategy !== null && strategy !== latest.strategy) params.set("sv", String(strategy));
  return `?${params.toString()}`;
}

/** ?av= / ?sv= from the page's search params: a positive integer or null. */
export function versionParam(value: string | undefined): number | null {
  if (!value || !/^\d{1,6}$/.test(value)) return null;
  const parsed = Number(value);
  return parsed >= 1 ? parsed : null;
}

/** Opens exactly these versions, whatever is latest (a reassessment points at the versions it created). */
export function pinnedVersionHref(analysis: number, strategy: number | null): string {
  const params = new URLSearchParams({ tab: "analysis", av: String(analysis) });
  if (strategy !== null) params.set("sv", String(strategy));
  return `?${params.toString()}`;
}
