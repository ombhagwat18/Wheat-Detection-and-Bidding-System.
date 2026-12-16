import { AlertTriangle, Info, XCircle } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

type Tone = "info" | "warn" | "error";
const tones: Record<Tone, { cls: string; Icon: typeof Info }> = {
  info: { cls: "border-border bg-muted/60 text-foreground", Icon: Info },
  warn: { cls: "border-warn/40 bg-warn/10 text-foreground", Icon: AlertTriangle },
  error: { cls: "border-destructive/40 bg-destructive/10 text-foreground", Icon: XCircle },
};

export function Alert({
  tone = "info",
  title,
  children,
  className,
}: {
  tone?: Tone;
  title?: string;
  children?: React.ReactNode;
  className?: string;
}) {
  const { cls, Icon } = tones[tone];
  return (
    <div role={tone === "error" ? "alert" : "status"} className={cn("flex gap-3 rounded-md border p-3 text-sm", cls, className)}>
      <Icon
        className={cn("mt-0.5 size-4 shrink-0", tone === "warn" && "text-warn", tone === "error" && "text-destructive")}
        aria-hidden
      />
      <div className="min-w-0 space-y-1">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className="text-muted-foreground [overflow-wrap:anywhere]">{children}</div>}
      </div>
    </div>
  );
}
