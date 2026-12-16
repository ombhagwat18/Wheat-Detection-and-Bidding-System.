import { Monitor, Moon, Sun } from "lucide-react";
import { useState, type FormEvent } from "react";
import { PageHeader } from "@/components/Layout";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useTheme, type ThemePref } from "@/lib/theme";
import { cn, formatDateTime } from "@/lib/utils";

export default function SettingsPage() {
  const { user, refresh } = useAuth();
  const { pref, setPref } = useTheme();
  const [name, setName] = useState(user?.full_name ?? "");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [msg, setMsg] = useState<{ tone: "info" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (pw && pw !== pw2) return setMsg({ tone: "error", text: "The two passwords do not match." });
    const body: Record<string, string> = {};
    if (name.trim() && name.trim() !== user?.full_name) body.full_name = name.trim();
    if (pw) body.password = pw;
    if (!Object.keys(body).length) return setMsg({ tone: "info", text: "Nothing to save." });
    setBusy(true);
    try {
      await api.patch("/users/me", body);
      await refresh();
      setPw("");
      setPw2("");
      setMsg({ tone: "info", text: "Profile saved." });
    } catch (err) {
      setMsg({ tone: "error", text: errorMessage(err, "Could not save.") });
    } finally {
      setBusy(false);
    }
  }

  const themes: { v: ThemePref; label: string; icon: typeof Sun }[] = [
    { v: "system", label: "System", icon: Monitor },
    { v: "light", label: "Light", icon: Sun },
    { v: "dark", label: "Dark", icon: Moon },
  ];

  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-4xl gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Profile</CardTitle>
            <CardDescription>
              {user?.email} · <span className="capitalize">{user?.role}</span> · member since {formatDateTime(user?.created_at)}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-3" onSubmit={save}>
              <div className="space-y-1.5">
                <Label htmlFor="fn">Full name</Label>
                <Input id="fn" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pw">New password</Label>
                <Input id="pw" type="password" minLength={8} maxLength={72} autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="pw2">Repeat new password</Label>
                <Input id="pw2" type="password" minLength={8} maxLength={72} autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
              </div>
              {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
              <Button type="submit" disabled={busy}>
                {busy ? "Saving…" : "Save"}
              </Button>
            </form>
          </CardContent>
        </Card>
        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Appearance</CardTitle>
            <CardDescription>Stored in this browser only.</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Theme">
              {themes.map(({ v, label, icon: Icon }) => (
                <button
                  key={v}
                  type="button"
                  role="radio"
                  aria-checked={pref === v}
                  onClick={() => setPref(v)}
                  className={cn(
                    "flex flex-col items-center gap-1.5 rounded-md border p-3 text-sm transition-colors",
                    pref === v ? "border-primary bg-primary/5 font-medium" : "hover:bg-muted",
                  )}
                >
                  <Icon className="size-4" aria-hidden />
                  {label}
                </button>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
