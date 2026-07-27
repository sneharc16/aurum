"use client";

import { useEffect, useRef, useState } from "react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ArrowRight } from "lucide-react";

export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={`card ${className}`}>{children}</section>;
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="eyebrow">{children}</p>;
}

export function Money({
  value,
  maximumFractionDigits = 0,
}: {
  value: number;
  maximumFractionDigits?: number;
}) {
  return (
    <span
      className="money"
      aria-label={`${value.toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits,
      })} US dollars`}
    >
      {value.toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits,
      })}
    </span>
  );
}

export function Chip({
  children,
  atRisk = false,
}: {
  children: ReactNode;
  atRisk?: boolean;
}) {
  return <span className={`chip ${atRisk ? "at-risk" : ""}`}>{children}</span>;
}

export function QuietButton({
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button className="quiet-button" type="button" {...props}>
      {children}
      <ArrowRight aria-hidden="true" size={15} strokeWidth={1.5} />
    </button>
  );
}

export function RingMeter({
  realized,
  fee,
  daysToAnniversary,
}: {
  realized: number;
  fee: number;
  daysToAnniversary: number;
}) {
  const radius = 88;
  const circumference = 2 * Math.PI * radius;
  const rvr = realized / fee;
  const progress = Math.min(rvr, 1);
  const dashOffset = circumference * (1 - progress);
  const recovered = rvr >= 1;
  const [justCrossed, setJustCrossed] = useState(false);
  const wasRecovered = useRef(recovered);

  useEffect(() => {
    if (recovered && !wasRecovered.current) {
      setJustCrossed(true);
      const timer = setTimeout(() => setJustCrossed(false), 300);
      wasRecovered.current = recovered;
      return () => clearTimeout(timer);
    }
    wasRecovered.current = recovered;
  }, [recovered]);

  return (
    <div
      className={`ring-wrap ${justCrossed ? "ring-pulse" : ""}`}
      role="img"
      aria-label={`${Math.round(rvr * 100)} percent fee recovery. ${realized.toLocaleString(
        "en-US",
        { style: "currency", currency: "USD", maximumFractionDigits: 0 },
      )} of ${fee.toLocaleString("en-US", {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
      })} realized.`}
    >
      <svg viewBox="0 0 220 220" aria-hidden="true">
        <circle className="ring-track" cx="110" cy="110" r={radius} />
        <circle
          className={`ring-value ${recovered ? "is-recovered" : ""}`}
          cx="110"
          cy="110"
          r={radius}
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
        />
      </svg>
      <div className="ring-center">
        <strong>
          <Money value={realized} />
        </strong>
        <span>
          of <Money value={fee} /> fee realized
        </span>
      </div>
      {!recovered && daysToAnniversary <= 90 ? (
        <span className="ring-status-dot" aria-hidden="true" />
      ) : null}
    </div>
  );
}
