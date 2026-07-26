import Link from "next/link";
import { Sparkles } from "lucide-react";

export function SiteHeader({ current }: { current: "member" | "console" }) {
  return (
    <header className="site-header">
      <div className="header-inner">
        <Link className="brand-lockup" href="/" aria-label="AURUM member value home">
          <span className="brand-mark" aria-hidden="true">
            A
          </span>
          <span className="brand-copy">
            <span className="brand-name">AURUM</span>
            <span className="brand-subtitle">A Card Member Value Experience</span>
          </span>
        </Link>
        <nav className="primary-nav" aria-label="Primary">
          <Link
            className="nav-link"
            href="/"
            aria-current={current === "member" ? "page" : undefined}
          >
            My value
          </Link>
          <Link
            className="nav-link"
            href="/console"
            aria-current={current === "console" ? "page" : undefined}
          >
            Issuer console
          </Link>
          <span className="synthetic-pill">
            <Sparkles aria-hidden="true" size={12} strokeWidth={1.5} />
            <span>Synthetic demo</span>
          </span>
        </nav>
      </div>
    </header>
  );
}
