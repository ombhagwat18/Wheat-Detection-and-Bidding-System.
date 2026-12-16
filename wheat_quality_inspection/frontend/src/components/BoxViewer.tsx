import { useMemo, useState } from "react";
import { AuthImage } from "@/components/AuthImage";
import type { DetectionBox } from "@/lib/types";
import { UNCLASSIFIED, classColor, cn, formatPct, grainLabel } from "@/lib/utils";

/**
 * Original photo with every detected box drawn as an SVG overlay in the image's own pixel space, so boxes stay
 * aligned at any display size. Hover or focus a box for its class and confidence; toggle classes in the legend.
 */
export function BoxViewer({
  src,
  alt,
  width,
  height,
  objects,
  classes,
}: {
  src: string | null;
  alt: string;
  width: number;
  height: number;
  objects: DetectionBox[];
  classes: string[];
}) {
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [hover, setHover] = useState<number | null>(null);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    objects.forEach((o) => (c[o.class_name] = (c[o.class_name] ?? 0) + 1));
    return c;
  }, [objects]);
  const order = [...classes.filter((c) => counts[c]), ...Object.keys(counts).filter((c) => !classes.includes(c))];
  const sw = Math.max(2, Math.round(Math.min(width, height) / 300));
  const h = hover !== null ? objects[hover] : null;

  function toggle(c: string) {
    setHidden((cur) => {
      const n = new Set(cur);
      if (n.has(c)) n.delete(c);
      else n.add(c);
      return n;
    });
  }

  return (
    <div className="space-y-2">
      <div className="relative overflow-hidden rounded-md bg-muted" style={{ aspectRatio: `${width} / ${height}` }}>
        <AuthImage src={src} alt={alt} className="absolute inset-0 size-full" />
        <svg viewBox={`0 0 ${width} ${height}`} className="absolute inset-0 size-full" role="group" aria-label={`${objects.length} detected objects`}>
          {objects.map((o, i) => {
            if (hidden.has(o.class_name)) return null;
            const [x1, y1, x2, y2] = o.box;
            const col = classColor(o.class_name, classes);
            return (
              <rect
                key={i}
                x={x1}
                y={y1}
                width={x2 - x1}
                height={y2 - y1}
                rx={sw * 2}
                fill={hover === i ? col : "transparent"}
                fillOpacity={0.22}
                stroke={col}
                strokeWidth={hover === i ? sw * 2 : sw}
                tabIndex={0}
                aria-label={`${grainLabel(o.class_name)}, ${formatPct(o.confidence, 0)} confidence`}
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                className="cursor-pointer outline-none"
              />
            );
          })}
        </svg>
        {h && (
          <div className="pointer-events-none absolute left-2 top-2 rounded-md border bg-card/95 px-2.5 py-1.5 text-xs shadow-md">
            <p className="flex items-center gap-1.5 font-medium">
              <span className="size-2.5 rounded-sm" style={{ background: classColor(h.class_name, classes) }} aria-hidden />
              {grainLabel(h.class_name)}
            </p>
            <p className="text-muted-foreground">confidence {formatPct(h.confidence, 0)}</p>
          </div>
        )}
      </div>
      {order.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Classes shown (click to hide or show)">
          {order.map((c) => (
            <li key={c}>
              <button
                type="button"
                onClick={() => toggle(c)}
                aria-pressed={!hidden.has(c)}
                className={cn("inline-flex items-center gap-1.5 rounded-md border px-2 py-1 text-xs transition-opacity", hidden.has(c) && "opacity-45")}
              >
                <span className="size-2.5 rounded-sm" style={{ background: classColor(c, classes) }} aria-hidden />
                {grainLabel(c)}
                <span className="font-medium">{counts[c]}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Lot summary for a multi-grain photo: share of each kernel class as one tall segmented bar plus a count list. */
export function GrainComposition({ counts, classes }: { counts: Record<string, number>; classes: string[] }) {
  const order = [...classes.filter((c) => counts[c]), ...Object.keys(counts).filter((c) => !classes.includes(c) && counts[c])];
  const total = order.reduce((s, c) => s + counts[c], 0);
  if (!total) return <p className="text-sm text-muted-foreground">No kernels detected.</p>;
  if (order.every((c) => c === UNCLASSIFIED)) {
    return (
      <div className="space-y-2">
        <div className="rounded-md bg-muted/60 p-3">
          <p className="text-xs text-muted-foreground">Objects found</p>
          <p className="text-3xl font-semibold">{total.toLocaleString("en-IN")}</p>
        </div>
        <p className="text-xs text-muted-foreground">
          Kernels and impurities are counted together. Quality classes are turned off because they were right on only
          half the kernels in testing.
        </p>
      </div>
    );
  }
  const normal = counts.normal ?? 0;
  const impurity = counts.impurity ?? 0;
  const kernels = total - impurity;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2">
        <div className="rounded-md bg-muted/60 p-2.5">
          <p className="text-xs text-muted-foreground">Kernels found</p>
          <p className="text-xl font-semibold">{kernels}</p>
        </div>
        <div className="rounded-md bg-muted/60 p-2.5">
          <p className="text-xs text-muted-foreground">Sound (normal)</p>
          <p className="text-xl font-semibold">{kernels ? `${((100 * normal) / kernels).toFixed(0)}%` : "-"}</p>
        </div>
        <div className="rounded-md bg-muted/60 p-2.5">
          <p className="text-xs text-muted-foreground">Impurities</p>
          <p className="text-xl font-semibold">{impurity}</p>
        </div>
      </div>
      <div className="flex h-7 gap-0.5 overflow-hidden" role="img" aria-label="Share of each class among detected objects">
        {order.map((c) => {
          const pct = (100 * counts[c]) / total;
          return (
            <div
              key={c}
              className="flex items-center rounded px-1.5 text-[11px] font-medium text-white"
              style={{ width: `${pct}%`, background: classColor(c, classes) }}
              title={`${grainLabel(c)}: ${counts[c]} (${pct.toFixed(0)}%)`}
            >
              {pct >= 9 ? `${pct.toFixed(0)}%` : ""}
            </div>
          );
        })}
      </div>
      <ul className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-4">
        {order.map((c) => (
          <li key={c} className="flex items-center gap-1.5">
            <span className="size-2.5 shrink-0 rounded-sm" style={{ background: classColor(c, classes) }} aria-hidden />
            <span className="truncate text-muted-foreground">{grainLabel(c)}</span>
            <span className="ml-auto font-medium">{counts[c]}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
