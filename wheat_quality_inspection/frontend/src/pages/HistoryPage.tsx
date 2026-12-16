import { ChevronLeft, ChevronRight, Download, Search } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PageHeader } from "@/components/Layout";
import { ReportsPanel } from "@/pages/ReportsPage";
import { LabelChip, StatusBadge } from "@/components/results";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { downloadFile, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { InspectionSummary, ModelStatus, Page } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { DEFAULT_CLASSES, dayBoundary, formatDateTime } from "@/lib/utils";

const PAGE_SIZE = 15;

export default function HistoryPage() {
  const [sp0] = useSearchParams();
  return sp0.get("view") === "reports" ? <HistoryShell view="reports"><ReportsPanel /></HistoryShell> : <InspectionsView />;
}

function ViewSwitch({ view }: { view: "inspections" | "reports" }) {
  const [sp, setSp] = useSearchParams();
  return (
    <div className="mb-4 inline-flex rounded-md bg-muted p-0.5 text-sm" role="tablist" aria-label="History view">
      {(["inspections", "reports"] as const).map((v) => (
        <button
          key={v}
          type="button"
          role="tab"
          aria-selected={view === v}
          onClick={() => {
            const n = new URLSearchParams(sp);
            if (v === "reports") n.set("view", "reports");
            else n.delete("view");
            setSp(n, { replace: true });
          }}
          className={`rounded px-3 py-1.5 capitalize ${view === v ? "bg-card font-medium shadow-sm" : "text-muted-foreground"}`}
        >
          {v === "reports" ? "Quality reports" : "Inspections"}
        </button>
      ))}
    </div>
  );
}

function HistoryShell({ view, children, actions }: { view: "inspections" | "reports"; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <>
      <PageHeader title="History" description={view === "reports" ? "Summaries computed from stored inspections, saved with a PDF copy." : "Every inspection, with filters and CSV export."} actions={actions} />
      <ViewSwitch view={view} />
      {children}
    </>
  );
}

function InspectionsView() {
  const { hasRole } = useAuth();
  const [sp, setSp] = useSearchParams();
  const [searchDraft, setSearchDraft] = useState(sp.get("search") ?? "");
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const { data: status } = useFetch<ModelStatus>("/models/status");
  const classes = status?.classification.classes ?? DEFAULT_CLASSES;

  const page = Math.max(1, Number(sp.get("page") ?? 1) || 1);
  const filters = {
    search: sp.get("search") ?? "",
    mode: sp.get("mode") ?? "",
    label: sp.get("label") ?? "",
    uncertain: sp.get("uncertain") ?? "",
    date_from: dayBoundary(sp.get("from") ?? ""),
    date_to: dayBoundary(sp.get("to") ?? "", true),
    mine: sp.get("mine") === "1" ? true : undefined,
  };
  const { data, error, loading } = useFetch<Page<InspectionSummary>>("/inspections", { ...filters, page, page_size: PAGE_SIZE });
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  function setParam(k: string, v: string) {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    if (k !== "page") n.delete("page");
    setSp(n, { replace: true });
  }

  async function exportCsv() {
    setExporting(true);
    setExportError(null);
    try {
      await downloadFile("/inspections/export.csv", "inspections.csv", filters);
    } catch (e) {
      setExportError(errorMessage(e, "Export failed."));
    } finally {
      setExporting(false);
    }
  }

  return (
    <HistoryShell
      view="inspections"
      actions={
        <Button variant="outline" onClick={exportCsv} disabled={exporting}>
          <Download aria-hidden /> {exporting ? "Exporting…" : "Export CSV"}
        </Button>
      }
    >
      <Card className="mb-4">
        <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-[minmax(0,2fr)_repeat(5,minmax(0,1fr))]">
          <form
            className="space-y-1.5 sm:col-span-2 lg:col-span-1"
            onSubmit={(e) => {
              e.preventDefault();
              setParam("search", searchDraft.trim());
            }}
          >
            <Label htmlFor="search">Search</Label>
            <div className="flex gap-2">
              <Input id="search" placeholder="Sample label, notes or file name" value={searchDraft} onChange={(e) => setSearchDraft(e.target.value)} />
              <Button type="submit" variant="secondary" size="icon" aria-label="Search">
                <Search />
              </Button>
            </div>
          </form>
          <div className="space-y-1.5">
            <Label htmlFor="label">Label</Label>
            <Select id="label" value={filters.label} onChange={(e) => setParam("label", e.target.value)}>
              <option value="">Any</option>
              {classes.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="uncertain">Confidence</Label>
            <Select id="uncertain" value={filters.uncertain} onChange={(e) => setParam("uncertain", e.target.value)}>
              <option value="">Any</option>
              <option value="true">Has uncertain</option>
              <option value="false">Has confident</option>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="mode">Analysis</Label>
            <Select id="mode" value={filters.mode} onChange={(e) => setParam("mode", e.target.value)}>
              <option value="">Any</option>
              <option value="classification">Classification</option>
              <option value="grain">Multi-grain</option>
              <option value="detection">Kernel regions</option>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="from">From</Label>
            <Input id="from" type="date" value={sp.get("from") ?? ""} onChange={(e) => setParam("from", e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="to">To</Label>
            <Input id="to" type="date" value={sp.get("to") ?? ""} onChange={(e) => setParam("to", e.target.value)} />
          </div>
          {!hasRole("inspector") && (
            <label className="flex items-center gap-2 text-sm sm:col-span-2 lg:col-span-6">
              <input type="checkbox" checked={sp.get("mine") === "1"} onChange={(e) => setParam("mine", e.target.checked ? "1" : "")} />
              Only my inspections
            </label>
          )}
        </CardContent>
      </Card>

      {exportError && <Alert tone="error" className="mb-4">{exportError}</Alert>}
      {error && <Alert tone="error" title="Could not load history">{error}</Alert>}
      <Card>
        <CardContent className="p-0">
          {loading && !data ? (
            <div className="p-6">
              <Spinner />
            </div>
          ) : data && data.items.length === 0 ? (
            <p className="p-8 text-center text-sm text-muted-foreground">No inspections match these filters.</p>
          ) : (
            data && (
              <Table>
                <THead>
                  <TR>
                    <TH>#</TH>
                    <TH>Date</TH>
                    <TH>Sample</TH>
                    <TH>Images</TH>
                    <TH>Result</TH>
                    <TH>Uncertain</TH>
                    {!hasRole("inspector") && <TH>User</TH>}
                    <TH>Status</TH>
                  </TR>
                </THead>
                <TBody>
                  {data.items.map((r) => (
                    <TR key={r.id} className="hover:bg-muted/50">
                      <TD>
                        <Link className="font-medium text-primary hover:underline" to={`/inspections/${r.id}`}>
                          {r.id}
                        </Link>
                      </TD>
                      <TD className="whitespace-nowrap">{formatDateTime(r.created_at)}</TD>
                      <TD className="max-w-[12rem] truncate" title={r.sample_label ?? ""}>
                        {r.sample_label ?? "-"}
                      </TD>
                      <TD className="tabular">
                        {r.n_images}
                        {r.n_failed > 0 && <span className="text-destructive"> ({r.n_failed} failed)</span>}
                      </TD>
                      <TD>
                        {r.mode !== "classification" ? (
                          <span className="text-sm">{r.n_objects} {r.mode === "grain" ? "kernels (multi-grain)" : "objects (regions)"}</span>
                        ) : (
                          <span className="flex flex-wrap gap-x-3 gap-y-1">
                            {Object.entries(r.labels).map(([k, v]) => (
                              <span key={k} className="inline-flex items-center gap-1">
                                <LabelChip label={k} classes={classes} />
                                <span className="tabular text-muted-foreground">×{v}</span>
                              </span>
                            ))}
                          </span>
                        )}
                      </TD>
                      <TD className="tabular">{r.mode === "classification" ? r.n_uncertain : "-"}</TD>
                      {!hasRole("inspector") && <TD className="max-w-[10rem] truncate">{r.user_email ?? "-"}</TD>}
                      <TD>
                        <StatusBadge status={r.status} />
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )
          )}
        </CardContent>
      </Card>
      {data && data.total > 0 && (
        <nav className="mt-4 flex items-center justify-between text-sm" aria-label="Pagination">
          <p className="text-muted-foreground">
            {data.total} inspection{data.total === 1 ? "" : "s"} · page {page} of {pages}
          </p>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))}>
              <ChevronLeft aria-hidden /> Previous
            </Button>
            <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setParam("page", String(page + 1))}>
              Next <ChevronRight aria-hidden />
            </Button>
          </div>
        </nav>
      )}
    </HistoryShell>
  );
}
