import { Download, FileText, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { LabelBarChart } from "@/components/charts";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, downloadFile, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ModelStatus, Report } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { DEFAULT_CLASSES, dayBoundary, formatDateTime, formatPct } from "@/lib/utils";

export function ReportsPanel() {
  const { hasRole } = useAuth();
  const { data, error, loading, reload } = useFetch<Report[]>("/reports");
  const { data: status } = useFetch<ModelStatus>("/models/status");
  const classes = status?.classification.classes ?? DEFAULT_CLASSES;
  const [title, setTitle] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [mode, setMode] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Report | null>(null);
  const [dlError, setDlError] = useState<string | null>(null);
  const [csvBusy, setCsvBusy] = useState(false);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFormError(null);
    try {
      const r = await api.post<Report>("/reports", {
        title: title.trim(),
        period_start: dayBoundary(from) ?? null,
        period_end: dayBoundary(to, true) ?? null,
        mode: mode || null,
      });
      setTitle("");
      setSelected(r.data);
      await reload();
    } catch (err) {
      setFormError(errorMessage(err, "Could not create the report."));
    } finally {
      setBusy(false);
    }
  }

  async function pdf(r: Report) {
    setDlError(null);
    try {
      await downloadFile(`/reports/${r.id}/pdf`, `quality_report_${r.id}.pdf`);
    } catch (e) {
      setDlError(errorMessage(e, "Download failed."));
    }
  }

  async function csv() {
    setCsvBusy(true);
    setDlError(null);
    try {
      await downloadFile("/inspections/export.csv", "inspections.csv", {
        date_from: dayBoundary(from),
        date_to: dayBoundary(to, true),
        mode: mode || undefined,
      });
    } catch (e) {
      setDlError(errorMessage(e, "Export failed."));
    } finally {
      setCsvBusy(false);
    }
  }

  const s = selected?.summary;

  return (
    <>
      <div className="grid gap-6 xl:grid-cols-[360px_minmax(0,1fr)]">
        <Card className="h-fit">
          <CardHeader>
            <CardTitle>New report</CardTitle>
            <CardDescription>Leave the dates empty to include every inspection.</CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-3" onSubmit={create}>
              <div className="space-y-1.5">
                <Label htmlFor="title">Title</Label>
                <Input id="title" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Weekly quality summary" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="rfrom">From</Label>
                  <Input id="rfrom" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="rto">To</Label>
                  <Input id="rto" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="rmode">Analysis</Label>
                <Select id="rmode" value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="">All</option>
                  <option value="classification">Classification</option>
                  <option value="detection">Detection</option>
                </Select>
              </div>
              {formError && <Alert tone="error">{formError}</Alert>}
              <div className="flex flex-wrap gap-2">
                {hasRole("admin", "inspector") && (
                  <Button type="submit" disabled={busy}>
                    <Plus aria-hidden /> {busy ? "Creating…" : "Create report"}
                  </Button>
                )}
                <Button type="button" variant="outline" onClick={csv} disabled={csvBusy}>
                  <Download aria-hidden /> CSV for this period
                </Button>
              </div>
              {!hasRole("admin", "inspector") && (
                <p className="text-xs text-muted-foreground">Viewers can download reports but not create them.</p>
              )}
            </form>
          </CardContent>
        </Card>

        <div className="space-y-6">
          {dlError && <Alert tone="error">{dlError}</Alert>}
          {selected && s && (
            <Card>
              <CardHeader className="flex-row flex-wrap items-start justify-between gap-2 space-y-0">
                <div>
                  <CardTitle>{selected.title}</CardTitle>
                  <CardDescription>
                    {selected.period_start || selected.period_end
                      ? `${formatDateTime(selected.period_start) } – ${formatDateTime(selected.period_end)}`
                      : "All time"}{" "}
                    · created {formatDateTime(selected.created_at)}
                  </CardDescription>
                </div>
                <Button variant="outline" size="sm" onClick={() => pdf(selected)}>
                  <FileText aria-hidden /> PDF
                </Button>
              </CardHeader>
              <CardContent className="space-y-5">
                <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
                  {[
                    ["Inspections", s.total_inspections],
                    ["Images classified", s.images_classified],
                    ["Uncertain", s.uncertain],
                    ["Mean confidence", formatPct(s.mean_confidence)],
                    ["Rejected / failed", s.images_failed],
                    ["Quality warnings", s.images_with_quality_warnings],
                    ["Detection runs", s.detection_inspections],
                    ["Detected objects", s.detection_objects],
                  ].map(([k, v]) => (
                    <div key={String(k)} className="rounded-md bg-muted/60 p-3">
                      <dt className="text-xs text-muted-foreground">{k}</dt>
                      <dd className="tabular text-lg font-semibold">{v}</dd>
                    </div>
                  ))}
                </dl>
                <LabelBarChart counts={s.label_counts_all} classes={classes} />
                <p className="text-xs text-muted-foreground">{s.note}</p>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Saved reports</CardTitle>
            </CardHeader>
            <CardContent className="p-0">
              {loading && !data && (
                <div className="p-5">
                  <Spinner />
                </div>
              )}
              {error && <Alert tone="error" className="m-5">{error}</Alert>}
              {data && data.length === 0 && <p className="p-5 text-sm text-muted-foreground">No reports yet.</p>}
              {data && data.length > 0 && (
                <Table>
                  <THead>
                    <TR>
                      <TH>Title</TH>
                      <TH>Created</TH>
                      <TH>Images</TH>
                      <TH className="text-right">Actions</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {data.map((r) => (
                      <TR key={r.id} className={selected?.id === r.id ? "bg-muted/60" : "hover:bg-muted/40"}>
                        <TD className="max-w-[16rem] truncate font-medium">{r.title}</TD>
                        <TD className="whitespace-nowrap">{formatDateTime(r.created_at)}</TD>
                        <TD className="tabular">{r.summary.images_classified}</TD>
                        <TD className="text-right">
                          <div className="flex justify-end gap-1">
                            <Button variant="ghost" size="sm" onClick={() => setSelected(r)}>
                              View
                            </Button>
                            <Button variant="ghost" size="sm" onClick={() => pdf(r)} aria-label={`Download PDF for ${r.title}`}>
                              <Download aria-hidden /> PDF
                            </Button>
                          </div>
                        </TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

export default function ReportsPage() {
  return <ReportsPanel />;
}
