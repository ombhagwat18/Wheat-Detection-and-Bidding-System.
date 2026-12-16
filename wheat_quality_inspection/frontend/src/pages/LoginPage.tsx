import { Wheat } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function LoginPage() {
  const { user, login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const loc = useLocation();
  const from = (loc.state as { from?: string } | null)?.from ?? "/";

  if (user) return <Navigate to={from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (mode === "register" && new TextEncoder().encode(password).length > 72) {
      setError("Password must be at most 72 bytes.");
      return;
    }
    setBusy(true);
    try {
      if (mode === "login") await login(email.trim(), password);
      else await register(email.trim(), fullName.trim(), password);
      nav(from, { replace: true });
    } catch (err) {
      setError(errorMessage(err, mode === "login" ? "Sign-in failed." : "Registration failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1fr_minmax(420px,520px)]">
      <section className="relative hidden flex-col justify-between overflow-hidden bg-sidebar p-10 text-sidebar-foreground lg:flex">
        <div className="flex items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-md bg-amber-500/90 text-[#1d2a20]">
            <Wheat className="size-5" aria-hidden />
          </span>
          <span className="font-semibold">WheatVision QC</span>
        </div>
        <div className="max-w-md space-y-4">
          <h1 className="text-3xl font-semibold leading-tight">Wheat kernel quality inspection</h1>
          <p className="text-sm leading-relaxed text-sidebar-foreground/75">
            Upload close-up photos of single wheat kernels. A MobileNetV3 classifier labels each image as healthy, damaged,
            healthy-70-60 or healthy-50-40, flags uncertain results, and records every inspection for history and reports.
          </p>
          <p className="text-xs leading-relaxed text-sidebar-foreground/55">
            Labels are image-level model predictions, not physical grain counts or official grades. The model was evaluated on
            the WheatVision dataset and has not been validated on photos from other setups.
          </p>
        </div>
        <svg className="pointer-events-none absolute -bottom-10 -right-10 h-80 w-80 text-white/[0.04]" viewBox="0 0 24 24" aria-hidden>
          <path
            fill="currentColor"
            d="M12 2c2 3 2 6 0 9-2-3-2-6 0-9Zm0 9c3 0 5 2 6 5-3 0-5-2-6-5Zm0 0c-3 0-5 2-6 5 3 0 5-2 6-5Zm-.75 0h1.5v11h-1.5z"
          />
        </svg>
      </section>

      <section className="flex items-center justify-center p-4 sm:p-8">
        <Card className="w-full max-w-sm">
          <CardHeader>
            <CardTitle className="text-lg">{mode === "login" ? "Sign in" : "Create an account"}</CardTitle>
            <CardDescription>
              {mode === "login"
                ? "Use the e-mail and password you registered with."
                : "The first account on a new installation becomes the administrator."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={submit} noValidate={false}>
              {mode === "register" && (
                <div className="space-y-1.5">
                  <Label htmlFor="name">Full name</Label>
                  <Input id="name" required maxLength={120} value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" />
                </div>
              )}
              <div className="space-y-1.5">
                <Label htmlFor="email">E-mail</Label>
                <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="password">Password</Label>
                <Input
                  id="password"
                  type="password"
                  required
                  minLength={mode === "register" ? 8 : 1}
                  maxLength={72}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                />
                {mode === "register" && <p className="text-xs text-muted-foreground">8 to 72 characters.</p>}
              </div>
              {error && <Alert tone="error">{error}</Alert>}
              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
              </Button>
            </form>
            <p className="mt-4 text-center text-sm text-muted-foreground">
              {mode === "login" ? "No account yet?" : "Already registered?"}{" "}
              <button
                type="button"
                className="font-medium text-primary underline-offset-4 hover:underline"
                onClick={() => {
                  setMode(mode === "login" ? "register" : "login");
                  setError(null);
                }}
              >
                {mode === "login" ? "Create one" : "Sign in"}
              </button>
            </p>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
