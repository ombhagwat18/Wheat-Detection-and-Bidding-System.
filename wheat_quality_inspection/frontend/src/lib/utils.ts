import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "-" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function formatPct(v: number | null | undefined, digits = 1): string {
  return v === null || v === undefined ? "-" : `${(v * 100).toFixed(digits)}%`;
}

export function formatBytes(n: number | null | undefined): string {
  if (!n && n !== 0) return "-";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** Local calendar date (yyyy-mm-dd from <input type=date>) → ISO instant at the start or end of that day. */
export function dayBoundary(day: string, end = false): string | undefined {
  if (!day) return undefined;
  const d = new Date(`${day}T${end ? "23:59:59.999" : "00:00:00"}`);
  return Number.isNaN(d.getTime()) ? undefined : d.toISOString();
}

// Categorical colours follow the class (entity), in the model's fixed class order. Never cycled.
const SERIES = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `var(--series-${i})`);
export const DEFAULT_CLASSES = ["healthy", "damaged", "healthy-70-60", "healthy-50-40"];

export function classColor(label: string, classes: string[] = DEFAULT_CLASSES): string {
  const i = classes.indexOf(label);
  return i >= 0 && i < SERIES.length ? SERIES[i] : "var(--series-other)";
}

export const ACCEPTED_TYPES = ["image/jpeg", "image/png", "image/bmp", "image/webp"];
export const MAX_UPLOAD_MB = 25; // keep equal to MAX_UPLOAD_MB on the server
export const MAX_FILES = 20;

/** Quick client-side screening; the server re-validates the actual image content. */
export function screenFile(f: File): string | null {
  if (f.size === 0) return "Empty file.";
  if (f.size > MAX_UPLOAD_MB * 1024 * 1024) return `Larger than ${MAX_UPLOAD_MB} MB.`;
  if (f.type && !ACCEPTED_TYPES.includes(f.type)) return "Unsupported type. Use JPEG, PNG, BMP or WEBP.";
  return null;
}

/** Class of every box when the server reports grain boxes without quality classes (GRAIN_REPORT_CLASSES=false). */
export const UNCLASSIFIED = "unclassified";

/** GrainDet kernel classes in the detector's fixed order (colour slot = position). */
export const GRAIN_CLASSES = ["normal", "sprouted", "fusarium_shriveled", "black_point", "moldy", "broken", "pest_damaged", "impurity"];

export function grainLabel(c: string): string {
  return ({ fusarium_shriveled: "fusarium / shrivelled", black_point: "black point", pest_damaged: "pest damaged" } as Record<string, string>)[c] ?? c.replace(/_/g, " ");
}

export function formatRs(v: number | null | undefined): string {
  return v === null || v === undefined ? "-" : `₹${Math.round(v).toLocaleString("en-IN")}`;
}

export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? "-" : d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
