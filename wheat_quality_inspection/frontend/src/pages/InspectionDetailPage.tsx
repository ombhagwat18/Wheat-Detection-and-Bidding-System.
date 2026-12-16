import { ArrowLeft, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { InspectionResults } from "@/components/InspectionResults";
import { PageHeader } from "@/components/Layout";
import { StatusBadge } from "@/components/results";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog, DialogClose, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Inspection, ModelStatus } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { formatDateTime } from "@/lib/utils";

export default function InspectionDetailPage() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const { data, error, loading } = useFetch<Inspection>(`/inspections/${Number(id)}`);
  const { data: status } = useFetch<ModelStatus>("/models/status");
  const [delError, setDelError] = useState<string | null>(null);
  const canDelete = !!data && !!user && (user.role === "admin" || (user.role === "inspector" && data.user?.id === user.id));

  async function remove() {
    try {
      await api.delete(`/inspections/${data!.id}`);
      nav("/history", { replace: true });
    } catch (e) {
      setDelError(errorMessage(e, "Delete failed."));
    }
  }

  return (
    <>
      <Button variant="ghost" size="sm" className="mb-3 -ml-2" asChild>
        <Link to="/history">
          <ArrowLeft aria-hidden /> History
        </Link>
      </Button>
      {loading && <Spinner />}
      {error && <Alert tone="error" title="Could not load the inspection">{error}</Alert>}
      {data && (
        <>
          <PageHeader
            title={`Inspection #${data.id}`}
            description={data.sample_label ?? undefined}
            actions={
              canDelete && (
                <Dialog>
                  <DialogTrigger asChild>
                    <Button variant="outline">
                      <Trash2 aria-hidden /> Delete
                    </Button>
                  </DialogTrigger>
                  <DialogContent
                    title={`Delete inspection #${data.id}?`}
                    description="This permanently removes its results and stored images. It cannot be undone."
                  >
                    {delError && <Alert tone="error">{delError}</Alert>}
                    <div className="flex justify-end gap-2">
                      <DialogClose asChild>
                        <Button variant="outline">Cancel</Button>
                      </DialogClose>
                      <Button variant="destructive" onClick={remove}>
                        Delete
                      </Button>
                    </div>
                  </DialogContent>
                </Dialog>
              )
            }
          />
          <Card className="mb-4">
            <CardContent className="grid grid-cols-2 gap-4 p-4 text-sm md:grid-cols-5">
              <div>
                <p className="text-xs text-muted-foreground">Status</p>
                <StatusBadge status={data.status} />
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Analysis</p>
                <p className="capitalize">{data.mode}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Created</p>
                <p>{formatDateTime(data.created_at)}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Inspector</p>
                <p className="truncate">{data.user?.full_name ?? "-"}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Images</p>
                <p className="tabular">{data.n_images}</p>
              </div>
              {data.notes && (
                <div className="col-span-2 md:col-span-5">
                  <p className="text-xs text-muted-foreground">Notes</p>
                  <p className="whitespace-pre-wrap">{data.notes}</p>
                </div>
              )}
            </CardContent>
          </Card>
          <InspectionResults inspection={data} classes={status?.classification.classes} />
        </>
      )}
    </>
  );
}
