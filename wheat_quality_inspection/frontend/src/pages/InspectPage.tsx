import { ImagePlus, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { PageHeader } from "@/components/Layout";
import { InspectionResults } from "@/components/InspectionResults";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api";
import type { Inspection, Mode, ModelStatus } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { ACCEPTED_TYPES, DEFAULT_CLASSES, MAX_FILES, MAX_UPLOAD_MB, UNCLASSIFIED, cn, formatBytes, screenFile } from "@/lib/utils";

interface Picked {
  file: File;
  url: string;
  problem: string | null;
}

export default function InspectPage() {
  const { data: status } = useFetch<ModelStatus>("/models/status");
  const [mode, setMode] = useState<Mode>("classification");
  const [explain, setExplain] = useState(true);
  const [sample, setSample] = useState("");
  const [notes, setNotes] = useState("");
  const [files, setFiles] = useState<Picked[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Inspection | null>(null);
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const filesRef = useRef(files);
  filesRef.current = files;
  useEffect(() => () => filesRef.current.forEach((f) => URL.revokeObjectURL(f.url)), []);

  const modes: { value: Mode; title: string; desc: string; off: string; available: boolean }[] = [
    {
      value: "classification",
      title: "Single kernel · quality class",
      desc: `One close-up kernel per photo. Label: ${(status?.classification.classes ?? DEFAULT_CLASSES).join(", ")}.`,
      off: status?.classification.error ?? "Classifier unavailable.",
      available: status?.classification.available ?? true,
    },
    {
      value: "grain",
      title: status?.grain?.classes?.includes(UNCLASSIFIED) ? "Multi-grain · count every kernel" : "Multi-grain · count and grade every kernel",
      desc: status?.grain?.classes?.includes(UNCLASSIFIED)
        ? "A tray or sheet with many kernels. Boxes and counts every kernel and impurity; no quality grade."
        : "A tray or sheet with many kernels. Boxes each kernel and counts normal, broken, sprouted, mouldy, pest-damaged, black-point, shrivelled and impurities.",
      off: status?.grain?.reason ?? "Unavailable: the multi-grain detector is not loaded.",
      available: status?.grain?.available ?? false,
    },
    {
      value: "detection",
      title: "Single kernel · outline and marked regions",
      desc: "Boxes the kernel and the marked areas inside it.",
      off: status?.detection.reason ?? "Unavailable: no detection model is loaded.",
      available: status?.detection.available ?? false,
    },
  ];
  const valid = useMemo(() => files.filter((f) => !f.problem), [files]);

  function add(list: FileList | File[]) {
    setError(null);
    const incoming = Array.from(list).map((file) => ({ file, url: URL.createObjectURL(file), problem: screenFile(file) }));
    setFiles((cur) => {
      const merged = [...cur, ...incoming];
      if (merged.length > MAX_FILES) {
        setError(`At most ${MAX_FILES} images per inspection. Extra files were not added.`);
        merged.slice(MAX_FILES).forEach((f) => URL.revokeObjectURL(f.url));
      }
      return merged.slice(0, MAX_FILES);
    });
  }

  function remove(i: number) {
    setFiles((cur) => {
      URL.revokeObjectURL(cur[i].url);
      return cur.filter((_, j) => j !== i);
    });
  }

  function clear() {
    files.forEach((f) => URL.revokeObjectURL(f.url));
    setFiles([]);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDrag(false);
    if (e.dataTransfer.files?.length) add(e.dataTransfer.files);
  }

  async function submit() {
    if (!valid.length) return;
    setBusy(true);
    setError(null);
    setResult(null);
    const fd = new FormData();
    valid.forEach((f) => fd.append("files", f.file, f.file.name));
    fd.append("mode", mode);
    fd.append("explain", String(mode === "classification" && explain));
    if (sample.trim()) fd.append("sample_label", sample.trim());
    if (notes.trim()) fd.append("notes", notes.trim());
    try {
      const r = await api.post<Inspection>("/inspections", fd);
      setResult(r.data);
      clear();
    } catch (e) {
      setError(errorMessage(e, "The inspection failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="New inspection"
        description="Upload photos of single kernels or of many kernels spread on a tray. Each image gets its own result."
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Card>
          <CardContent className="p-5">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDrag(true);
              }}
              onDragLeave={() => setDrag(false)}
              onDrop={onDrop}
              className={cn(
                "flex flex-col items-center justify-center gap-3 rounded-lg border-2 border-dashed p-8 text-center transition-colors",
                drag ? "border-primary bg-primary/5" : "border-input",
              )}
            >
              <ImagePlus className="size-8 text-muted-foreground" aria-hidden />
              <div>
                <p className="text-sm font-medium">Drop images here</p>
                <p className="text-xs text-muted-foreground">
                  JPEG, PNG, BMP or WEBP · up to {MAX_UPLOAD_MB} MB each · up to {MAX_FILES} per inspection
                </p>
              </div>
              <Button variant="outline" onClick={() => inputRef.current?.click()}>
                Choose files
              </Button>
              <input
                ref={inputRef}
                type="file"
                multiple
                accept={ACCEPTED_TYPES.join(",")}
                className="sr-only"
                aria-label="Choose image files"
                onChange={(e) => {
                  if (e.target.files) add(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>

            {files.length > 0 && (
              <div className="mt-5">
                <div className="mb-2 flex items-center justify-between">
                  <p className="text-sm font-medium">
                    {valid.length} of {files.length} ready
                  </p>
                  <Button variant="ghost" size="sm" onClick={clear}>
                    Clear all
                  </Button>
                </div>
                <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                  {files.map((f, i) => (
                    <li key={f.url} className={cn("overflow-hidden rounded-md border", f.problem && "border-destructive/50")}>
                      <img src={f.url} alt={f.file.name} className="aspect-square w-full bg-muted object-cover" />
                      <div className="flex items-start gap-1 p-2">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-xs font-medium" title={f.file.name}>
                            {f.file.name}
                          </p>
                          <p className={cn("text-[11px]", f.problem ? "text-destructive" : "text-muted-foreground")}>
                            {f.problem ?? formatBytes(f.file.size)}
                          </p>
                        </div>
                        <Button variant="ghost" size="icon" className="size-7" aria-label={`Remove ${f.file.name}`} onClick={() => remove(i)}>
                          <Trash2 />
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Analysis</CardTitle>
            <CardDescription>Pick what the photos show.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <fieldset className="space-y-2">
              <legend className="mb-1 text-sm font-medium">Photo type</legend>
              {modes.map((m) => (
                <label
                  key={m.value}
                  className={cn(
                    "flex gap-3 rounded-md border p-3 has-[:checked]:border-primary has-[:checked]:bg-primary/5",
                    m.available ? "cursor-pointer" : "cursor-not-allowed opacity-60",
                  )}
                >
                  <input type="radio" name="mode" value={m.value} disabled={!m.available} checked={mode === m.value} onChange={() => setMode(m.value)} />
                  <span className="text-sm">
                    <span className="block font-medium">{m.title}</span>
                    <span className="text-xs text-muted-foreground">{m.available ? m.desc : m.off}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {mode === "classification" && (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-0.5" checked={explain} onChange={(e) => setExplain(e.target.checked)} />
                <span>
                  Grad-CAM heatmap
                  <span className="block text-xs text-muted-foreground">Shows the regions that drove each prediction (slower).</span>
                </span>
              </label>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="sample">Sample or lot label</Label>
              <Input id="sample" maxLength={200} placeholder="e.g. Lot 2026-12-A" value={sample} onChange={(e) => setSample(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="notes">Notes</Label>
              <Textarea id="notes" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
            <Button className="w-full" disabled={busy || !valid.length} onClick={submit}>
              <Upload aria-hidden />
              {busy ? "Analysing…" : `Inspect ${valid.length || ""} image${valid.length === 1 ? "" : "s"}`.replace("  ", " ")}
            </Button>
            {status && !status.classification.available && (
              <Alert tone="error" title="Classifier unavailable">
                {status.classification.error}
              </Alert>
            )}
          </CardContent>
        </Card>
      </div>

      {error && (
        <Alert tone="error" title="Inspection failed" className="mt-6">
          {error}
        </Alert>
      )}
      {result && (
        <section className="mt-8 space-y-4" aria-live="polite">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">Results · inspection #{result.id}</h2>
            <Button variant="outline" size="sm" asChild>
              <Link to={`/inspections/${result.id}`}>Open details</Link>
            </Button>
          </div>
          <InspectionResults inspection={result} classes={status?.classification.classes} />
        </section>
      )}
    </>
  );
}
