import { ChevronDown, Cpu, History, LayoutDashboard, LogOut, Menu, Microscope, Settings, ShieldCheck, Store, Wheat, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/lib/auth";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";

const NAV: { to: string; label: string; icon: typeof Wheat; roles?: Role[] }[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/inspect", label: "Inspect", icon: Microscope, roles: ["admin", "inspector"] },
  { to: "/history", label: "History", icon: History },
  { to: "/market", label: "Market", icon: Store },
];

const ACCOUNT: { to: string; label: string; icon: typeof Wheat; roles?: Role[] }[] = [
  { to: "/settings", label: "Settings", icon: Settings },
  { to: "/models", label: "Models", icon: Cpu },
  { to: "/admin", label: "Users & audit log", icon: ShieldCheck, roles: ["admin"] },
];

function AccountMenu() {
  const { user, logout, hasRole } = useAuth();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  if (!user) return null;
  const initials = user.full_name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex items-center gap-2 rounded-full py-1 pl-1 pr-2 text-sidebar-foreground hover:bg-white/10"
      >
        <span className="flex size-8 items-center justify-center rounded-full bg-amber-500/90 text-xs font-semibold text-[#1d2a20]">{initials}</span>
        <span className="hidden text-sm sm:block">{user.full_name}</span>
        <ChevronDown className="size-4 opacity-70" aria-hidden />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-40 mt-2 w-64 overflow-hidden rounded-lg border bg-card text-card-foreground shadow-lg">
          <div className="border-b p-3">
            <p className="truncate text-sm font-medium">{user.full_name}</p>
            <p className="truncate text-xs text-muted-foreground">{user.email}</p>
            <Badge variant="secondary" className="mt-2 capitalize">{user.role}</Badge>
          </div>
          <div className="p-1">
            {ACCOUNT.filter((a) => !a.roles || hasRole(...a.roles)).map(({ to, label, icon: Icon }) => (
              <Link key={to} to={to} role="menuitem" className="flex items-center gap-2.5 rounded-md px-3 py-2 text-sm hover:bg-muted">
                <Icon className="size-4 text-muted-foreground" aria-hidden /> {label}
              </Link>
            ))}
            <button type="button" role="menuitem" onClick={logout} className="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-sm hover:bg-muted">
              <LogOut className="size-4 text-muted-foreground" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export function Layout() {
  const { hasRole } = useAuth();
  const [open, setOpen] = useState(false);
  const items = NAV.filter((n) => !n.roles || hasRole(...n.roles));
  const link = (mobile: boolean) =>
    ({ isActive }: { isActive: boolean }) =>
      cn(
        "flex items-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors",
        mobile ? "text-sidebar-foreground/80 hover:bg-white/10" : "text-sidebar-foreground/75 hover:bg-white/10 hover:text-sidebar-foreground",
        isActive && "bg-white/15 text-sidebar-foreground",
      );

  return (
    <div className="min-h-screen">
      {/* Government-portal style band: tricolour strip, then the app bar. */}
      <div className="flex h-1" aria-hidden>
        <span className="flex-1 bg-[#ff9933]" />
        <span className="flex-1 bg-white" />
        <span className="flex-1 bg-[#138808]" />
      </div>
      <header className="sticky top-0 z-30 bg-sidebar shadow-sm">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center gap-4 px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex size-8 items-center justify-center rounded-md bg-amber-500/90 text-[#1d2a20]">
              <Wheat className="size-5" aria-hidden />
            </span>
            <span className="leading-tight">
              <span className="block text-sm font-semibold text-sidebar-foreground">WheatVision QC</span>
              <span className="block text-[10px] uppercase tracking-wider text-sidebar-foreground/60">Grain quality & mandi prices</span>
            </span>
          </Link>
          <nav className="ml-4 hidden items-center gap-1 md:flex" aria-label="Main">
            {items.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === "/"} className={link(false)}>
                <Icon className="size-4" aria-hidden /> {label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <AccountMenu />
            <button
              type="button"
              className="rounded-md p-2 text-sidebar-foreground hover:bg-white/10 md:hidden"
              aria-label={open ? "Close menu" : "Open menu"}
              aria-expanded={open}
              onClick={() => setOpen((o) => !o)}
            >
              {open ? <X className="size-5" /> : <Menu className="size-5" />}
            </button>
          </div>
        </div>
        {open && (
          <nav className="flex flex-col gap-0.5 border-t border-white/10 p-2 md:hidden" aria-label="Main">
            {items.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === "/"} onClick={() => setOpen(false)} className={link(true)}>
                <Icon className="size-4" aria-hidden /> {label}
              </NavLink>
            ))}
          </nav>
        )}
      </header>
      <main className="mx-auto min-w-0 max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8">
        <Outlet />
      </main>
      <footer className="border-t py-4 text-center text-xs text-muted-foreground">
        Decision support only, not an official grade. Mandi prices: Agmarknet via data.gov.in (Open Government Data, India).
      </footer>
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}
