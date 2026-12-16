import { ArrowDownRight, ArrowUpRight, ExternalLink, IndianRupee, Landmark, Minus, RefreshCw, Scale, Wheat } from "lucide-react";
import { useMemo, useState } from "react";
import { Area, ComposedChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { PageHeader } from "@/components/Layout";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { CommoditySummary, MarketOverview, MarketRow, StateRow, TrendPoint } from "@/lib/types";
import { CROPS, GROUP_ICON, cropInfo } from "@/lib/crops";
import { useFetch } from "@/lib/useFetch";
import { cn, formatDateTime, formatDay, formatRs } from "@/lib/utils";

const axisTick = { fill: "var(--chart-text)", fontSize: 12 };

/** Short display names for Agmarknet commodity spellings. */
export function commodityName(c: string): string {
  return c.replace(/\s*\(.*?\)\s*/g, " ").replace(/\s+/g, " ").trim() || c;
}

function Change({ c }: { c: CommoditySummary }) {
  if (c.median_modal == null || c.previous_median_modal == null || !c.previous_median_modal)
    return <span className="text-xs text-muted-foreground">no earlier day stored</span>;
  const d = c.median_modal - c.previous_median_modal;
  const pct = (100 * d) / c.previous_median_modal;
  const Icon = d > 0 ? ArrowUpRight : d < 0 ? ArrowDownRight : Minus;
  return (
    <span className="inline-flex items-center gap-0.5 text-xs text-muted-foreground" title={`vs ${formatDay(c.previous_date)}`}>
      <Icon className="size-3.5" aria-hidden />
      <span className="font-medium text-foreground">{d > 0 ? "+" : ""}{pct.toFixed(1)}%</span> vs {formatDay(c.previous_date)}
    </span>
  );
}

/** Rupees per kg from a per-quintal price (1 quintal = 100 kg). */
function perKg(perQuintal: number | null | undefined): string {
  return perQuintal == null ? "—" : `₹${(perQuintal / 100).toLocaleString("en-IN", { maximumFractionDigits: 1 })}/kg`;
}

/** Crop photo with a fallback icon when no photo is mapped. */
function CropPhoto({ commodity, className }: { commodity: string; className?: string }) {
  const info = cropInfo(commodity);
  if (!info)
    return (
      <div className={cn("flex items-center justify-center bg-muted text-muted-foreground", className)}>
        <Wheat className="size-8" aria-hidden />
      </div>
    );
  return <img src={info.photo} alt={`${info.name} grain`} loading="lazy" className={cn("object-cover", className)} />;
}

function GroupBadge({ commodity }: { commodity: string }) {
  const info = cropInfo(commodity);
  if (!info) return null;
  const Icon = GROUP_ICON[info.group];
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-white/90 px-2 py-0.5 text-[11px] font-medium text-neutral-800 shadow-sm">
      <Icon className="size-3.5" aria-hidden /> {info.group}
    </span>
  );
}

