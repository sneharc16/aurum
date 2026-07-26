"use client";

import { useState } from "react";
import {
  BarChart3,
  ChevronDown,
  CircleDollarSign,
  ShieldCheck,
} from "lucide-react";
import { benefits, member, protections } from "@/lib/demo-data";
import {
  Card,
  Chip,
  Eyebrow,
  Money,
  QuietButton,
  RingMeter,
} from "@/components/ui";
import { SiteHeader } from "@/components/site-header";

export function MemberExperience() {
  const [protectionOpen, setProtectionOpen] = useState(false);
  const [realized, setRealized] = useState(member.realized);
  const [simulated, setSimulated] = useState(false);
  const gap = Math.max(0, member.fee - realized);
  const rvr = realized / member.fee;

  function previewBenefits() {
    setRealized(member.realized + benefits.reduce((sum, item) => sum + item.remaining, 0));
    setSimulated(true);
  }

  return (
    <div className="app-shell">
      <SiteHeader current="member" />

      <main className="page-container">
        <div className="page-intro">
          <div>
            <Eyebrow>Member value · as of June 30, 2026</Eyebrow>
            <h1>Good afternoon, {member.name}.</h1>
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
            <Eyebrow>Realized Value Ratio · RVR</Eyebrow>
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
              <div className="hero-stat">
                <strong>{Math.round(rvr * 100)}%</strong>
                <span>fee recovery</span>
              </div>
              <div className="hero-stat">
                <strong>
                  <Money value={member.unrealized} />
                </strong>
                <span>visible unrealized value</span>
              </div>
              <div className="hero-stat">
                <strong>{member.daysToAnniversary}d</strong>
                <span>until anniversary</span>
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
              Ranked by value at risk and time to reset. You can still see the
              complete ledger regardless of this order.
            </p>
          </div>
          <div className="benefit-list">
            {benefits.map(({ Icon, ...benefit }) => (
              <Card className="benefit-card" key={benefit.id}>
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
                    <Chip>{Math.round(benefit.pRedeem * 100)}% likely without a reminder</Chip>
                  </div>
                </div>
                <QuietButton aria-label={`Use ${benefit.name}`}>
                  Use it
                </QuietButton>
              </Card>
            ))}
          </div>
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
                  Your purchases carry about <Money value={204} /> of embedded
                  protection right now.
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
            <Eyebrow>Next best action · Persuadable</Eyebrow>
            <h3>A useful dining reminder, not another generic alert.</h3>
            <p>
              The credit closes in 6 days. Estimated incremental redemption is
              +24%, while your notification load remains within the attention
              cap.
            </p>
            <div className="incremental-line">
              <CircleDollarSign aria-hidden="true" size={18} strokeWidth={1.5} />
              <span>
                <Money value={37.48} maximumFractionDigits={2} /> expected
                incremental value
              </span>
            </div>
          </Card>
        </div>

        <section className="simulator-strip" aria-labelledby="what-if-heading">
          <div>
            <h3 id="what-if-heading">
              <BarChart3
                aria-hidden="true"
                size={18}
                strokeWidth={1.5}
                style={{ display: "inline", marginRight: 8, verticalAlign: -3 }}
              />
              See what using these three benefits would change
            </h3>
            <p>
              A read-only preview moves the Value Meter without changing your
              benefit ledger.
            </p>
          </div>
          <button
            className="primary-button"
            disabled={simulated}
            onClick={previewBenefits}
            type="button"
          >
            {simulated ? "Preview applied" : "Preview fee recovery"}
          </button>
        </section>
      </main>
    </div>
  );
}
