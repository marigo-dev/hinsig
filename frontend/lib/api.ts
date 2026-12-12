import { cookies } from "next/headers";

const API_BASE = process.env.INTERNAL_API_BASE_URL ?? "http://127.0.0.1:8001";

export async function apiGet<T>(path: string): Promise<T> {
  const token = cookies().get("hinsig_token")?.value;
  const headers: HeadersInit = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(`${API_BASE}${path}`, {
    cache: "no-store",
    headers,
  });

  if (!res.ok) {
    throw new Error(`API error ${res.status}`);
  }

  return res.json();
}

export type ScrapeJob = {
  id: string;
  status: "queued" | "running" | "success" | "error";
  message: string;
  completed: number;
  total: number;
  current_hotel?: string | null;
  elapsed_seconds: number;
  progress_pct: number;
  error?: string | null;
  result?: {
    session_id?: number;
    saved?: number;
    alert_count?: number;
    date_of_stay?: string;
  } | null;
};

export type Dashboard = {
  date: string;
  stats: {
    own_price?: number;
    market_avg?: number;
    market_min?: number;
    market_max?: number;
    quality_adjusted_avg?: number;
    quality_adjusted_benchmark?: number;
    own_quality_score?: number;
    comp_count?: number;
    sold_out_count?: number;
    position_pct?: number | null;
  };
  occupancy?: {
    check_date: string;
    otb?: number | null;
    total_rooms?: number | null;
    occupancy_pct?: number | null;
    adr?: number | null;
  };
  recommendation?: {
    recommended_price?: number;
    current_price?: number | null;
    market_avg?: number | null;
    market_min?: number | null;
    market_max?: number | null;
    position_pct?: number | null;
    confidence?: number;
    strategy_label?: string;
    factors?: Array<[string, number]>;
    warnings?: string[];
  } | null;
  ai_recommendation?: AiAdvice | null;
  ai_recommendation_status?: {
    ok?: boolean;
    source?: string;
    model?: string;
    error?: string;
  } | null;
  daily_action?: {
    title: string;
    tone: "up" | "down" | "warning" | "neutral";
    message: string;
  };
  compset: Array<{
    hotel_name: string;
    is_own: boolean;
    avg_price?: number | null;
    prices: Record<string, { price?: number | null; avail?: string }>;
  }>;
  alerts: Array<{
    id: number;
    message: string;
    severity: string;
    created_at: string;
    alert_type: string;
    hotel_name?: string | null;
    date_of_stay?: string | null;
    change_pct?: number | null;
  }>;
  unread_alert_count: number;
  settings?: {
    total_rooms?: number;
    base_price?: number;
    target_occupancy_pct?: number;
    default_scrape_days?: number;
    currency?: string;
    timezone?: string;
  };
};

export type AiAdvice = {
  recommended_price?: number | null;
  action: "increase" | "decrease" | "hold" | "wait_for_data";
  confidence: number;
  title: string;
  summary: string;
  reasons: string[];
  risks: string[];
  next_steps: string[];
};

export type AiPriceAdviceResponse = {
  ok: boolean;
  source: "ollama" | "fallback" | "tool_context";
  model?: string;
  error?: string;
  advice?: AiAdvice;
};

export type OccupancySummary = {
  tenant_id: number;
  date_from: string;
  date_to: string;
  avg_occupancy_pct?: number | null;
  avg_adr?: number | null;
  rows: Array<{
    check_date: string;
    otb: number;
    total_rooms: number;
    adr?: number | null;
    pickup_1d: number;
    pickup_7d: number;
    occupancy_pct: number;
  }>;
};

export type HotelCatalogItem = {
  id: number;
  name: string;
  city: string;
  country: string;
  star_rating?: number | null;
  quality_score?: number | null;
  trivago_id: string;
  trivago_slug: string;
  is_own_property: boolean;
  selected: boolean;
  active: boolean;
  trackable: boolean;
};

export type HotelCatalog = {
  ok: boolean;
  tenant_id: number;
  own_hotel_id?: number | null;
  selected_count: number;
  trackable_count: number;
  items: HotelCatalogItem[];
  error?: string;
};

export type AppSettings = {
  ok: boolean;
  tenant_id: number;
  tenant_name: string;
  tenant_slug: string;
  timezone: string;
  currency: string;
  total_rooms: number;
  base_price: number;
  target_occupancy_pct: number;
  default_scrape_days: number;
  own_hotel_id?: number | null;
  own_hotel_name?: string | null;
  hotel_options: Array<{
    id: number;
    name: string;
  }>;
  error?: string;
};

export type AnalysisSummary = {
  ok: boolean;
  tenant_id: number;
  days: number;
  generated_at: string;
  summary: {
    priced_days: number;
    own_priced_days: number;
    avg_gap_pct?: number | null;
    changed_hotels: number;
  };
  market_trend: Array<{
    date: string;
    own_price?: number | null;
    market_avg?: number | null;
    market_min?: number | null;
    market_max?: number | null;
  }>;
  weekday_analysis: Record<string, {
    own_avg?: number | null;
    market_avg?: number | null;
    days: number;
  }>;
  volatility: Array<{
    hotel_name: string;
    is_own: boolean;
    avg_price?: number | null;
    std_dev?: number | null;
    volatility_pct?: number | null;
    min_price?: number | null;
    max_price?: number | null;
  }>;
  recent_changes: Array<{
    hotel_name: string;
    is_own: boolean;
    date_of_stay: string;
    scraped_at?: string | null;
    price?: number | null;
    previous_price?: number | null;
    change_amount: number;
    change_pct?: number | null;
  }>;
  opportunities: Array<{
    date: string;
    type: "increase" | "risk";
    title: string;
    message: string;
    gap_pct: number;
  }>;
  error?: string;
};

export type PmsImportRow = {
  id: number;
  check_date: string;
  otb_rooms?: number | null;
  total_rooms?: number | null;
  occ_pct?: number | null;
  adr?: number | null;
  otb_revenue?: number | null;
  source: string;
  confidence?: number | null;
  status: string;
  error?: string | null;
};

export type PmsImport = {
  id: number;
  filename: string;
  parser: string;
  source_format: string;
  status: string;
  parsed_count: number;
  saved_count: number;
  error_count: number;
  warnings: string[];
  created_at?: string | null;
  confirmed_at?: string | null;
};

export type ImportListResponse = {
  ok: boolean;
  items: PmsImport[];
};

export type AdminHealth = {
  ok: boolean;
  counts: Record<string, number>;
  sources: Array<{
    source: string;
    enabled: boolean;
    status: string;
  }>;
};

export type AuditLogResponse = {
  ok: boolean;
  items: Array<{
    id: number;
    user_id?: number | null;
    action: string;
    entity_type?: string | null;
    entity_id?: string | null;
    metadata: Record<string, unknown>;
    created_at?: string | null;
  }>;
};

export type UsersResponse = {
  ok: boolean;
  items: Array<{
    id: number;
    email: string;
    full_name: string;
    role: string;
    active: boolean;
    created_at?: string | null;
  }>;
};
