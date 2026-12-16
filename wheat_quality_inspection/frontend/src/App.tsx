import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { Spinner } from "@/components/ui/spinner";
import { useAuth } from "@/lib/auth";
import type { Role } from "@/lib/types";
import AdminPage from "@/pages/AdminPage";
import DashboardPage from "@/pages/DashboardPage";
import HistoryPage from "@/pages/HistoryPage";
import InspectionDetailPage from "@/pages/InspectionDetailPage";
import InspectPage from "@/pages/InspectPage";
import LoginPage from "@/pages/LoginPage";
import ModelsPage from "@/pages/ModelsPage";
import MarketPage from "@/pages/MarketPage";
import SettingsPage from "@/pages/SettingsPage";

function RequireAuth({ children, roles }: { children: JSX.Element; roles?: Role[] }) {
  const { user, loading, hasRole } = useAuth();
  const loc = useLocation();
  if (loading)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  if (roles && !hasRole(...roles)) return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="inspect" element={<RequireAuth roles={["admin", "inspector"]}><InspectPage /></RequireAuth>} />
        <Route path="history" element={<HistoryPage />} />
        <Route path="inspections/:id" element={<InspectionDetailPage />} />
        <Route path="reports" element={<Navigate to="/history?view=reports" replace />} />
        <Route path="market" element={<MarketPage />} />
        <Route path="models" element={<ModelsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="admin" element={<RequireAuth roles={["admin"]}><AdminPage /></RequireAuth>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
