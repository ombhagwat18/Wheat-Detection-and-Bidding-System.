import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { api, errorMessage, tokenStore } from "@/lib/api";
import { AuthProvider } from "@/lib/auth";
import { ThemeProvider } from "@/lib/theme";
import type { Dashboard, Inspection, ModelStatus, User } from "@/lib/types";
import { classColor, dayBoundary, screenFile } from "@/lib/utils";

// All network calls go through the shared axios instance; tests replace its adapter-level methods.
const admin: User = { id: 1, email: "a@example.com", full_name: "Ada Admin", role: "admin", is_active: true, created_at: "2026-12-13T10:00:00Z", last_login_at: null };
const viewer: User = { ...admin, id: 3, email: "v@example.com", full_name: "Vic Viewer", role: "viewer" };
const status: ModelStatus = {
  classification: { available: true, error: null, name: "mobilenet_v3_small_320", version: "303f60962262", classes: ["healthy", "damaged", "healthy-70-60", "healthy-50-40"], input_size: 320, device: "cpu", min_confidence: 0.6 },
  detection: { available: false, reason: "No detection model configured (DETECTOR_WEIGHTS is empty)." },
  grain: { available: false, reason: "No grain model configured (GRAIN_DETECTOR_WEIGHTS is empty)." },
};
const market = {
  configured: true, refreshing: false, source: "https://www.data.gov.in/", unit: "Rs per quintal", last_fetched: "2026-12-15T10:00:00Z",
  commodities: [{ commodity: "Wheat", date: "2026-12-15", markets: 10, min_modal: 2540, max_modal: 4250, median_modal: 3000, previous_date: null, previous_median_modal: null }],
  official_links: [{ name: "e-NAM (National Agriculture Market)", url: "https://enam.gov.in/web/", what: "Online trading." }],
  note: "Reference prices only.",
};
const emptyDash: Dashboard = {
  total_inspections: 0, total_images: 0, images_by_status: {}, images_classified: 0, images_failed: 0, uncertain: 0,
  label_counts: {}, label_counts_all: {}, mean_confidence: null, images_with_quality_warnings: 0, detection_inspections: 0,
  detection_objects: 0, detection_counts: {}, models_used: [], note: "Counts are images, not physical grain counts.", recent: [], daily: [], scope: "all",
};

function renderApp(path = "/") {
  return render(
    <ThemeProvider>
      <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </ThemeProvider>,
  );
}

function mockGet(routes: Record<string, unknown>) {
  return vi.spyOn(api, "get").mockImplementation(async (url: string) => {
    const key = Object.keys(routes).find((k) => url === k || url.startsWith(k + "?"));
    if (!key) throw Object.assign(new Error(`unmocked GET ${url}`), { isAxiosError: false });
    return { data: routes[key], status: 200, headers: {} } as never;
  });
}

beforeEach(() => {
  vi.restoreAllMocks();
});

describe("authentication", () => {
  it("redirects to the sign-in page without a token", async () => {
    renderApp("/history");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in and shows the dashboard built from API data", async () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: { access_token: "tok", token_type: "bearer", expires_in: 7200, user: admin } } as never);
    mockGet({ "/dashboard": emptyDash, "/models/status": status, "/market": market });
    renderApp("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("E-mail"), "a@example.com");
    await user.type(screen.getByLabelText("Password"), "secret-pass");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(post).toHaveBeenCalledWith("/auth/login", { email: "a@example.com", password: "secret-pass" });
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(await screen.findByText("No inspections yet")).toBeInTheDocument();
    expect(tokenStore.get()).toBe("tok");
  });

  it("shows the server's error message on a failed sign-in", async () => {
    vi.spyOn(api, "post").mockRejectedValue(
      Object.assign(new Error("401"), { isAxiosError: true, response: { status: 401, data: { detail: { message: "Incorrect e-mail or password." } } } }),
    );
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("E-mail"), "a@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect e-mail or password.");
  });
});

