import { AlertTriangle } from "lucide-react";
import { useState } from "react";
import { AuthImage } from "@/components/AuthImage";
import { BoxViewer, GrainComposition } from "@/components/BoxViewer";
import { ClassificationPanel, DetectionPanel, QualityNotes, StatusBadge, imageError } from "@/components/results";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent } from "@/components/ui/card";
import type { Inspection, InspectionImage, Mode } from "@/lib/types";
import { GRAIN_CLASSES, formatBytes } from "@/lib/utils";

function ImageCard({ img, classes, mode }: { img: InspectionImage; classes?: string[]; mode: Mode }) {
  const [view, setView] = useState<"original" | "annotated">("original");
  const err = imageError(img);
  const det = img.detection;
  const boxes = !!det && !!img.width && !!img.height && !!img.original_image_url;

  // Detection results: interactive box overlay on the original photo, plus the per-class summary.
  if (det && boxes) {
    const detClasses = mode === "grain" ? GRAIN_CLASSES : Array.from(new Set(det.objects.map((o) => o.class_name)));
    return (
      <Card>
        <CardContent className="grid gap-5 p-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <BoxViewer src={img.original_image_url} alt={img.original_filename} width={img.width!} height={img.height!} objects={det.objects} classes={detClasses} />
          <div className="min-w-0 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="truncate text-sm font-medium" title={img.original_filename}>{img.original_filename}</p>
              <StatusBadge status={img.status} />
            </div>
            <p className="text-xs text-muted-foreground">
              {img.width}×{img.height} px · {formatBytes(img.size_bytes)} · {det.inference_ms.toFixed(0)} ms
            </p>
            {mode === "grain" ? <GrainComposition counts={det.counts} classes={GRAIN_CLASSES} /> : <DetectionPanel d={det} />}
            <p className="text-xs text-muted-foreground">{det.note} Model {det.model.name} · v{det.model.version}</p>
          </div>
        </CardContent>
      </Card>
    );
  }

  const annotated = img.heatmap_image_url ?? det?.annotated_image_url ?? null;
  return (
    <Card>
      <CardContent className="grid gap-4 p-4 md:grid-cols-[220px_minmax(0,1fr)]">
        <div>
          <AuthImage
            src={view === "annotated" && annotated ? annotated : img.original_image_url}
            alt={`${img.original_filename}${view === "annotated" ? " annotated" : ""}`}
            className="aspect-square w-full rounded-md bg-muted"
          />
          {annotated && (
            <div className="mt-2 grid grid-cols-2 gap-1 rounded-md bg-muted p-0.5 text-xs" role="group" aria-label="Image view">
              {(["original", "annotated"] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={view === v}
                  onClick={() => setView(v)}
                  className={`rounded px-2 py-1 ${view === v ? "bg-card font-medium shadow-sm" : "text-muted-foreground"}`}
                >
                  {v === "original" ? "Original" : img.heatmap_image_url ? "Heatmap" : "Boxes"}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="min-w-0 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="truncate text-sm font-medium" title={img.original_filename}>
              {img.original_filename}
            </p>
            <StatusBadge status={img.status} />
          </div>
          <p className="text-xs text-muted-foreground">
            {img.width && img.height ? `${img.width}×${img.height} px · ` : ""}
            {formatBytes(img.size_bytes)}
          </p>
          {err && <Alert tone="error">{err}</Alert>}
          {img.classification && <ClassificationPanel c={img.classification} classes={classes} />}
          {det && <DetectionPanel d={det} />}
          <QualityNotes q={img.quality} />
          {img.quality && !img.quality.scene_ok && img.classification && (
            <p className="flex gap-1.5 text-xs text-destructive">
              <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden />
              The model expects one kernel on a plain background. For a photo of many kernels, use Multi-grain mode.
            </p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

/** Totals across every image of a multi-grain inspection (one lot = all photos uploaded together). */
function LotSummary({ inspection }: { inspection: Inspection }) {
  const total: Record<string, number> = {};
  for (const img of inspection.images) for (const [k, v] of Object.entries(img.detection?.counts ?? {})) total[k] = (total[k] ?? 0) + v;
  const photos = inspection.images.filter((i) => i.detection).length;
  if (photos < 2) return null;
  return (
    <Card>
      <CardContent className="space-y-2 p-4">
        <p className="text-sm font-semibold">
          Lot summary · {photos} photos{inspection.sample_label ? ` · ${inspection.sample_label}` : ""}
        </p>
        <GrainComposition counts={total} classes={GRAIN_CLASSES} />
      </CardContent>
    </Card>
  );
}

export function InspectionResults({ inspection, classes }: { inspection: Inspection; classes?: string[] }) {
  const failed = inspection.images.filter((i) => i.status !== "ok").length;
  return (
    <div className="space-y-3">
      {inspection.status === "partial" && (
        <Alert tone="warn" title={`${failed} of ${inspection.n_images} images could not be processed`}>
          The other images were analysed normally.
        </Alert>
      )}
      {inspection.mode === "grain" && <LotSummary inspection={inspection} />}
      {inspection.images.map((img) => (
        <ImageCard key={img.id} img={img} classes={classes} mode={inspection.mode} />
      ))}
    </div>
  );
}
