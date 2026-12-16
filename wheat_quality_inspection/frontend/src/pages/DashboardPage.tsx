import { ArrowRight, Microscope, Store, TrendingUp } from "lucide-react";
import { Link } from "react-router-dom";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { DailyChart, LabelBarChart } from "@/components/charts";
import { PageHeader } from "@/components/Layout";
import { LabelChip, StatusBadge } from "@/components/results";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useAuth } from "@/lib/auth";
import type { Dashboard, MarketOverview, ModelStatus } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { cropInfo } from "@/lib/crops";
import { commodityName } from "@/pages/MarketPage";
import { DEFAULT_CLASSES, GRAIN_CLASSES, UNCLASSIFIED, classColor, formatDateTime, formatDay, formatPct, formatRs, grainLabel } from "@/lib/utils";

function Stat({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        <p className="mt-1 text-2xl font-semibold">{value}</p>
        {hint && <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

/** Part-to-whole of classified kernels. Few segments, each named in the legend with its count. */
function QualityDonut({ counts, classes }: { counts: Record<string, number>; classes: string[] }) {
  const data = classes.map((c) => ({ name: c, value: counts[c] ?? 0 })).filter((d) => d.value > 0);
  const total = data.reduce((s, d) => s + d.value, 0);
  if (!total) return <p className="py-8 text-center text-sm text-muted-foreground">No classified kernels yet.</p>;
  const healthy = counts[classes[0]] ?? 0;
  return (
    <div className="grid items-center gap-4 sm:grid-cols-[180px_1fr]">
      <div className="relative h-44" role="img" aria-label={`${formatPct(healthy / total, 0)} of classified kernels are ${classes[0]}`}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius="64%" outerRadius="100%" paddingAngle={2} stroke="var(--chart-surface)" strokeWidth={2} isAnimationActive={false}>
              {data.map((d) => <Cell key={d.name} fill={classColor(d.name, classes)} />)}
            </Pie>
            <Tooltip content={({ active, payload }) => (active && payload?.length ? (
              <div className="rounded-md border bg-card px-3 py-2 text-xs shadow-md">{String(payload[0].name)}: {Number(payload[0].value)} ({formatPct(Number(payload[0].value) / total, 0)})</div>
            ) : null)} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-semibold">{formatPct(healthy / total, 0)}</span>
          <span className="text-xs text-muted-foreground">{classes[0]}</span>
        </div>
      </div>
      <ul className="space-y-1.5 text-sm">
        {data.map((d) => (
          <li key={d.name} className="flex items-center gap-2">
            <LabelChip label={d.name} classes={classes} />
            <span className="ml-auto text-muted-foreground"><span className="font-medium text-foreground">{d.value}</span> · {formatPct(d.value / total, 0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Mandi ticker: wheat first, then the other tracked commodities, latest stored day. */
function MandiWidget({ m }: { m: MarketOverview }) {
  const wheat = m.commodities.find((c) => c.commodity === "Wheat");
  const others = m.commodities.filter((c) => c.commodity !== "Wheat" && c.median_modal != null);
  return (
    <Card className="overflow-hidden">
      <CardHeader className="flex-row items-start justify-between gap-2 space-y-0 bg-gradient-to-br from-amber-50 to-transparent dark:from-amber-500/10">
        <div>
          <CardTitle className="flex items-center gap-2"><TrendingUp className="size-4" aria-hidden /> Mandi prices today</CardTitle>
          <CardDescription>Agmarknet via data.gov.in · ₹ per quintal</CardDescription>
        </div>
        <Button variant="ghost" size="sm" asChild>
          <Link to="/market">Market <ArrowRight aria-hidden /></Link>
        </Button>
      </CardHeader>
      <CardContent className="space-y-4 pt-4">
        {!m.configured ? (
          <p className="text-sm text-muted-foreground">Price feed not configured (MANDI_API_KEY).</p>
        ) : wheat?.median_modal != null ? (
          <div className="flex items-center gap-4">
            {cropInfo("Wheat") && <img src={cropInfo("Wheat")!.photo} alt="Wheat grain" className="size-20 shrink-0 rounded-lg object-cover" />}
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Wheat · गेहूँ · median modal</p>
              <p className="text-3xl font-semibold">
                {formatRs(wheat.median_modal)}
                <span className="ml-1 text-xs font-normal text-muted-foreground">/ quintal</span>
              </p>
              <p className="text-xs text-muted-foreground">
                {formatRs(wheat.min_modal)} – {formatRs(wheat.max_modal)} across {wheat.markets} markets · {formatDay(wheat.date)}
              </p>
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{m.refreshing ? "Fetching today's prices…" : "No wheat prices stored yet."}</p>
        )}
        {others.length > 0 && (
          <ul className="grid grid-cols-2 gap-2 text-sm">
            {others.slice(0, 6).map((c) => (
              <li key={c.commodity} className="flex items-center gap-2 rounded-md bg-muted/60 p-1.5 pr-2.5">
                {cropInfo(c.commodity) && <img src={cropInfo(c.commodity)!.photo} alt="" className="size-9 shrink-0 rounded object-cover" />}
                <div className="min-w-0">
                  <p className="truncate text-xs text-muted-foreground">{cropInfo(c.commodity)?.name ?? commodityName(c.commodity)}</p>
                  <p className="font-semibold">{formatRs(c.median_modal)}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const { hasRole, user } = useAuth();
  const { data, error, loading } = useFetch<Dashboard>("/dashboard", { days: 30 });
  const { data: status } = useFetch<ModelStatus>("/models/status");
  const market = useFetch<MarketOverview>("/market");
  const classes = status?.classification.classes ?? DEFAULT_CLASSES;

  return (
    <>
      <section className="relative mb-6 overflow-hidden rounded-xl bg-sidebar px-6 py-7 text-sidebar-foreground">
        <div className="absolute inset-y-0 right-0 hidden w-1/2 bg-[radial-gradient(circle_at_80%_30%,rgba(245,158,11,0.35),transparent_60%)] md:block" aria-hidden />
        <div className="relative flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs uppercase tracking-wider text-sidebar-foreground/60">Wheat quality inspection</p>
            <h1 className="mt-1 text-2xl font-semibold">Welcome{user ? `, ${user.full_name.split(" ")[0]}` : ""}</h1>
            <p className="mt-1 max-w-xl text-sm text-sidebar-foreground/75">
              {data?.scope === "own" ? "Your inspections" : "All inspections"} · last 30 days. Inspect a single kernel or a whole tray, then compare with today's mandi prices.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {hasRole("admin", "inspector") && (
              <Button asChild className="bg-amber-500 text-[#1d2a20] hover:bg-amber-400">
                <Link to="/inspect"><Microscope aria-hidden /> New inspection</Link>
              </Button>
            )}
            <Button asChild variant="outline" className="border-white/25 bg-transparent text-sidebar-foreground hover:bg-white/10">
              <Link to="/market"><Store aria-hidden /> Mandi prices</Link>
            </Button>
          </div>
        </div>
      </section>
      <PageHeader title="Dashboard" description={data?.scope === "own" ? "Statistics for your own inspections, computed from the database." : "Statistics for all inspections, computed from the database."} />
      {loading && !data && <Spinner />}
      {error && <Alert tone="error" title="Could not load the dashboard">{error}</Alert>}
      {data && (
        <div className="space-y-6">
          {data.total_inspections === 0 && (
            <Alert title="No inspections yet">
              Statistics appear here once images have been inspected.{" "}
              {hasRole("admin", "inspector") && (
                <Link className="font-medium text-primary underline-offset-4 hover:underline" to="/inspect">Start the first inspection</Link>
              )}
            </Alert>
          )}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Stat label="Inspections" value={data.total_inspections} />
            <Stat label="Images classified" value={data.images_classified} hint={`${data.total_images} received`} />
            <Stat label="Uncertain" value={data.uncertain} hint={data.images_classified ? `${formatPct(data.uncertain / data.images_classified, 0)} of classified` : undefined} />
            <Stat label="Mean confidence" value={formatPct(data.mean_confidence)} />
            <Stat label="Kernels detected" value={data.detection_objects} hint={`${data.detection_inspections} detection runs`} />
            <Stat label="Rejected / failed" value={data.images_failed} hint="invalid file or inference error" />
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader>
                <CardTitle>Kernel quality mix</CardTitle>
                <CardDescription>Single-kernel classifications, including uncertain ones.</CardDescription>
              </CardHeader>
              <CardContent>
                <QualityDonut counts={data.label_counts_all} classes={classes} />
              </CardContent>
            </Card>
            {market.data ? <MandiWidget m={market.data} /> : <Card><CardContent className="p-6">{market.error ? <p className="text-sm text-muted-foreground">Mandi prices unavailable.</p> : <Spinner />}</CardContent></Card>}
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
            <Card>
              <CardHeader>
                <CardTitle>Multi-grain detections</CardTitle>
                <CardDescription>Kernels found in tray photos.</CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {(data.detection_counts[UNCLASSIFIED] ?? 0) > 0 && (
                  <div>
                    <p className="text-3xl font-semibold">{data.detection_counts[UNCLASSIFIED].toLocaleString("en-IN")}</p>
                    <p className="text-xs text-muted-foreground">kernels and impurities counted, no quality class</p>
                  </div>
                )}
                {Object.keys(data.detection_counts).some((k) => GRAIN_CLASSES.includes(k)) && (
                  <LabelBarChart counts={Object.fromEntries(Object.entries(data.detection_counts).filter(([k]) => GRAIN_CLASSES.includes(k)).map(([k, v]) => [grainLabel(k), v]))} classes={GRAIN_CLASSES.map(grainLabel)} unit="kernels" />
                )}
                {!(data.detection_counts[UNCLASSIFIED] ?? 0) && !Object.keys(data.detection_counts).some((k) => GRAIN_CLASSES.includes(k)) && (
                  <p className="py-8 text-center text-sm text-muted-foreground">No multi-grain inspections yet.</p>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Classified images per day</CardTitle>
                <CardDescription>Last 30 days, stacked by predicted label.</CardDescription>
              </CardHeader>
              <CardContent>
                <DailyChart daily={data.daily} classes={classes} />
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0">
              <CardTitle>Recent inspections</CardTitle>
              <Button variant="ghost" size="sm" asChild>
                <Link to="/history">View all <ArrowRight aria-hidden /></Link>
              </Button>
            </CardHeader>
            <CardContent>
              {data.recent.length === 0 ? (
                <p className="text-sm text-muted-foreground">Nothing yet.</p>
              ) : (
                <Table>
                  <THead>
                    <TR>
                      <TH>#</TH>
                      <TH>Date</TH>
                      <TH>Sample</TH>
                      <TH>Result</TH>
                      <TH>Status</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {data.recent.map((r) => (
                      <TR key={r.id} className="hover:bg-muted/50">
                        <TD>
                          <Link className="font-medium text-primary hover:underline" to={`/inspections/${r.id}`}>{r.id}</Link>
                        </TD>
                        <TD className="whitespace-nowrap">{formatDateTime(r.created_at)}</TD>
                        <TD className="max-w-[14rem] truncate">{r.sample_label ?? "-"}</TD>
                        <TD>
                          {r.mode !== "classification" ? (
                            `${r.n_objects} ${r.mode === "grain" ? "kernels" : "objects"}`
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
                        <TD><StatusBadge status={r.status} /></TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              )}
            </CardContent>
          </Card>
          <p className="text-xs text-muted-foreground">{data.note}</p>
        </div>
      )}
    </>
  );
}
