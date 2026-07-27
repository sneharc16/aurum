"use client";

import { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  BadgeDollarSign,
  BrainCircuit,
  ChartNoAxesCombined,
  CircleDollarSign,
  FlaskConical,
  ShieldCheck,
  TrendingUp,
  Users,
} from "lucide-react";
import {
  benefits as demoBenefits,
  qini as demoQini,
  rvrDistribution as demoRvrDistribution,
  valueFitQueue,
  waterfall as demoWaterfall,
} from "@/lib/console-data";
import type { ConsoleViewResult } from "@/lib/api-client";
import { Card, Chip, Eyebrow, Money } from "@/components/ui";
import { SiteHeader } from "@/components/site-header";

const WATERFALL_FILL: Record<string, string> = {
  Entitled: "#00175A",
  Redeemed: "#007D6E",
  Structural: "#B00020",
  Behavioral: "#C9A227",
  "At risk": "#C9A227",
};

const FEATURE_DISPLAY_NAME: Record<string, string> = {
  rvr_12m: "RVR",
};

function humanizeFeatureName(rawName: string): string {
  const known = FEATURE_DISPLAY_NAME[rawName];
  if (known) return known;
  // Fallback for any SHAP column name the model returns that isn't in the
  // lookup above: "tenure_months" -> "Tenure months" rather than showing
  // a raw snake_case identifier in the console's prose.
  return rawName
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

function formatUsd(value: number): string {
  return value.toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  });
}

function resolveConsoleData(live: ConsoleViewResult) {
  if (live.status !== "live") {
    return {
      waterfall: demoWaterfall,
      benefits: demoBenefits,
      rvrDistribution: demoRvrDistribution,
      qini: demoQini,
      moneyBurningThisWeek: 486220,
      portfolioRvr: "0.93×",
      atRiskRenewals: "2,184",
      measuredCampaignRoi: "39.1×",
      cIndex: "0.772",
      topDriver: "RVR",
      qiniCoefficient: "0.062",
      upliftAt10: "+23.4%",
      upliftAt20: "+20.1%",
      trueEffectCorrelation: "0.407",
      redemptionValue: 18420,
      redemptionCi: "$13,870–$22,970",
      categorySpend: 96800,
      categorySpendCi: "$61,200–$132,400",
      discountRevenue: 2226.4,
      pValueLabel: "Redemption z-test · p = 0.004",
      dataNote:
        live.status === "unreachable"
          ? "Live API unreachable — showing offline demo data."
          : null,
    };
  }

  const { breakage, churn, campaign } = live.data;
  const toMillions = (usd: number) => usd / 1_000_000;

  const waterfall = [
    { name: "Entitled", amount: toMillions(breakage.waterfall.entitled_usd) },
    { name: "Redeemed", amount: toMillions(breakage.waterfall.redeemed_usd) },
    {
      name: "Structural",
      amount: toMillions(breakage.waterfall.forfeited_structural_usd),
    },
    {
      name: "Behavioral",
      amount: toMillions(breakage.waterfall.forfeited_behavioral_usd),
    },
    { name: "At risk", amount: toMillions(breakage.waterfall.at_risk_usd) },
  ].map((row) => ({ ...row, fill: WATERFALL_FILL[row.name] }));

  const benefits = breakage.benefits.map((row) => ({
    id: row.benefit_id,
    name: row.benefit_name,
    entitled: toMillions(row.entitled_usd),
    redeemed: toMillions(row.redeemed_usd),
    breakage: row.breakage_rate,
    structural: toMillions(row.forfeited_structural_usd),
    roi: row.benefit_roi,
    verdict: row.portfolio_verdict,
  }));

  const bandTotals = new Map<string, { members: number; churnSum: number }>();
  for (const cell of churn.cells) {
    const existing = bandTotals.get(cell.rvr_band) ?? { members: 0, churnSum: 0 };
    existing.members += cell.members;
    existing.churnSum += cell.mean_churn_probability * cell.members;
    bandTotals.set(cell.rvr_band, existing);
  }
  const rvrDistribution = Array.from(bandTotals.entries()).map(
    ([band, totals]) => ({
      band,
      members: totals.members,
      churn: totals.members > 0 ? totals.churnSum / totals.members : 0,
    }),
  );

  const qini = campaign.qini_points.map((point) => ({
    target: Math.round(point.population_fraction * 100),
    model: point.model_incremental_responders,
    random: point.random_incremental_responders,
  }));

  return {
    waterfall,
    benefits,
    rvrDistribution,
    qini,
    moneyBurningThisWeek: breakage.money_burning_this_week_usd,
    portfolioRvr: "0.93×",
    atRiskRenewals: "2,184",
    measuredCampaignRoi: `${campaign.measured_value_roi.toFixed(1)}×`,
    cIndex: "0.772",
    topDriver: humanizeFeatureName(churn.top_driver),
    qiniCoefficient: campaign.qini_coefficient.toFixed(3),
    upliftAt10: `+${(campaign.uplift_at_10pct * 100).toFixed(1)}%`,
    upliftAt20: `+${(campaign.uplift_at_20pct * 100).toFixed(1)}%`,
    trueEffectCorrelation: "0.407",
    redemptionValue: campaign.incremental_redemption_value_usd,
    redemptionCi: `${formatUsd(campaign.incremental_redemption_ci_low_usd)}–${formatUsd(campaign.incremental_redemption_ci_high_usd)}`,
    categorySpend: campaign.incremental_category_spend_usd,
    categorySpendCi: `${formatUsd(campaign.incremental_spend_ci_low_usd)}–${formatUsd(campaign.incremental_spend_ci_high_usd)}`,
    discountRevenue: campaign.incremental_discount_revenue_usd,
    pValueLabel: `Redemption z-test · p = ${campaign.redemption_p_value.toFixed(3)}`,
    dataNote: null as string | null,
  };
}

function ChartTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{ name: string; value: number; color?: string }>;
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tooltip">
      <strong>{label}</strong>
      {payload.map((item) => (
        <span key={item.name}>
          {item.name}: {Number(item.value).toLocaleString()}
        </span>
      ))}
    </div>
  );
}

function MetricCard({
  eyebrow,
  value,
  detail,
  icon: Icon,
  tone = "blue",
}: {
  eyebrow: string;
  value: React.ReactNode;
  detail: string;
  icon: typeof Activity;
  tone?: "blue" | "green" | "gold";
}) {
  return (
    <Card className="metric-card">
      <span className={`metric-icon ${tone}`} aria-hidden="true">
        <Icon size={20} strokeWidth={1.5} />
      </span>
      <div>
        <Eyebrow>{eyebrow}</Eyebrow>
        <strong className="metric-value">{value}</strong>
        <p>{detail}</p>
      </div>
    </Card>
  );
}

export function IssuerConsole({ live }: { live: ConsoleViewResult }) {
  const [cadence, setCadence] = useState<"monthly" | "quarterly">("monthly");
  const quarterly = cadence === "quarterly";
  const {
    waterfall,
    benefits,
    rvrDistribution,
    qini,
    moneyBurningThisWeek,
    portfolioRvr,
    atRiskRenewals,
    measuredCampaignRoi,
    cIndex,
    topDriver,
    qiniCoefficient,
    upliftAt10,
    upliftAt20,
    trueEffectCorrelation,
    redemptionValue,
    redemptionCi,
    categorySpend,
    categorySpendCi,
    discountRevenue,
    pValueLabel,
    dataNote,
  } = resolveConsoleData(live);

  return (
    <div className="app-shell console-shell">
      <SiteHeader current="console" />
      <main className="page-container console-container">
        <div className="console-title-row">
          <div>
            <Eyebrow>Portfolio command center · June 30, 2026</Eyebrow>
            <h1>Benefit value, retention, and incremental ROI.</h1>
            <p>
              One reconciled view of breakage, RVR, persuadable members, and
              campaign outcomes. All records shown are synthetic.
            </p>
            {dataNote ? <p className="data-source-note">{dataNote}</p> : null}
          </div>
          <div className="console-filters">
            <label>
              <span>Product</span>
              <select defaultValue="all" aria-label="Filter by card product">
                <option value="all">All products</option>
                <option value="plat">Platinum-tier</option>
                <option value="gold">Gold-tier</option>
                <option value="green">Green-tier</option>
              </select>
            </label>
            <label>
              <span>Window</span>
              <select defaultValue="12m" aria-label="Filter reporting window">
                <option value="12m">Trailing 12 months</option>
                <option value="6m">Trailing 6 months</option>
                <option value="3m">Trailing 3 months</option>
              </select>
            </label>
          </div>
        </div>

        <section className="metric-grid" aria-label="Portfolio headline metrics">
          <MetricCard
            eyebrow="Projected breakage this week"
            value={<Money value={moneyBurningThisWeek} />}
            detail="Calibrated expected forfeiture across open periods"
            icon={CircleDollarSign}
            tone="gold"
          />
          <MetricCard
            eyebrow="Portfolio RVR"
            value={portfolioRvr}
            detail="Up 0.04 versus the prior renewal cohort"
            icon={TrendingUp}
            tone="green"
          />
          <MetricCard
            eyebrow="At-risk renewals"
            value={atRiskRenewals}
            detail="RVR below 1.0 and within 90 days of anniversary"
            icon={Users}
          />
          <MetricCard
            eyebrow="Measured campaign ROI"
            value={measuredCampaignRoi}
            detail="Member value plus discount revenue versus outreach cost"
            icon={BadgeDollarSign}
            tone="green"
          />
        </section>

        <section className="console-grid">
          <Card className="console-card span-7">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Breakage economics</Eyebrow>
                <h2>Benefit value waterfall</h2>
              </div>
              <Chip>USD millions</Chip>
            </div>
            <div className="chart-frame" role="img" aria-label="Portfolio benefit value waterfall">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={waterfall} margin={{ top: 12, right: 4, left: -16, bottom: 4 }}>
                  <CartesianGrid stroke="#ECEDEF" vertical={false} />
                  <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <YAxis axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <Tooltip content={<ChartTooltip />} />
                  <Bar dataKey="amount" name="Value" radius={[5, 5, 0, 0]}>
                    {waterfall.map((entry) => (
                      <Cell fill={entry.fill} key={entry.name} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="chart-note">
              Structural breakage is isolated from behavioral forfeiture so
              enrollment friction is never mistaken for member disinterest.
            </p>
          </Card>

          <Card className="console-card span-5">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Retention signal</Eyebrow>
                <h2>RVR distribution vs churn</h2>
              </div>
              <span className="metric-icon blue" aria-hidden="true">
                <BrainCircuit size={19} strokeWidth={1.5} />
              </span>
            </div>
            <div className="chart-frame" role="img" aria-label="RVR distribution with churn probability">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={rvrDistribution} margin={{ top: 12, right: -8, left: -20, bottom: 4 }}>
                  <CartesianGrid stroke="#ECEDEF" vertical={false} />
                  <XAxis dataKey="band" axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <YAxis yAxisId="members" axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <YAxis yAxisId="churn" orientation="right" domain={[0, 0.35]} tickFormatter={(value) => `${Math.round(value * 100)}%`} axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <Tooltip content={<ChartTooltip />} />
                  <Bar yAxisId="members" dataKey="members" name="Members" fill="#E6F1FB" radius={[5, 5, 0, 0]} />
                  <Line yAxisId="churn" type="monotone" dataKey="churn" name="Churn probability" stroke="#B00020" strokeWidth={2.2} dot={{ r: 3, fill: "#B00020" }} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <div className="model-proof">
              <ShieldCheck aria-hidden="true" size={18} strokeWidth={1.5} />
              <span>
                Held-out C-index <strong>{cIndex}</strong> · top explanatory feature{" "}
                <strong>{topDriver}</strong>
              </span>
            </div>
          </Card>

          <Card className="console-card span-7">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Causal targeting · randomized holdout</Eyebrow>
                <h2>Qini gain for June dining campaign</h2>
              </div>
              <Chip>Qini {qiniCoefficient}</Chip>
            </div>
            <div className="chart-frame" role="img" aria-label="Qini curve versus random targeting">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={qini} margin={{ top: 12, right: 8, left: -18, bottom: 4 }}>
                  <defs>
                    <linearGradient id="qiniArea" x1="0" x2="0" y1="0" y2="1">
                      <stop offset="0%" stopColor="#006FCF" stopOpacity={0.18} />
                      <stop offset="100%" stopColor="#006FCF" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#ECEDEF" vertical={false} />
                  <XAxis dataKey="target" unit="%" axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <YAxis axisLine={false} tickLine={false} tick={{ fill: "#53565A", fontSize: 11 }} />
                  <Tooltip content={<ChartTooltip />} />
                  <Legend iconType="line" wrapperStyle={{ fontSize: 11, color: "#53565A" }} />
                  <Area type="monotone" dataKey="model" name="X-learner" stroke="#006FCF" strokeWidth={2.2} fill="url(#qiniArea)" />
                  <Line type="linear" dataKey="random" name="Random targeting" stroke="#8E9499" strokeWidth={1.5} strokeDasharray="5 5" dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <div className="lift-strip">
              <span><strong>{upliftAt10}</strong> uplift@10%</span>
              <span><strong>{upliftAt20}</strong> uplift@20%</span>
              <span><strong>{trueEffectCorrelation}</strong> true-effect correlation</span>
            </div>
          </Card>

          <Card className="console-card span-5 roi-proof-card">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Incremental ROI proof</Eyebrow>
                <h2>What the holdout proved</h2>
              </div>
              <span className="metric-icon green" aria-hidden="true">
                <ChartNoAxesCombined size={19} strokeWidth={1.5} />
              </span>
            </div>
            <div className="roi-line">
              <span>Redemption value</span>
              <strong><Money value={redemptionValue} /></strong>
              <small>95% CI · {redemptionCi}</small>
            </div>
            <div className="roi-line">
              <span>60-day on-card spend</span>
              <strong><Money value={categorySpend} /></strong>
              <small>95% CI · {categorySpendCi}</small>
            </div>
            <div className="roi-line">
              <span>Discount revenue at 2.3%</span>
              <strong><Money value={discountRevenue} maximumFractionDigits={2} /></strong>
              <small>{pValueLabel}</small>
            </div>
            <div className="roi-total">
              <span>Measured value ROI</span>
              <strong>{measuredCampaignRoi}</strong>
            </div>
          </Card>

          <Card className="console-card span-12 table-card">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Benefit portfolio P&amp;L</Eyebrow>
                <h2>Which benefits are earning their place</h2>
              </div>
              <Chip>Trailing 12 months</Chip>
            </div>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Benefit</th>
                    <th>Entitled</th>
                    <th>Redeemed</th>
                    <th>Breakage</th>
                    <th>Structural</th>
                    <th>Benefit ROI</th>
                    <th>Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {benefits.map((benefit) => (
                    <tr key={benefit.id}>
                      <td><strong>{benefit.name}</strong><small>{benefit.id}</small></td>
                      <td>${benefit.entitled.toFixed(2)}M</td>
                      <td>${benefit.redeemed.toFixed(2)}M</td>
                      <td>{Math.round(benefit.breakage * 100)}%</td>
                      <td>${benefit.structural.toFixed(2)}M</td>
                      <td>{benefit.roi.toFixed(2)}×</td>
                      <td><span className={`verdict ${benefit.verdict.toLowerCase().replaceAll(" ", "-")}`}>{benefit.verdict}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card className="console-card span-5 cadence-card">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Benefit design instrument</Eyebrow>
                <h2>Cadence what-if</h2>
              </div>
              <span className="metric-icon blue" aria-hidden="true">
                <FlaskConical size={19} strokeWidth={1.5} />
              </span>
            </div>
            <p>
              Replay the digital-entertainment credit with the same annual
              value and a less fragmented cadence.
            </p>
            <div className="segmented-control" aria-label="Select benefit cadence">
              <button aria-pressed={!quarterly} onClick={() => setCadence("monthly")} type="button">Monthly · $25</button>
              <button aria-pressed={quarterly} onClick={() => setCadence("quarterly")} type="button">Quarterly · $75</button>
            </div>
            <div className="what-if-result">
              <div>
                <span>Projected breakage</span>
                <strong>{quarterly ? "21.8%" : "39.4%"}</strong>
              </div>
              <div>
                <span>Engagement shift</span>
                <strong className={quarterly ? "positive" : ""}>{quarterly ? "+17.6%" : "Baseline"}</strong>
              </div>
            </div>
            <small className="method-note">
              Synthetic scenario using the calibrated redemption hazard; not a
              production forecast.
            </small>
          </Card>

          <Card className="console-card span-7 table-card">
            <div className="console-card-heading">
              <div>
                <Eyebrow>Retention desk · Value Fit Advisor</Eyebrow>
                <h2>Actionable member work queue</h2>
              </div>
              <span className="metric-icon gold" aria-hidden="true">
                <Activity size={19} strokeWidth={1.5} />
              </span>
            </div>
            <div className="table-scroll compact-table">
              <table>
                <thead>
                  <tr>
                    <th>Member</th>
                    <th>Card</th>
                    <th>RVR</th>
                    <th>Churn</th>
                    <th>Next best action</th>
                    <th>Best fit</th>
                  </tr>
                </thead>
                <tbody>
                  {valueFitQueue.map((row) => (
                    <tr key={row.member}>
                      <td><strong>{row.member}</strong></td>
                      <td>{row.product}</td>
                      <td>{row.rvr.toFixed(2)}×</td>
                      <td>{Math.round(row.churn * 100)}%</td>
                      <td><span className="action-chip">{row.action}</span></td>
                      <td>{row.fit}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </section>

        <footer className="console-footer">
          <span>AURUM · Attributed Unrealized-value &amp; Retention Uplift Model</span>
          <span>All members, dollars, and outcomes are synthetic.</span>
        </footer>
      </main>
    </div>
  );
}