describe("role-based navigation", () => {
  it("hides inspection and administration from viewers", async () => {
    tokenStore.set("tok");
    mockGet({ "/users/me": viewer, "/dashboard": emptyDash, "/models/status": status, "/market": market });
    renderApp("/admin");
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation", { name: "Main" })[0];
    expect(within(nav).queryByText("Inspect")).not.toBeInTheDocument();
    expect(within(nav).getByText("History")).toBeInTheDocument();
    expect(within(nav).getByText("Market")).toBeInTheDocument();
    expect(within(nav).getAllByRole("link")).toHaveLength(3);
    await userEvent.setup().click(screen.getByRole("button", { name: /Vic Viewer/ }));
    expect(screen.queryByRole("menuitem", { name: /Users & audit log/ })).not.toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /Settings/ })).toBeInTheDocument();
  });
});

describe("market", () => {
  it("shows a crop photo, plain and Hindi names, and photo credits on each tile", async () => {
    tokenStore.set("tok");
    mockGet({
      "/users/me": viewer, "/models/status": status, "/market/states": [], "/market/trend": [], "/market/prices": [],
      "/market": { ...market, commodities: [...market.commodities, { ...market.commodities[0], commodity: "Mustard", median_modal: 6500 }] },
    });
    renderApp("/market");
    const wheatTile = await screen.findByRole("button", { name: /Wheat गेहूँ/ });
    expect(within(wheatTile).getByRole("img", { name: "Wheat grain" })).toBeInTheDocument();
    expect(within(wheatTile).getByText(/₹30\/kg/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Mustard seed सरसों/ })).toBeInTheDocument();
    expect(screen.getByText("Photo credits")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "“Wheatberries”" })).toHaveAttribute("href", "https://commons.wikimedia.org/wiki/File:Wheatberries.jpg");
  });
});

describe("dashboard", () => {
  it("renders counts exactly as returned by the API", async () => {
    tokenStore.set("tok");
    const dash: Dashboard = {
      ...emptyDash, total_inspections: 3, total_images: 7, images_classified: 6, uncertain: 2, images_failed: 1, mean_confidence: 0.8123,
      label_counts_all: { healthy: 4, damaged: 2 }, label_counts: { healthy: 3, damaged: 1 },
      recent: [{ id: 9, mode: "classification", status: "partial", sample_label: "Lot A", n_images: 3, n_failed: 1, created_at: "2026-12-13T10:00:00Z", user_email: "a@example.com", labels: { healthy: 2 }, n_uncertain: 1, n_objects: 0 }],
    };
    mockGet({ "/users/me": admin, "/dashboard": dash, "/models/status": status, "/market": market });
    renderApp("/");
    expect(await screen.findByText("Lot A")).toBeInTheDocument();
    expect(screen.getByText("81.2%")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /67% of classified kernels are healthy/ })).toBeInTheDocument();
    expect(await screen.findByText("₹3,000")).toBeInTheDocument();
    expect(screen.getByText("Partial")).toBeInTheDocument();
  });
});

