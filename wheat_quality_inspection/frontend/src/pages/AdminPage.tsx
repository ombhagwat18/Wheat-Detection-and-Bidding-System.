import { useState } from "react";
import { PageHeader } from "@/components/Layout";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AuditLog, Role, User } from "@/lib/types";
import { useFetch } from "@/lib/useFetch";
import { formatDateTime } from "@/lib/utils";

export default function AdminPage() {
  const { user: me } = useAuth();
  const users = useFetch<User[]>("/admin/users");
  const logs = useFetch<AuditLog[]>("/admin/audit-logs", { limit: 100 });
  const [err, setErr] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<number | null>(null);

  async function update(u: User, patch: Partial<Pick<User, "role" | "is_active">>) {
    setErr(null);
    setSavingId(u.id);
    try {
      const r = await api.patch<User>(`/admin/users/${u.id}`, patch);
      users.setData((cur) => cur?.map((x) => (x.id === u.id ? r.data : x)) ?? null);
      void logs.reload();
    } catch (e) {
      setErr(errorMessage(e, "Update failed."));
    } finally {
      setSavingId(null);
    }
  }

  return (
    <>
      <PageHeader title="Administration" description="Manage accounts and review the audit log." />
      {err && <Alert tone="error" className="mb-4">{err}</Alert>}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Users</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {users.loading && !users.data && (
            <div className="p-5">
              <Spinner />
            </div>
          )}
          {users.error && <Alert tone="error" className="m-5">{users.error}</Alert>}
          {users.data && (
            <Table>
              <THead>
                <TR>
                  <TH>Name</TH>
                  <TH>E-mail</TH>
                  <TH>Role</TH>
                  <TH>Status</TH>
                  <TH>Last sign-in</TH>
                </TR>
              </THead>
              <TBody>
                {users.data.map((u) => {
                  const self = u.id === me?.id;
                  return (
                    <TR key={u.id}>
                      <TD className="font-medium">
                        {u.full_name} {self && <span className="text-xs text-muted-foreground">(you)</span>}
                      </TD>
                      <TD className="max-w-[14rem] truncate">{u.email}</TD>
                      <TD>
                        <Select
                          aria-label={`Role of ${u.email}`}
                          className="h-8 w-32"
                          value={u.role}
                          disabled={self || savingId === u.id}
                          onChange={(e) => update(u, { role: e.target.value as Role })}
                        >
                          <option value="admin">admin</option>
                          <option value="inspector">inspector</option>
                          <option value="viewer">viewer</option>
                        </Select>
                      </TD>
                      <TD>
                        <label className="flex items-center gap-2 text-sm">
                          <input
                            type="checkbox"
                            checked={u.is_active}
                            disabled={self || savingId === u.id}
                            onChange={(e) => update(u, { is_active: e.target.checked })}
                          />
                          {u.is_active ? <Badge variant="good">Active</Badge> : <Badge variant="secondary">Disabled</Badge>}
                        </label>
                      </TD>
                      <TD className="whitespace-nowrap">{formatDateTime(u.last_login_at)}</TD>
                    </TR>
                  );
                })}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Audit log (latest 100)</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {logs.error && <Alert tone="error" className="m-5">{logs.error}</Alert>}
          {logs.data && (
            <Table>
              <THead>
                <TR>
                  <TH>Time</TH>
                  <TH>Action</TH>
                  <TH>User</TH>
                  <TH>Entity</TH>
                  <TH>Details</TH>
                  <TH>IP</TH>
                </TR>
              </THead>
              <TBody>
                {logs.data.map((l) => (
                  <TR key={l.id}>
                    <TD className="whitespace-nowrap">{formatDateTime(l.created_at)}</TD>
                    <TD className="font-mono text-xs">{l.action}</TD>
                    <TD className="tabular">{l.user_id ?? "-"}</TD>
                    <TD className="text-xs">{l.entity_type ? `${l.entity_type} #${l.entity_id}` : "-"}</TD>
                    <TD className="max-w-[22rem] truncate font-mono text-xs" title={l.details ? JSON.stringify(l.details) : ""}>
                      {l.details ? JSON.stringify(l.details) : "-"}
                    </TD>
                    <TD className="text-xs">{l.ip_address ?? "-"}</TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  );
}
