"use client";

import { useState } from "react";
import {
  BarChart3,
  ChevronDown,
  CircleDollarSign,
  Gift,
  Hotel,
  MonitorPlay,
  ShieldCheck,
  Utensils,
  type LucideIcon,
} from "lucide-react";
import {
  benefits as demoBenefits,
  member as demoMember,
  productFit as demoProductFit,
  protections as demoProtections,
  PRODUCT_FIT_REASON,
  type Benefit,
} from "@/lib/demo-data";
import type { MemberViewResult } from "@/lib/api-client";
import {
  Card,
  Chip,
  Eyebrow,
  Money,
  QuietButton,
  RingMeter,
} from "@/components/ui";
import { SiteHeader } from "@/components/site-header";
import { ValueFitCard } from "@/components/value-fit-card";

type RedeemableBenefit = Pick<Benefit, "id" | "name" | "remaining">;

type ResolvedNudge = {
  title: string;
  message: string;
  incrementalValue: number;
} | null;

type ResolvedMemberData = {
  member: typeof demoMember;
  benefits: Benefit[];
  protections: typeof demoProtections;
  productFit: typeof demoProductFit;
  nudge: ResolvedNudge;
  dataNote: string | null;
};

function iconForBenefit(benefit: {
  benefit_type: string;
  benefit_name: string;
  benefit_id: string;
}): LucideIcon {
  const key =
    `${benefit.benefit_type} ${benefit.benefit_name} ${benefit.benefit_id}`.toLowerCase();
  if (key.includes("dining") || key.includes("restaurant")) return Utensils;
  if (key.includes("hotel") || key.includes("lounge") || key.includes("travel")) {
    return Hotel;
  }
  if (
    key.includes("digital") ||
    key.includes("entertainment") ||
    key.includes("streaming")
  ) {
    return MonitorPlay;
  }
  if (key.includes("protect")) return ShieldCheck;
  return Gift;
}

