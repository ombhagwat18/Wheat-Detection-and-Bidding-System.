// Mirrors backend/app/schemas. Classification and detection results are separate types on purpose.
export type Role = "admin" | "inspector" | "viewer";
export type Mode = "classification" | "detection" | "grain";

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface Token {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface ModelRef {
  id: number;
  name: string;
  task: string;
  architecture: string;
  version: string;
}

export interface ClassificationResult {
  kind: "classification";
  model: ModelRef;
  label: string;
  confidence: number;
  probabilities: Record<string, number>;
  uncertain: boolean;
  inference_ms: number;
  note: string;
}

export interface DetectionBox {
  class_id: number;
  class_name: string;
  confidence: number;
  box: number[];
  polygon: number[][] | null;
}

export interface DetectionResult {
  kind: "detection";
  model: ModelRef;
  objects: DetectionBox[];
  counts: Record<string, number>;
  total_objects: number;
  inference_ms: number;
  annotated_image_url: string | null;
  note: string;
}

export interface ImageQuality {
  brightness: number;
  contrast: number;
  sharpness: number;
  n_objects: number;
  foreground: number;
  border_spread: number;
  scene_ok: boolean;
  warnings: string[];
}

export interface InspectionImage {
  id: number;
  original_filename: string;
  status: "ok" | "rejected" | "error";
  error_message: string | null;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
  original_image_url: string | null;
  heatmap_image_url: string | null;
  quality: ImageQuality | null;
  classification: ClassificationResult | null;
  detection: DetectionResult | null;
}

export interface Inspection {
  id: number;
  mode: Mode;
  status: "completed" | "partial" | "failed";
  source: string;
  sample_label: string | null;
  notes: string | null;
  n_images: number;
  created_at: string;
  completed_at: string | null;
  user: User | null;
  images: InspectionImage[];
}

export interface InspectionSummary {
  id: number;
  mode: Mode;
  status: string;
  sample_label: string | null;
  n_images: number;
  n_failed: number;
  created_at: string;
  user_email: string | null;
  labels: Record<string, number>;
  n_uncertain: number;
  n_objects: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Summary {
  total_inspections: number;
  total_images: number;
  images_by_status: Record<string, number>;
  images_classified: number;
  images_failed: number;
  uncertain: number;
  label_counts: Record<string, number>;
  label_counts_all: Record<string, number>;
  mean_confidence: number | null;
  images_with_quality_warnings: number;
  detection_inspections: number;
  detection_objects: number;
  detection_counts: Record<string, number>;
  models_used: { name: string; version: string; task: string; predictions: number }[];
  note: string;
}

export interface Dashboard extends Summary {
  recent: InspectionSummary[];
  daily: ({ date: string } & Record<string, number | string>)[];
  scope: "all" | "own";
}

export interface Report {
  id: number;
  title: string;
  period_start: string | null;
  period_end: string | null;
  filters: Record<string, unknown> | null;
  summary: Summary;
  created_at: string;
  created_by: number | null;
}

export interface ModelVersion {
  id: number;
  name: string;
  task: string;
  architecture: string;
  version: string;
  checkpoint_md5: string;
  classes: string[];
  input_size: number | null;
  metrics: Record<string, Record<string, unknown>> | null;
  notes: string | null;
  is_active: boolean;
  created_at: string;
}

export interface ModelStatus {
  classification: {
    available: boolean;
    error: string | null;
    name?: string;
    version?: string;
    architecture?: string;
    classes?: string[];
    input_size?: number;
    device?: string;
    min_confidence?: number;
  };
  detection: DetectorStatus;
  grain?: DetectorStatus;
}

export interface DetectorStatus {
  available: boolean;
  reason: string;
  name?: string;
  version?: string;
  classes?: string[];
}

export interface AuditLog {
  id: number;
  user_id: number | null;
  action: string;
  entity_type: string | null;
  entity_id: number | null;
  details: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

// ---------- market (data.gov.in mandi prices, Rs per quintal) ----------
export interface CommoditySummary {
  commodity: string;
  date: string | null;
  markets: number;
  min_modal?: number | null;
  max_modal?: number | null;
  median_modal?: number | null;
  previous_date?: string | null;
  previous_median_modal?: number | null;
}

export interface OfficialLink {
  name: string;
  url: string;
  what: string;
}

export interface MarketOverview {
  configured: boolean;
  refreshing: boolean;
  source: string;
  unit: string;
  last_fetched: string | null;
  commodities: CommoditySummary[];
  official_links: OfficialLink[];
  note: string;
}

export interface MarketRow {
  arrival_date: string;
  state: string;
  district: string;
  market: string;
  variety: string;
  grade: string;
  min_price: number | null;
  max_price: number | null;
  modal_price: number;
}

export interface StateRow {
  state: string;
  markets: number;
  median_modal: number;
}

export interface TrendPoint {
  date: string;
  markets: number;
  min_modal: number;
  max_modal: number;
  median_modal: number;
}