describe("inspection page", () => {
  it("disables detection while no model is loaded, uploads, and keeps classification and detection apart", async () => {
    tokenStore.set("tok");
    mockGet({ "/users/me": admin, "/models/status": status });
    const result: Inspection = {
      id: 12, mode: "classification", status: "completed", source: "upload", sample_label: null, notes: null, n_images: 1,
      created_at: "2026-12-13T10:00:00Z", completed_at: "2026-12-13T10:00:01Z", user: admin,
      images: [{
        id: 5, original_filename: "kernel.jpg", status: "ok", error_message: null, width: 512, height: 512, size_bytes: 1000,
        original_image_url: null, heatmap_image_url: null,
        quality: { brightness: 150, contrast: 40, sharpness: 20, n_objects: 1, foreground: 0.1, border_spread: 5, scene_ok: true, warnings: [] },
        classification: { kind: "classification", model: { id: 1, name: "mobilenet_v3_small_320", task: "classification", architecture: "mobilenet_v3_small", version: "303f60962262" }, label: "damaged", confidence: 0.91, probabilities: { healthy: 0.05, damaged: 0.91, "healthy-70-60": 0.03, "healthy-50-40": 0.01 }, uncertain: false, inference_ms: 40, note: "Image-level classification of one kernel. Not a grain count." },
        detection: null,
      }],
    };
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: result } as never);
    renderApp("/inspect");
    const det = await screen.findByRole("radio", { name: /outline and marked regions/ });
    await waitFor(() => expect(det).toBeDisabled());
    expect(screen.getByRole("radio", { name: /Multi-grain/ })).toBeDisabled();
    expect(screen.getByText(/GRAIN_DETECTOR_WEIGHTS is empty/)).toBeInTheDocument();

    const user = userEvent.setup();
    const file = new File([new Uint8Array([0xff, 0xd8, 0xff, 1, 2, 3])], "kernel.jpg", { type: "image/jpeg" });
    await user.upload(screen.getByLabelText("Choose image files"), file);
    await user.click(screen.getByRole("button", { name: /Inspect 1 image/ }));
    const fd = post.mock.calls[0][1] as FormData;
    expect(post.mock.calls[0][0]).toBe("/inspections");
    expect(fd.get("mode")).toBe("classification");
    expect((fd.get("files") as File).name).toBe("kernel.jpg");

    expect(await screen.findByText("Results · inspection #12")).toBeInTheDocument();
    expect(screen.getByText("Image-level classification")).toBeInTheDocument();
    expect(screen.queryByText("Object detection")).not.toBeInTheDocument();
    expect(screen.getByText(/Not a grain count/)).toBeInTheDocument();
    expect(screen.getAllByText("91.0%").length).toBeGreaterThan(0);
  });

  it("screens out unsupported and oversized files before upload", async () => {
    tokenStore.set("tok");
    mockGet({ "/users/me": admin, "/models/status": status });
    renderApp("/inspect");
    const user = userEvent.setup({ applyAccept: false });
    const gif = new File(["GIF89a"], "anim.gif", { type: "image/gif" });
    await user.upload(await screen.findByLabelText("Choose image files"), gif);
    expect(await screen.findByText(/Unsupported type/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Inspect/ })).toBeDisabled();
  });
});

describe("multi-grain results", () => {
  it("draws one box per detected kernel and summarises the lot", async () => {
    tokenStore.set("tok");
    const grainStatus = { ...status, grain: { available: true, reason: "loaded", name: "grain_v1", version: "abc", classes: ["normal", "broken"] } };
    mockGet({ "/users/me": admin, "/models/status": grainStatus });
    const objects = [
      { class_id: 0, class_name: "normal", confidence: 0.9, box: [10, 10, 60, 50], polygon: null },
      { class_id: 0, class_name: "normal", confidence: 0.8, box: [100, 10, 150, 50], polygon: null },
      { class_id: 5, class_name: "broken", confidence: 0.7, box: [10, 100, 60, 140], polygon: null },
    ];
    const result: Inspection = {
      id: 30, mode: "grain", status: "completed", source: "upload", sample_label: "Lot B", notes: null, n_images: 1,
      created_at: "2026-12-15T10:00:00Z", completed_at: "2026-12-15T10:00:02Z", user: admin,
      images: [{
        id: 8, original_filename: "tray.jpg", status: "ok", error_message: null, width: 400, height: 300, size_bytes: 5000,
        original_image_url: "/api/v1/images/8/original", heatmap_image_url: null, quality: null, classification: null,
        detection: { kind: "detection", model: { id: 3, name: "grain_v1", task: "grain", architecture: "ultralytics-detect", version: "abc" }, objects, counts: { normal: 2, broken: 1 }, total_objects: 3, inference_ms: 120, annotated_image_url: null, note: "Each box is one kernel." },
      }],
    };
    vi.spyOn(api, "post").mockResolvedValue({ data: result } as never);
    renderApp("/inspect");
    const user = userEvent.setup();
    const grain = await screen.findByRole("radio", { name: /Multi-grain/ });
    await waitFor(() => expect(grain).toBeEnabled());
    await user.click(grain);
    await user.upload(screen.getByLabelText("Choose image files"), new File([new Uint8Array([0xff, 0xd8, 0xff])], "tray.jpg", { type: "image/jpeg" }));
    await user.click(screen.getByRole("button", { name: /Inspect 1 image/ }));
    expect(await screen.findByRole("group", { name: "3 detected objects" })).toBeInTheDocument();
    expect(screen.getAllByLabelText(/normal, \d+% confidence/)).toHaveLength(2);
    expect(screen.getByText("Kernels found").nextSibling).toHaveTextContent("3");
    expect(screen.getByText("Sound (normal)").nextSibling).toHaveTextContent("67%");
  });
});