function formatShortDate(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

const DEMO_NUDGE: ResolvedNudge = {
  title: "A useful dining reminder, not another generic alert.",
  message:
    "The credit closes in 6 days. Estimated incremental redemption is +24%, while your notification load remains within the attention cap.",
  incrementalValue: 37.48,
};

function resolveMemberData(live: MemberViewResult): ResolvedMemberData {
  if (live.status !== "live") {
    return {
      member: demoMember,
      benefits: demoBenefits,
      protections: demoProtections,
      productFit: demoProductFit,
      nudge: DEMO_NUDGE,
      dataNote:
        live.status === "unreachable"
          ? "Live API unreachable — showing offline demo data."
          : null,
    };
  }

  const { summary, unclaimed, nudge } = live.data;
  return {
    member: {
      id: summary.member_id,
      name: summary.display_name,
      product: summary.product_name,
      fee: summary.annual_fee_usd,
      realized: summary.realized_value_usd,
      unrealized: summary.unrealized_value_usd,
      daysToAnniversary: summary.days_to_anniversary,
    },
    benefits: unclaimed.benefits.map((benefit) => ({
      id: benefit.benefit_id,
      name: benefit.benefit_name,
      remaining: benefit.remaining_value_usd,
      days: benefit.days_to_expiry,
      pRedeem: benefit.p_redeem,
      description: benefit.how_to_use,
      Icon: iconForBenefit(benefit),
    })),
    protections: summary.protections.map((protection) => ({
      name: protection.coverage_name,
      value: protection.expected_value_usd,
      coveredUntil: formatShortDate(protection.covered_until),
    })),
    productFit: {
      action: summary.next_best_action,
      reason: PRODUCT_FIT_REASON[summary.next_best_action],
      alternativeProduct: null,
      alternativeRvr: null,
    },
    nudge: nudge
      ? {
          title: nudge.title,
          message: nudge.message,
          incrementalValue: nudge.expected_incremental_value_usd,
        }
      : null,
    dataNote: null,
  };
}

export function MemberExperience({ live }: { live: MemberViewResult }) {
  const { member, benefits, protections, productFit, nudge, dataNote } =
    resolveMemberData(live);
  const protectionsTotal = protections.reduce(
    (sum, protection) => sum + protection.value,
    0,
  );
  const [protectionOpen, setProtectionOpen] = useState(false);
  const [realized, setRealized] = useState(member.realized);
  const [unrealizedValue, setUnrealizedValue] = useState(member.unrealized);
  const [simulated, setSimulated] = useState(false);
  const [redeemed, setRedeemed] = useState<Set<string>>(new Set());
  const [announcement, setAnnouncement] = useState("");
  const [justRedeemedId, setJustRedeemedId] = useState<string | null>(null);
  const [toastVisible, setToastVisible] = useState(false);
  const [heroFlash, setHeroFlash] = useState(false);
  const gap = Math.max(0, member.fee - realized);
  const rvr = realized / member.fee;
  const notYetRedeemed = benefits.filter((item) => !redeemed.has(item.id));

  function handleRedeem(benefit: RedeemableBenefit) {
    if (redeemed.has(benefit.id)) return;
    setRedeemed((prev) => new Set(prev).add(benefit.id));
    setRealized((current) => current + benefit.remaining);
    setUnrealizedValue((current) => Math.max(0, current - benefit.remaining));
    setAnnouncement(
      `${benefit.name} marked as used. ${benefit.remaining.toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
      })} added to realized value.`,
    );
    setJustRedeemedId(benefit.id);
    setToastVisible(true);
    setHeroFlash(true);
    setTimeout(() => setJustRedeemedId(null), 250);
    setTimeout(() => setHeroFlash(false), 250);
    setTimeout(() => setToastVisible(false), 3500);
  }

  function previewBenefits() {
    setRealized(
      (current) => current + notYetRedeemed.reduce((sum, item) => sum + item.remaining, 0),
    );
    setSimulated(true);
  }

  return (
    <div className="app-shell">
      <SiteHeader current="member" />

      <main className="page-container">
        <p aria-live="polite" className="sr-only" role="status">
          {announcement}
        </p>
        {toastVisible ? (
          <div className="redeem-toast" role="presentation">
            {announcement}
          </div>
        ) : null}

        <div className="page-intro">
          <div>
            <Eyebrow>Member value · as of June 30, 2026</Eyebrow>
            <h1>Good afternoon, {member.name}.</h1>
            {dataNote ? <p className="data-source-note">{dataNote}</p> : null}
          </div>
          <p>
            Every benefit is visible here. Models prioritize only when we
            interrupt you, never what you are allowed to see.
          </p>
        </div>

        <Card className="member-hero">
          <div className="hero-meter-panel">
            <RingMeter
              realized={realized}
              fee={member.fee}
              daysToAnniversary={member.daysToAnniversary}
            />
          </div>
          <div className="hero-story-panel">
            <Eyebrow>Value you&apos;ve gotten back</Eyebrow>
            <h2>
              {simulated ? "This is what using the available value could change." : "Your card has returned 61¢ for every fee dollar so far."}
            </h2>
            <p>
              {gap > 0 ? (
                <>
                  <Money value={gap} /> remains to recover your annual fee, with{" "}
                  {member.daysToAnniversary} days until renewal.
                </>
              ) : (
                <>Your realized value now exceeds the annual fee.</>
              )}
            </p>
            <div className="hero-stat-row" aria-label="Value summary">
              <div className={`hero-stat ${heroFlash ? "hero-stat-flash" : ""}`}>
                <strong>{Math.round(rvr * 100)}%</strong>
                <span>back on your fee</span>
              </div>
              <div className={`hero-stat ${heroFlash ? "hero-stat-flash" : ""}`}>
                <strong>
                  <Money value={unrealizedValue} />
                </strong>
                <span>still available to you</span>
              </div>
              <div className="hero-stat">
                <strong>{member.daysToAnniversary}d</strong>
                <span>until renewal</span>
              </div>
            </div>
          </div>
        </Card>

        <section aria-labelledby="unclaimed-heading">
          <div className="section-heading">
            <div>
              <Eyebrow>Already included with your card</Eyebrow>
              <h2 id="unclaimed-heading">Your top unclaimed benefits</h2>
            </div>
            <p>
              Ranked by what&apos;s about to expire. You can still see
              everything you&apos;re entitled to, no matter the order.
            </p>
          </div>
          {benefits.length === 0 ? (
            <p className="empty-state">
              Nothing expiring this week. Your card is working quietly in the
              background.
            </p>
          ) : (
            <div className="benefit-list">
              {benefits.map(({ Icon, ...benefit }) => {
                const isRedeemed = redeemed.has(benefit.id);
                const isFlashing = benefit.id === justRedeemedId;
                return (
                  <Card
                    className={`benefit-card ${isFlashing ? "benefit-card-flash" : ""}`}
                    key={benefit.id}
                  >
                    <span className="benefit-icon" aria-hidden="true">
                      <Icon size={20} strokeWidth={1.5} />
                    </span>
                    <div className="benefit-copy">
                      <h3>{benefit.name}</h3>
                      <p>
                        <Money value={benefit.remaining} /> remaining ·{" "}
                        {benefit.description}
                      </p>
                      <div className="benefit-meta">
                        <Chip atRisk={benefit.days <= 7}>
                          Resets in {benefit.days} days
                        </Chip>
                        <Chip>{Math.round(benefit.pRedeem * 100)}% chance you&apos;ll miss this</Chip>
                      </div>
                    </div>
                    {isRedeemed ? (
                      <Chip>Redeemed</Chip>
                    ) : (
                      <QuietButton
                        aria-label={`Use ${benefit.name}`}
                        onClick={() => handleRedeem(benefit)}
                      >
                        Use it
                      </QuietButton>
                    )}
                  </Card>
                );
              })}
            </div>
          )}
        </section>

        <div className="lower-grid">
          <Card className="protection-drawer">
            <button
              aria-controls="coverage-panel"
              aria-expanded={protectionOpen}
              className="drawer-button"
              onClick={() => setProtectionOpen((value) => !value)}
              type="button"
            >
              <span className="benefit-icon" aria-hidden="true">
                <ShieldCheck size={21} strokeWidth={1.5} />
              </span>
              <span>
                <Eyebrow>Protection value</Eyebrow>
                <span className="drawer-intro">
                  Your purchases carry about <Money value={protectionsTotal} />{" "}
                  of embedded protection right now.
                </span>
              </span>
              <ChevronDown
                aria-hidden="true"
                className={`drawer-chevron ${protectionOpen ? "open" : ""}`}
                size={20}
                strokeWidth={1.5}
              />
            </button>
            {protectionOpen ? (
              <div className="coverage-list" id="coverage-panel">
                {protections.map((protection) => (
                  <div className="coverage-row" key={protection.name}>
                    <div>
                      <strong>{protection.name}</strong>
                      <span> · covered until {protection.coveredUntil}</span>
                    </div>
                    <strong>
                      <Money value={protection.value} />
                    </strong>
                  </div>
                ))}
              </div>
            ) : null}
          </Card>

          <Card className="nudge-card">
            <Eyebrow>A tip made for you</Eyebrow>
            {nudge ? (
              <>
                <h3>{nudge.title}</h3>
                <p>{nudge.message}</p>
                <div className="incremental-line">
                  <CircleDollarSign
                    aria-hidden="true"
                    size={18}
                    strokeWidth={1.5}
                  />
                  <span>
                    <Money value={nudge.incrementalValue} maximumFractionDigits={2} />{" "}
                    extra value this could unlock
                  </span>
                </div>
              </>
            ) : (
              <p>No proactive nudge is queued for you right now.</p>
            )}
          </Card>
        </div>

        <ValueFitCard
          action={productFit.action}
          alternativeProduct={productFit.alternativeProduct}
          alternativeRvr={productFit.alternativeRvr}
          currentProduct={member.product}
          reason={productFit.reason}
        />

        <section className="simulator-strip" aria-labelledby="what-if-heading">
          <div>
            <h3 id="what-if-heading">
              <BarChart3
                aria-hidden="true"
                size={18}
                strokeWidth={1.5}
                style={{ display: "inline", marginRight: 8, verticalAlign: -3 }}
              />
              See what happens if you use everything available
            </h3>
            <p>
              A read-only preview moves the Value Meter without changing your
              benefit ledger.
            </p>
          </div>
          <button
            className="primary-button"
            disabled={simulated || notYetRedeemed.length === 0}
            onClick={previewBenefits}
            type="button"
          >
            {simulated
              ? "Preview applied"
              : notYetRedeemed.length === 0
                ? "All benefits already redeemed"
                : "Preview fee recovery"}
          </button>
        </section>
      </main>
    </div>
  );
}