/** One tile per commodity: photo, plain + Hindi name, median modal price on the latest arrival date. */
function CommodityTile({ c, active, onSelect }: { c: CommoditySummary; active: boolean; onSelect: () => void }) {
  const has = c.date && c.median_modal != null;
  const info = cropInfo(c.commodity);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      disabled={!has}
      className={cn(
        "group flex flex-col overflow-hidden rounded-xl border bg-card text-left shadow-sm transition disabled:cursor-default",
        active ? "border-primary ring-2 ring-primary" : "enabled:hover:-translate-y-0.5 enabled:hover:border-primary/50 enabled:hover:shadow-md",
      )}
    >
      <div className="relative">
        <CropPhoto commodity={c.commodity} className="aspect-[16/10] w-full" />
        <span className="absolute left-2 top-2"><GroupBadge commodity={c.commodity} /></span>
        {active && (
          <span className="absolute right-2 top-2 rounded-full bg-primary px-2 py-0.5 text-[11px] font-medium text-primary-foreground">Selected</span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <span className="flex flex-wrap items-baseline justify-between gap-x-2">
          <span className="font-semibold leading-snug" title={c.commodity}>{info?.name ?? commodityName(c.commodity)}</span>
          {info && <span className="shrink-0 text-sm text-muted-foreground" lang="hi">{info.hindi}</span>}
        </span>
        {has ? (
          <>
            <span className="text-2xl font-bold tracking-tight">
              {formatRs(c.median_modal)}
              <span className="ml-1 text-xs font-normal text-muted-foreground">/ quintal</span>
            </span>
            <span className="text-xs text-muted-foreground">
              ≈ {perKg(c.median_modal)} · {c.markets} market{c.markets === 1 ? "" : "s"} · {formatDay(c.date)}
            </span>
            <Change c={c} />
          </>
        ) : (
          <span className="text-sm text-muted-foreground">No price stored yet</span>
        )}
      </div>
    </button>
  );
}

/** Three-item key so first-time users can read the tiles. */
function ReadingGuide() {
  const items = [
    { Icon: Scale, text: "Prices are per quintal (100 kg). The small line shows the rough price per kg." },
    { Icon: IndianRupee, text: "The big number is the typical (median) price across all markets that reported that day." },
    { Icon: ArrowUpRight, text: "The arrow compares with the previous stored day." },
  ];
  return (
    <ul className="grid gap-2 rounded-lg border bg-muted/30 p-3 text-xs text-muted-foreground sm:grid-cols-3">
      {items.map(({ Icon, text }) => (
        <li key={text} className="flex items-start gap-2">
          <Icon className="mt-0.5 size-4 shrink-0 text-foreground" aria-hidden />
          {text}
        </li>
      ))}
    </ul>
  );
}

/** Attribution required by the CC BY / CC BY-SA licences of the Wikimedia Commons photos. */
function PhotoCredits() {
  return (
    <details className="rounded-lg border bg-card p-3 text-xs text-muted-foreground">
      <summary className="cursor-pointer font-medium text-foreground">Photo credits</summary>
      <p className="mt-2">Crop photos from Wikimedia Commons, cropped and resized. Each is used under the licence shown.</p>
      <ul className="mt-2 grid gap-1 sm:grid-cols-2">
        {Object.values(CROPS).map((info) => (
          <li key={info.name}>
            <span className="font-medium text-foreground">{info.name}</span>:{" "}
            <a href={info.credit.source} target="_blank" rel="noopener noreferrer" className="underline hover:text-foreground">
              “{info.credit.title}”
            </a>{" "}
            by {info.credit.author},{" "}
            <a href={info.credit.licenceUrl} target="_blank" rel="noopener noreferrer" className="underline hover:text-foreground">
              {info.credit.licence}
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}

function TrendChart({ points }: { points: TrendPoint[] }) {
  if (points.length < 2)
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        {points.length === 1
          ? `Only ${formatDay(points[0].date)} is stored so far (median ${formatRs(points[0].median_modal)}). The trend fills in as prices are refreshed each day.`
          : "No prices stored for this selection yet."}
      </p>
    );
  const data = points.map((p) => ({ ...p, range: [p.min_modal, p.max_modal] }));
  return (
    <div className="h-72" role="img" aria-label="Median modal price per day with the min–max range across markets">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 4 }}>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          <XAxis dataKey="date" tickFormatter={(d) => formatDay(d).replace(/ \d{4}$/, "")} tick={axisTick} axisLine={{ stroke: "var(--chart-axis)" }} tickLine={false} minTickGap={20} />
          <YAxis tick={axisTick} axisLine={false} tickLine={false} width={64} tickFormatter={(v) => formatRs(v)} domain={["auto", "auto"]} />
          <Tooltip
            cursor={{ stroke: "var(--chart-axis)" }}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as TrendPoint;
              return (
                <div className="rounded-md border bg-card px-3 py-2 text-xs shadow-md">
                  <p className="mb-1 font-medium">{formatDay(p.date)}</p>
                  <p>Median {formatRs(p.median_modal)}</p>
                  <p className="text-muted-foreground">
                    Range {formatRs(p.min_modal)} – {formatRs(p.max_modal)} · {p.markets} markets
                  </p>
                </div>
              );
            }}
          />
          <Area dataKey="range" stroke="none" fill="var(--series-1)" fillOpacity={0.14} isAnimationActive={false} />
          <Line dataKey="median_modal" stroke="var(--series-1)" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Horizontal bars of the median modal price per state (one measure → one colour). */
function StateBars({ rows }: { rows: StateRow[] }) {
  const sorted = [...rows].sort((a, b) => b.median_modal - a.median_modal);
  const max = Math.max(...sorted.map((r) => r.median_modal), 1);
  if (!sorted.length) return <p className="py-6 text-center text-sm text-muted-foreground">No states reported.</p>;
  return (
    <ul className="space-y-2.5" aria-label="Median modal price by state">
      {sorted.map((r) => (
        <li key={r.state} className="grid grid-cols-[minmax(0,9rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate" title={r.state}>{r.state}</span>
          <span className="h-3">
            <span className="block h-full rounded-r-[4px]" style={{ width: `${(100 * r.median_modal) / max}%`, background: "var(--series-1)" }} />
          </span>
          <span className="w-28 text-right text-muted-foreground">
            <span className="font-medium text-foreground">{formatRs(r.median_modal)}</span> · {r.markets}
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function MarketPage() {
  const { hasRole } = useAuth();
  const ov = useFetch<MarketOverview>("/market");
  const [commodity, setCommodity] = useState("Wheat");
  const [state, setState] = useState("");
  const [days, setDays] = useState(90);
  const states = useFetch<StateRow[]>("/market/states", { commodity });
  const trend = useFetch<TrendPoint[]>("/market/trend", { commodity, state: state || undefined, days });
  const rows = useFetch<MarketRow[]>("/market/prices", { commodity, state: state || undefined, limit: 200 });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const current = useMemo(() => ov.data?.commodities.find((c) => c.commodity === commodity), [ov.data, commodity]);

  async function refresh() {
    setBusy(true);
    setErr(null);
    try {
      await api.post("/market/refresh");
      await Promise.all([ov.reload(), states.reload(), trend.reload(), rows.reload()]);
    } catch (e) {
      setErr(errorMessage(e, "Refresh failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Market"
        description="Daily APMC mandi prices from the Government of India Open Government Data platform (Agmarknet), in rupees per quintal."
        actions={
          hasRole("admin") && (
            <Button variant="outline" onClick={refresh} disabled={busy}>
              <RefreshCw aria-hidden className={busy ? "animate-spin" : ""} /> Refresh prices
            </Button>
          )
        }
      />
      {ov.loading && !ov.data && <Spinner />}
      {ov.error && <Alert tone="error" title="Could not load market data">{ov.error}</Alert>}
      {err && <Alert tone="error" className="mb-4">{err}</Alert>}
      {ov.data && (
        <div className="space-y-6">
          {!ov.data.configured && (
            <Alert tone="warn" title="Price feed not configured">
              Set <code className="rounded bg-muted px-1">MANDI_API_KEY</code> in the server's .env. A key is free from data.gov.in.
            </Alert>
          )}
          {ov.data.refreshing && <Alert title="Updating prices">New prices are being fetched in the background. Reload in a minute.</Alert>}

          <section aria-label="Commodity prices">
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-sm font-semibold">Today's mandi prices</h2>
              <p className="text-xs text-muted-foreground">Last fetched {formatDateTime(ov.data.last_fetched)}</p>
            </div>
            <ReadingGuide />
            <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-6">
              {ov.data.commodities.map((c) => (
                <CommodityTile key={c.commodity} c={c} active={c.commodity === commodity} onSelect={() => { setCommodity(c.commodity); setState(""); }} />
              ))}
            </div>
          </section>

          <div className="flex flex-wrap items-end gap-3 rounded-lg border bg-card p-3">
            <div className="flex items-center gap-3">
              <CropPhoto commodity={commodity} className="size-14 rounded-lg" />
              <div>
                <p className="font-semibold leading-tight">{cropInfo(commodity)?.name ?? commodityName(commodity)}</p>
                <p className="text-sm text-muted-foreground" lang="hi">{cropInfo(commodity)?.hindi}</p>
              </div>
            </div>
            <label className="space-y-1 text-sm">
              <span className="block text-xs text-muted-foreground">Commodity</span>
              <Select value={commodity} onChange={(e) => { setCommodity(e.target.value); setState(""); }} className="w-56">
                {ov.data.commodities.map((c) => (
                  <option key={c.commodity} value={c.commodity}>
                    {cropInfo(c.commodity) ? `${cropInfo(c.commodity)!.name} · ${cropInfo(c.commodity)!.hindi}` : commodityName(c.commodity)}
                  </option>
                ))}
              </Select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="block text-xs text-muted-foreground">State</span>
              <Select value={state} onChange={(e) => setState(e.target.value)} className="w-48">
                <option value="">All states</option>
                {states.data?.map((s) => <option key={s.state}>{s.state}</option>)}
              </Select>
            </label>
            <label className="space-y-1 text-sm">
              <span className="block text-xs text-muted-foreground">Period</span>
              <Select value={days} onChange={(e) => setDays(Number(e.target.value))} className="w-36">
                {[30, 90, 180, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
              </Select>
            </label>
            {current?.median_modal != null && (
              <p className="ml-auto text-sm text-muted-foreground">
                {commodityName(commodity)} today: <span className="font-semibold text-foreground">{formatRs(current.min_modal)} – {formatRs(current.max_modal)}</span>
              </p>
            )}
          </div>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <Card>
              <CardHeader>
                <CardTitle>{commodityName(commodity)} price trend</CardTitle>
                <CardDescription>Median modal price per day; the band is the lowest to highest market.{state ? ` ${state} only.` : ""}</CardDescription>
              </CardHeader>
              <CardContent>{trend.data ? <TrendChart points={trend.data} /> : <Spinner />}</CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>By state</CardTitle>
                <CardDescription>Median modal price · number of markets, latest day.</CardDescription>
              </CardHeader>
              <CardContent>{states.data ? <StateBars rows={states.data} /> : <Spinner />}</CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Market-wise prices</CardTitle>
              <CardDescription>{rows.data?.length ?? 0} markets, highest modal price first.</CardDescription>
            </CardHeader>
            <CardContent className="max-h-[28rem] overflow-auto p-0">
              {rows.data && rows.data.length > 0 ? (
                <Table>
                  <THead>
                    <TR>
                      <TH>Market</TH>
                      <TH>District, state</TH>
                      <TH>Variety · grade</TH>
                      <TH className="text-right">Min</TH>
                      <TH className="text-right">Modal</TH>
                      <TH className="text-right">Max</TH>
                      <TH>Date</TH>
                    </TR>
                  </THead>
                  <TBody>
                    {rows.data.map((r, i) => (
                      <TR key={`${r.market}-${r.variety}-${r.grade}-${i}`}>
                        <TD className="font-medium">{r.market}</TD>
                        <TD className="whitespace-nowrap">{r.district}, {r.state}</TD>
                        <TD className="text-xs">{r.variety} · {r.grade}</TD>
                        <TD className="tabular text-right">{formatRs(r.min_price)}</TD>
                        <TD className="tabular text-right font-medium">{formatRs(r.modal_price)}</TD>
                        <TD className="tabular text-right">{formatRs(r.max_price)}</TD>
                        <TD className="whitespace-nowrap">{formatDay(r.arrival_date)}</TD>
                      </TR>
                    ))}
                  </TBody>
                </Table>
              ) : (
                <p className="p-5 text-sm text-muted-foreground">No market rows stored for this selection.</p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Landmark className="size-4" aria-hidden /> Sell or bid on official platforms
              </CardTitle>
              <CardDescription>This app shows reference prices only. Trading and bidding happen on these government portals.</CardDescription>
            </CardHeader>
            <CardContent>
              <ul className="grid gap-3 sm:grid-cols-2">
                {ov.data.official_links.map((l) => (
                  <li key={l.url}>
                    <a href={l.url} target="_blank" rel="noopener noreferrer" className="group flex h-full flex-col gap-1 rounded-md border p-3 transition-colors hover:border-primary/50 hover:bg-muted/40">
                      <span className="flex items-center gap-1.5 text-sm font-medium text-primary">
                        {l.name} <ExternalLink className="size-3.5" aria-hidden />
                      </span>
                      <span className="text-xs text-muted-foreground">{l.what}</span>
                    </a>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <PhotoCredits />
          <p className="text-xs text-muted-foreground">{ov.data.note}</p>
        </div>
      )}
    </>
  );
}
