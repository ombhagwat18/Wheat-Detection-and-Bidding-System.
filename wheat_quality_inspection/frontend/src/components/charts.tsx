import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { classColor } from "@/lib/utils";

const axisTick = { fill: "var(--chart-text)", fontSize: 12 };

function TooltipBox({ title, rows }: { title: string; rows: { name: string; value: number; color?: string }[] }) {
  return (
    <div className="rounded-md border bg-card px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium">{title}</p>
      {rows.map((r) => (
        <p key={r.name} className="flex items-center gap-2">
          {r.color && <span className="size-2 rounded-sm" style={{ background: r.color }} aria-hidden />}
          <span className="text-muted-foreground">{r.name}</span>
          <span className="tabular ml-auto pl-3 font-medium">{r.value}</span>
        </p>
      ))}
    </div>
  );
}

function ViewToggle({ table, setTable }: { table: boolean; setTable: (v: boolean) => void }) {
  return (
    <Button variant="ghost" size="sm" onClick={() => setTable(!table)} aria-pressed={table}>
      {table ? "Show chart" : "Show table"}
    </Button>
  );
}

/** Horizontal bars, one per class (a single measure, so one colour per entity and a direct value label). */
export function LabelBarChart({ counts, classes, unit = "images" }: { counts: Record<string, number>; classes: string[]; unit?: string }) {
  const [table, setTable] = useState(false);
  const order = [...classes, ...Object.keys(counts).filter((k) => !classes.includes(k))];
  const data = order.map((k) => ({ label: k, value: counts[k] ?? 0 }));
  const total = data.reduce((s, d) => s + d.value, 0);
  if (total === 0) return <p className="py-8 text-center text-sm text-muted-foreground">No predictions yet.</p>;
  return (
    <div>
      <div className="flex justify-end">
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <Table>
          <THead>
            <TR>
              <TH>Label</TH>
              <TH className="text-right">{unit}</TH>
              <TH className="text-right">Share</TH>
            </TR>
          </THead>
          <TBody>
            {data.map((d) => (
              <TR key={d.label}>
                <TD>{d.label}</TD>
                <TD className="tabular text-right">{d.value}</TD>
                <TD className="tabular text-right">{((100 * d.value) / total).toFixed(1)}%</TD>
              </TR>
            ))}
          </TBody>
        </Table>
      ) : (
        <ul className="space-y-3" aria-label={`Count of ${unit} per label`}>
          {data.map((d) => (
            <li key={d.label} className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-3 text-sm">
              <span className="truncate" title={d.label}>
                {d.label}
              </span>
              <span className="h-3 rounded-r" title={`${d.label}: ${d.value} ${unit}`}>
                <span
                  className="block h-full rounded-r-[4px] transition-[width]"
                  style={{ width: `${Math.max((100 * d.value) / Math.max(...data.map((x) => x.value)), d.value ? 1 : 0)}%`, background: classColor(d.label, classes) }}
                />
              </span>
              <span className="tabular w-20 text-right text-muted-foreground">
                <span className="font-medium text-foreground">{d.value}</span> · {((100 * d.value) / total).toFixed(0)}%
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Stacked daily bars of classified images by label. Legend above; colours follow the class. */
export function DailyChart({ daily, classes }: { daily: Record<string, number | string>[]; classes: string[] }) {
  const [table, setTable] = useState(false);
  const present = classes.filter((c) => daily.some((d) => Number(d[c] ?? 0) > 0));
  const extra = Array.from(new Set(daily.flatMap((d) => Object.keys(d)))).filter((k) => k !== "date" && !classes.includes(k));
  const keys = [...present, ...extra];
  if (!daily.length) return <p className="py-8 text-center text-sm text-muted-foreground">No inspections in this period.</p>;
  const fmt = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Legend">
          {keys.map((k) => (
            <li key={k} className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-sm" style={{ background: classColor(k, classes) }} aria-hidden />
              {k}
            </li>
          ))}
        </ul>
        <ViewToggle table={table} setTable={setTable} />
      </div>
      {table ? (
        <Table>
          <THead>
            <TR>
              <TH>Date</TH>
              {keys.map((k) => (
                <TH key={k} className="text-right">
                  {k}
                </TH>
              ))}
            </TR>
          </THead>
          <TBody>
            {daily.map((d) => (
              <TR key={String(d.date)}>
                <TD>{fmt(String(d.date))}</TD>
                {keys.map((k) => (
                  <TD key={k} className="tabular text-right">
                    {Number(d[k] ?? 0)}
                  </TD>
                ))}
              </TR>
            ))}
          </TBody>
        </Table>
      ) : (
        <div className="mt-3 h-64" role="img" aria-label="Classified images per day, stacked by label">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={daily} margin={{ top: 4, right: 8, bottom: 0, left: -16 }} barCategoryGap="25%">
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis dataKey="date" tickFormatter={fmt} tick={axisTick} axisLine={{ stroke: "var(--chart-axis)" }} tickLine={false} minTickGap={16} />
              <YAxis allowDecimals={false} tick={axisTick} axisLine={false} tickLine={false} />
              <Tooltip
                cursor={{ fill: "var(--chart-grid)", opacity: 0.5 }}
                content={({ active, payload, label }) =>
                  active && payload?.length ? (
                    <TooltipBox
                      title={fmt(String(label))}
                      rows={[...payload].reverse().map((p) => ({ name: String(p.dataKey), value: Number(p.value), color: classColor(String(p.dataKey), classes) }))}
                    />
                  ) : null
                }
              />
              {keys.map((k, i) => (
                <Bar
                  key={k}
                  dataKey={k}
                  stackId="day"
                  fill={classColor(k, classes)}
                  stroke="var(--chart-surface)"
                  strokeWidth={1}
                  radius={i === keys.length - 1 ? [4, 4, 0, 0] : 0}
                  maxBarSize={40}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
