import { AlertTriangle, CheckCircle2, CircleHelp, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { ClassificationResult, DetectionResult, ImageQuality, InspectionImage } from "@/lib/types";
import { classColor, formatPct } from "@/lib/utils";

/** Class label with a colour swatch. Identity is carried by the text, the swatch only reinforces it. */
export function LabelChip({ label, classes }: { label: string; classes?: string[] }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium">
      <span className="size-2.5 rounded-sm" style={{ background: classColor(label, classes) }} aria-hidden />
      {label}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  if (status === "completed" || status === "ok")
    return (
      <Badge variant="good">
        <CheckCircle2 className="size-3" aria-hidden /> {status === "ok" ? "OK" : "Completed"}
      </Badge>
    );
  if (status === "partial")
    return (
      <Badge variant="warn">
        <AlertTriangle className="size-3" aria-hidden /> Partial
      </Badge>
    );
  return (
    <Badge variant="destructive">
      <XCircle className="size-3" aria-hidden /> {status.charAt(0).toUpperCase() + status.slice(1)}
    </Badge>
  );
}

export function UncertainBadge() {
  return (
    <Badge variant="warn" title="Low confidence or the photo does not look like one kernel on a plain background">
      <CircleHelp className="size-3" aria-hidden /> Uncertain – review manually
    </Badge>
  );
}

export function ProbabilityBars({ c, classes }: { c: ClassificationResult; classes?: string[] }) {
  const order = classes?.length ? classes : Object.keys(c.probabilities);
  return (
    <ul className="space-y-1.5" aria-label="Class probabilities">
      {order.map((k) => {
        const p = c.probabilities[k] ?? 0;
        return (
          <li key={k} className="grid grid-cols-[minmax(0,7.5rem)_1fr_3.5rem] items-center gap-2 text-xs">
            <span className="truncate text-muted-foreground" title={k}>
              {k}
            </span>
            <span className="h-2 overflow-hidden rounded-full bg-muted">
              <span
                className="block h-full rounded-full"
                style={{ width: `${Math.max(p * 100, 0.5)}%`, background: classColor(k, classes) }}
              />
            </span>
            <span className="tabular text-right">{formatPct(p)}</span>
          </li>
        );
      })}
    </ul>
  );
}

export function ClassificationPanel({ c, classes }: { c: ClassificationResult; classes?: string[] }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="secondary">Image-level classification</Badge>
        {c.uncertain && <UncertainBadge />}
      </div>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <LabelChip label={c.label} classes={classes} />
        <span className="text-sm text-muted-foreground">
          confidence <span className="tabular font-medium text-foreground">{formatPct(c.confidence)}</span>
        </span>
      </div>
      <ProbabilityBars c={c} classes={classes} />
      <p className="text-xs text-muted-foreground">
        {c.note} Model {c.model.name} · v{c.model.version} · {c.inference_ms.toFixed(0)} ms
      </p>
    </div>
  );
}

export function DetectionPanel({ d }: { d: DetectionResult }) {
  return (
    <div className="space-y-3">
      <Badge variant="secondary">Object detection</Badge>
      <p className="text-sm">
        <span className="tabular text-lg font-semibold">{d.total_objects}</span> objects detected in this image
      </p>
      {Object.keys(d.counts).length > 0 && (
        <ul className="flex flex-wrap gap-2 text-xs">
          {Object.entries(d.counts).map(([k, v]) => (
            <li key={k} className="rounded-md bg-muted px-2 py-1">
              {k}: <span className="tabular font-medium">{v}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">
        {d.note} Model {d.model.name} · v{d.model.version}
      </p>
    </div>
  );
}

export function QualityNotes({ q }: { q: ImageQuality | null }) {
  if (!q) return null;
  if (!q.warnings.length)
    return (
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <CheckCircle2 className="size-3.5 text-good" aria-hidden /> Image checks passed (brightness, contrast, sharpness,
        single kernel on plain background).
      </p>
    );
  return (
    <ul className="space-y-1 text-xs">
      {q.warnings.map((w) => (
        <li key={w} className="flex gap-1.5">
          <AlertTriangle className={`mt-px size-3.5 shrink-0 ${q.scene_ok ? "text-warn" : "text-destructive"}`} aria-hidden />
          <span>{w}</span>
        </li>
      ))}
    </ul>
  );
}

export function imageError(img: InspectionImage) {
  return img.status !== "ok" ? img.error_message ?? "This image could not be processed." : null;
}
