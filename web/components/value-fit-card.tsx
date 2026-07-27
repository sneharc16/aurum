"use client";

import { BarChart3, ShieldCheck } from "lucide-react";
import type { NextBestAction } from "@/lib/demo-data";
import { Card, Eyebrow } from "@/components/ui";

const ACTION_LABEL: Record<NextBestAction, string> = {
  NUDGE: "Sound fit",
  DOWNGRADE_SAVE: "Lower-fee card may fit better",
  UPGRADE_OFFER: "Higher-tier card may fit better",
  ENROLL_NOW: "Enrollment gap",
};

const ACTION_TONE: Record<NextBestAction, string> = {
  NUDGE: "nudge",
  DOWNGRADE_SAVE: "downgrade-save",
  UPGRADE_OFFER: "",
  ENROLL_NOW: "enroll-now",
};

export function ValueFitCard({
  action,
  reason,
  currentProduct,
  alternativeProduct,
  alternativeRvr,
}: {
  action: NextBestAction;
  reason: string;
  currentProduct: string;
  alternativeProduct: string | null;
  alternativeRvr: number | null;
}) {
  const isSoundFit = action === "NUDGE";
  const tone = ACTION_TONE[action];

  return (
    <Card className="fit-card">
      <Eyebrow>Card fit check</Eyebrow>
      <div className="fit-card-heading">
        <h3>
          {isSoundFit
            ? "You're on the right card."
            : "A better fit may exist for you."}
        </h3>
        <span className={`action-chip ${tone}`.trim()}>
          {ACTION_LABEL[action]}
        </span>
      </div>
      <p>{reason}</p>
      <div className="fit-card-row">
        {isSoundFit ? (
          <>
            <ShieldCheck aria-hidden="true" size={17} strokeWidth={1.5} />
            <span>No product change recommended on {currentProduct}.</span>
          </>
        ) : (
          <>
            <BarChart3 aria-hidden="true" size={17} strokeWidth={1.5} />
            <span>
              Best fit: <strong>{alternativeProduct}</strong>
              {alternativeRvr !== null ? (
                <> · projected {alternativeRvr.toFixed(2)}× RVR</>
              ) : null}
            </span>
          </>
        )}
      </div>
    </Card>
  );
}
