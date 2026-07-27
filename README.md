web: wire the frontend to fetch live data from the API
page.tsx (member and console routes) become async Server Components
that fetch server-side via a new web/lib/api-client.ts, then pass the
result into MemberExperience/IssuerConsole as a `live` prop. Fetching
server-side means CORS never applies to this path -- it's a
server-to-server call, not a browser cross-origin request.

Falls back to the existing static demo data (unchanged) whenever
AURUM_API_BASE_URL is unset or the API is unreachable, with a small
visible note distinguishing "not configured" from "configured but
unreachable" -- never silently passing static numbers off as live.

Replaces the client-inlined VITE_API_BASE_URL convention (docs/DEPLOY.md,
render.yaml, docker-compose.yml, deploy-web.yml) with a plain server-side
AURUM_API_BASE_URL env var, read via process.env at request time --
works identically on Vercel, Render, or Cloud Run, and can be changed
without a rebuild.

Verified against a locally running API (uvicorn, synthetic repository
mode): confirmed all three states (live, not-configured, unreachable)
render correctly via the actual vinext build+start path used in
production -- npm run dev's Miniflare-based dev server does not
propagate server env vars the same way, which is a pre-existing
framework quirk, not something this change introduces.