describe("multi-grain count only", () => {
  it("shows the object count and no quality share when classes are off", async () => {
    tokenStore.set("tok");
    const grainStatus = { ...status, grain: { available: true, reason: "loaded", name: "grain_v1", version: "abc", classes: ["unclassified"] } };
    mockGet({ "/users/me": admin, "/models/status": grainStatus });
    const objects = [
      { class_id: 0, class_name: "unclassified", confidence: 0.9, box: [10, 10, 60, 50], polygon: null },
      { class_id: 0, class_name: "unclassified", confidence: 0.8, box: [100, 10, 150, 50], polygon: null },
    ];
    const result: Inspection = {
      id: 31, mode: "grain", status: "completed", source: "upload", sample_label: null, notes: null, n_images: 1,
      created_at: "2026-12-16T10:00:00Z", completed_at: "2026-12-16T10:00:02Z", user: admin,
      images: [{
        id: 9, original_filename: "tray.png", status: "ok", error_message: null, width: 400, height: 300, size_bytes: 5000,
        original_image_url: "/api/v1/images/9/original", heatmap_image_url: null, quality: null, classification: null,
        detection: { kind: "detection", model: { id: 3, name: "grain_v1", task: "grain", architecture: "ultralytics-detect", version: "abc" }, objects, counts: { unclassified: 2 }, total_objects: 2, inference_ms: 900, annotated_image_url: null, note: "Each box is one object." },
      }],
    };
    vi.spyOn(api, "post").mockResolvedValue({ data: result } as never);
    renderApp("/inspect");
    const user = userEvent.setup();
    const grain = await screen.findByRole("radio", { name: /Multi-grain · count every kernel/ });
    await waitFor(() => expect(grain).toBeEnabled());
    await user.click(grain);
    await user.upload(screen.getByLabelText("Choose image files"), new File([new Uint8Array([0xff, 0xd8, 0xff])], "tray.png", { type: "image/png" }));
    await user.click(screen.getByRole("button", { name: /Inspect 1 image/ }));
    expect(await screen.findByText("Objects found")).toBeInTheDocument();
    expect(screen.getByText("Objects found").nextSibling).toHaveTextContent("2");
    expect(screen.queryByText("Sound (normal)")).not.toBeInTheDocument();
  });
});

describe("helpers", () => {
  it("validates files on the client", () => {
    expect(screenFile(new File([], "e.png", { type: "image/png" }))).toMatch(/Empty/);
    expect(screenFile(new File(["x"], "a.png", { type: "image/png" }))).toBeNull();
    const big = new File(["x"], "b.jpg", { type: "image/jpeg" });
    Object.defineProperty(big, "size", { value: 26 * 1024 * 1024 });
    expect(screenFile(big)).toMatch(/Larger than/);
  });

  it("colours follow the class, not the rank", () => {
    const cls = ["healthy", "damaged", "healthy-70-60", "healthy-50-40"];
    expect(classColor("damaged", cls)).toBe("var(--series-2)");
    expect(classColor("damaged", cls)).toBe(classColor("damaged", [...cls]));
    expect(classColor("unknown", cls)).toBe("var(--series-other)");
  });

  it("converts local days to inclusive ISO boundaries", () => {
    const from = new Date(dayBoundary("2026-12-01")!);
    const to = new Date(dayBoundary("2026-12-01", true)!);
    expect(from.getHours()).toBe(0);
    expect(to.getHours()).toBe(23);
    expect(dayBoundary("")).toBeUndefined();
  });

  it("formats backend validation errors", () => {
    const e = Object.assign(new Error("422"), {
      isAxiosError: true,
      response: { status: 422, data: { detail: { message: "Invalid request.", errors: [{ loc: ["body", "password"], msg: "too short" }] } } },
    });
    expect(errorMessage(e)).toBe("password: too short");
    expect(errorMessage(Object.assign(new Error("x"), { isAxiosError: true }))).toBe("Cannot reach the server.");
  });
});
