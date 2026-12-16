import { CheckCircle2, RefreshCw, XCircle } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/Layout";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ModelStatus, ModelVersion } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { formatDateTime } from "@/lib/utils";

const fmt = (v: unknown) => (typeof v === "number" ? v.toFixed(3) : "-");

function Metrics({ m }: { m: ModelVersion["metrics"] }) {
  if (!m || !Object.keys(m).length) return <p className="text-sm text-muted-foreground">No evaluation metrics recorded.</p>;
  return (
    <Table>
      <THead>
        <TR>
          <TH>Evaluation</TH>
          <TH className="text-right">Accuracy</TH>
          <TH className="text-right">Balanced acc.</TH>
          <TH className="text-right">Macro F1</TH>
          <TH className="text-right">Images</TH>
        </TR>
      </THead>
      <TBody>
        {Object.entries(m).map(([split, v]) => (
          <TR key={split}>
            <TD>{split.replace(/_/g, " ")}</TD>
            <TD className="tabular text-right">{fmt(v.accuracy)}</TD>
            <TD className="tabular text-right">{fmt(v.balanced_accuracy)}</TD>
            <TD className="tabular text-right">{fmt(v.macro_f1)}</TD>
            <TD className="tabular text-right">{typeof v.n_images === "number" ? v.n_images : "-"}</TD>
          </TR>
        ))}
      </TBody>
    </Table>
  );
}

export default function ModelsPage() {
  const { hasRole } = useAuth();
  const st = useFetch<ModelStatus>("/models/status");
  const mv = useFetch<ModelVersion[]>("/models");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function reload() {
    setBusy(true);
    setErr(null);
    try {
      const r = await api.post<ModelStatus>("/models/reload");
      st.setData(r.data);
      await mv.reload();
    } catch (e) {
      setErr(errorMessage(e, "Reload failed."));
    } finally {
      setBusy(false);
    }
  }

  const c = st.data?.classification;
  const d = st.data?.detection;

  return (
    <>
      <PageHeader
        title="Models"
        description="Loaded models and every registered version. Weights are identified by checksum; files are never served."
        actions={
          hasRole("admin") && (
            <Button variant="outline" onClick={reload} disabled={busy}>
              <RefreshCw aria-hidden className={busy ? "animate-spin" : ""} /> Reload models
            </Button>
          )
        }
      />
      {err && <Alert tone="error" className="mb-4">{err}</Alert>}
      {st.loading && !st.data && <Spinner />}
      {st.error && <Alert tone="error">{st.error}</Alert>}
      {st.data && (
        <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {c?.available ? <CheckCircle2 className="size-4 text-good" aria-hidden /> : <XCircle className="size-4 text-destructive" aria-hidden />}
                Classification
              </CardTitle>
              <CardDescription>{c?.available ? "Loaded and serving requests." : c?.error}</CardDescription>
            </CardHeader>
            {c?.available && (
              <CardContent>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                  <dt className="text-muted-foreground">Model</dt>
                  <dd>{c.name}</dd>
                  <dt className="text-muted-foreground">Version</dt>
                  <dd className="font-mono text-xs">{c.version}</dd>
                  <dt className="text-muted-foreground">Input size</dt>
                  <dd>{c.input_size} px</dd>
                  <dt className="text-muted-foreground">Device</dt>
                  <dd>{c.device === "cpu" ? "CPU (CUDA not available)" : c.device}</dd>
                  <dt className="text-muted-foreground">Uncertain below</dt>
                  <dd>{c.min_confidence !== undefined ? `${(c.min_confidence * 100).toFixed(0)}% confidence` : "-"}</dd>
                  <dt className="text-muted-foreground">Classes</dt>
                  <dd>{c.classes?.join(", ")}</dd>
                </dl>
              </CardContent>
            )}
          </Card>
          {([
            ["Kernel regions (YOLO)", d, "DETECTOR_WEIGHTS"],
            ["Multi-grain detector (YOLO)", st.data.grain, "GRAIN_DETECTOR_WEIGHTS"],
          ] as const).map(([title, x, env]) => (
            <Card key={env}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  {x?.available ? <CheckCircle2 className="size-4 text-good" aria-hidden /> : <XCircle className="size-4 text-muted-foreground" aria-hidden />}
                  {title}
                </CardTitle>
                <CardDescription>{x?.available ? "Loaded and serving requests." : x?.reason ?? "Not reported by the server."}</CardDescription>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">
                {x?.available ? (
                  <p>{x.name} · v{x.version} · classes: {x.classes?.join(", ")}</p>
                ) : (
                  <p>
                    Set <code className="rounded bg-muted px-1">{env}</code> in the server's .env to a trained best.pt, then reload models.
                  </p>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <h2 className="mb-3 text-base font-semibold">Registered versions</h2>
      {mv.error && <Alert tone="error">{mv.error}</Alert>}
      <div className="space-y-4">
        {mv.data?.map((m) => (
          <Card key={m.id}>
            <CardHeader className="flex-row flex-wrap items-start justify-between gap-2 space-y-0">
              <div>
                <CardTitle>
                  {m.name} <span className="font-mono text-xs font-normal text-muted-foreground">v{m.version}</span>
                </CardTitle>
                <CardDescription>
                  {m.task} · {m.architecture} · registered {formatDateTime(m.created_at)}
                </CardDescription>
              </div>
              {m.is_active ? <Badge variant="good">Active</Badge> : <Badge variant="secondary">Inactive</Badge>}
            </CardHeader>
            <CardContent className="space-y-3">
              <Metrics m={m.metrics} />
              {m.notes && <p className="text-xs text-muted-foreground">{m.notes}</p>}
              <p className="font-mono text-[11px] text-muted-foreground">MD5 {m.checkpoint_md5}</p>
            </CardContent>
          </Card>
        ))}
      </div>
    </>
  );
}
