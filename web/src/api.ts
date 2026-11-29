export type Point = { t: number; s: number; lo: number | null; hi: number | null };
export type Summary = {
  label: string; n: number; events: number; censored: number;
  median: number | null; median_lo: number | null; median_hi: number | null; median_reached: boolean;
  rmst: number | null; rmst_se: number | null; horizon: number;
  season_ending_pct: number | null; season_ending_n: number; open_now: number;
  still_out: Record<string, number>; max_days?: number | null;
};
export type Curve = { group: string; summary: Summary; points: Point[] };
export type Category = { group: string; dimension: "all" | "body" | "sev"; label: string; n: number };
export type Pair = {
  a: string; b: string; a_label: string; b_label: string; n_a: number; n_b: number; overlap: number;
  statistic: number | null; p: number | null; p_holm: number | null; p_bh: number | null;
  significant: boolean | null; sentence: string; note?: string | null;
};
export type Compare = {
  adjustment: string; alpha: number; pairs: Pair[];
  overall: { groups: string[]; statistic: number; df: number; p: number; sentence: string } | null;
};
export type SeasonMeta = { year: number; label: string; ongoing?: boolean; injury_stints?: number; coverage?: { first_report?: string; last_report?: string } };
export type Meta = {
  data_as_of: string; generated_at: string; seasons: SeasonMeta[];
  counts: Record<string, number>; sources: { name: string; publisher?: string; url?: string; use?: string }[];
  credit: { text: string; url: string }; method: Record<string, unknown>; home_url: string;
  refresh: { last_success: string | null; last_attempt: string | null; last_attempt_ok: boolean };
};
export type CoxTerm = { term: string; dimension: string; level: string; hazard_ratio: number; hr_lo: number; hr_hi: number; p: number; ph_p: number | null };
export type Results = {
  data_as_of: string;
  cox?: { n?: number; events?: number; concordance?: number; reference?: Record<string, string>; terms?: CoxTerm[];
          ph_violations?: string[]; ph_holds?: boolean; error?: string };
};

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function get<T>(path: string, params: [string, string][] = []): Promise<T> {
  const qs = new URLSearchParams(params).toString();
  const resp = await fetch(qs ? `${path}?${qs}` : path, { headers: { Accept: "application/json" } });
  if (!resp.ok) {
    let detail = resp.statusText;
    try { detail = (await resp.json()).detail ?? detail; } catch { /* not json */ }
    throw new ApiError(resp.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return resp.json() as Promise<T>;
}

const q = (groups: string[], seasons: string[]): [string, string][] =>
  [...groups.map((g): [string, string] => ["group", g]), ...seasons.map((s): [string, string] => ["season", s])];

export const api = {
  meta: () => get<Meta>("/api/meta"),
  categories: () => get<Category[]>("/api/categories"),
  results: () => get<Results>("/api/results"),
  curves: (groups: string[], seasons: string[]) => get<{ curves: Curve[]; data_as_of: string }>("/api/curves", q(groups, seasons)),
  compare: (groups: string[], seasons: string[]) => get<Compare>("/api/compare", q(groups, seasons)),
  summary: (dimension: "body" | "sev", seasons: string[]) =>
    get<{ rows: Summary[]; groups: string[] }>("/api/summary", [["dimension", dimension], ...seasons.map((s): [string, string] => ["season", s])]),
};
