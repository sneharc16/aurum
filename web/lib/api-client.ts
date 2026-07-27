/**
 * Server-only fetch layer for the AURUM FastAPI backend (see docs/api.md).
 * Runs inside React Server Components (web/app/*\/page.tsx), never in the
 * browser, so this never needs CORS and never inlines a client-bundle env
 * var -- AURUM_API_BASE_URL is read from process.env at request time.
 */

export const DEMO_MEMBER_ID = "M00000427";
export const DEMO_CAMPAIGN_ID = "CMP-202606-DINING";

export type NextBestActionAPI =
  | "DOWNGRADE_SAVE"
  | "UPGRADE_OFFER"
  | "ENROLL_NOW"
  | "NUDGE";

export type ProtectionCoverageDTO = {
  benefit_id: string;
  coverage_name: string;
  expected_value_usd: number;
  covered_until: string;
  description: string;
};

export type ValueSummaryDTO = {
  member_id: string;
  display_name: string;
  product_id: string;
  product_name: string;
  annual_fee_usd: number;
  realized_value_usd: number;
  unrealized_value_usd: number;
  days_to_anniversary: number;
  protections: ProtectionCoverageDTO[];
  next_best_action: NextBestActionAPI;
};

export type UnclaimedBenefitDTO = {
  benefit_id: string;
  benefit_name: string;
  benefit_type: string;
  remaining_value_usd: number;
  days_to_expiry: number;
  p_redeem: number;
  how_to_use: string;
};

export type UnclaimedResponseDTO = {
  member_id: string;
  total_unclaimed_usd: number;
  benefits: UnclaimedBenefitDTO[];
};

export type NudgeRecommendationDTO = {
  queue_id: string;
  title: string;
  message: string;
  expected_incremental_value_usd: number;
};

export type MemberView = {
  summary: ValueSummaryDTO;
  unclaimed: UnclaimedResponseDTO;
  nudge: NudgeRecommendationDTO | null;
};

export type MemberViewResult =
  | { status: "not-configured" }
  | { status: "unreachable" }
  | { status: "live"; data: MemberView };

export type BreakageWaterfallDTO = {
  entitled_usd: number;
  redeemed_usd: number;
  forfeited_structural_usd: number;
  forfeited_behavioral_usd: number;
  at_risk_usd: number;
};

export type BreakageBenefitRowDTO = {
  benefit_id: string;
  benefit_name: string;
  entitled_usd: number;
  redeemed_usd: number;
  forfeited_structural_usd: number;
  forfeited_behavioral_usd: number;
  breakage_rate: number;
  portfolio_verdict: "EARNING ITS PLACE" | "REDESIGN" | "REVIEW";
  benefit_roi: number;
};

export type PortfolioBreakageResponseDTO = {
  waterfall: BreakageWaterfallDTO;
  benefits: BreakageBenefitRowDTO[];
  money_burning_this_week_usd: number;
};

export type ChurnRiskCellDTO = {
  rvr_band: string;
  members: number;
  mean_churn_probability: number;
};

export type ChurnRiskResponseDTO = {
  cells: ChurnRiskCellDTO[];
  top_driver: string;
};

export type QiniPointDTO = {
  population_fraction: number;
  model_incremental_responders: number;
  random_incremental_responders: number;
};

export type CampaignUpliftReportDTO = {
  qini_coefficient: number;
  uplift_at_10pct: number;
  uplift_at_20pct: number;
  qini_points: QiniPointDTO[];
  incremental_redemption_value_usd: number;
  incremental_redemption_ci_low_usd: number;
  incremental_redemption_ci_high_usd: number;
  incremental_category_spend_usd: number;
  incremental_spend_ci_low_usd: number;
  incremental_spend_ci_high_usd: number;
  incremental_discount_revenue_usd: number;
  redemption_p_value: number;
  measured_value_roi: number;
};

export type ConsoleView = {
  breakage: PortfolioBreakageResponseDTO;
  churn: ChurnRiskResponseDTO;
  campaign: CampaignUpliftReportDTO;
};

export type ConsoleViewResult =
  | { status: "not-configured" }
  | { status: "unreachable" }
  | { status: "live"; data: ConsoleView };

type FetchResult<T> = { ok: true; data: T } | { ok: false };

async function getJson<T>(path: string): Promise<FetchResult<T>> {
  const baseUrl = process.env.AURUM_API_BASE_URL;
  if (!baseUrl) return { ok: false };
  try {
    const response = await fetch(`${baseUrl}${path}`, { cache: "no-store" });
    if (!response.ok) return { ok: false };
    return { ok: true, data: (await response.json()) as T };
  } catch {
    return { ok: false };
  }
}

export async function fetchMemberView(
  memberId: string,
): Promise<MemberViewResult> {
  if (!process.env.AURUM_API_BASE_URL) return { status: "not-configured" };

  const [summaryResult, unclaimedResult] = await Promise.all([
    getJson<ValueSummaryDTO>(`/v1/members/${memberId}/value-summary`),
    getJson<UnclaimedResponseDTO>(`/v1/members/${memberId}/unclaimed`),
  ]);
  if (!summaryResult.ok || !unclaimedResult.ok) {
    return { status: "unreachable" };
  }

  // A missing nudge is a real, documented state (no positive-incremental
  // nudge queued right now) -- not a reason to fall back to demo data.
  const nudgeResult = await getJson<NudgeRecommendationDTO>(
    `/v1/members/${memberId}/nudges/next-best`,
  );

  return {
    status: "live",
    data: {
      summary: summaryResult.data,
      unclaimed: unclaimedResult.data,
      nudge: nudgeResult.ok ? nudgeResult.data : null,
    },
  };
}

export async function fetchConsoleView(): Promise<ConsoleViewResult> {
  if (!process.env.AURUM_API_BASE_URL) return { status: "not-configured" };

  const [breakageResult, churnResult, campaignResult] = await Promise.all([
    getJson<PortfolioBreakageResponseDTO>("/v1/portfolio/breakage"),
    getJson<ChurnRiskResponseDTO>("/v1/portfolio/churn-risk"),
    getJson<CampaignUpliftReportDTO>(
      `/v1/campaigns/${DEMO_CAMPAIGN_ID}/uplift-report`,
    ),
  ]);
  if (!breakageResult.ok || !churnResult.ok || !campaignResult.ok) {
    return { status: "unreachable" };
  }

  return {
    status: "live",
    data: {
      breakage: breakageResult.data,
      churn: churnResult.data,
      campaign: campaignResult.data,
    },
  };
}
