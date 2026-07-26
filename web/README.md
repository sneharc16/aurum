# AURUM React experience

This directory contains the production member Value Meter and issuer decision
console. It is a React 19 and TypeScript application built by Vite through
Vinext and deployed through OpenAI Sites.

Live routes:

- `/` — synthetic card-member value, protection, and next-best-action view;
- `/console` — portfolio economics, model diagnostics, campaign measurement,
  and Value Fit queue.

## Local development

Node.js 22.13 or later is required.

```bash
npm ci
npm run dev
```

The source-of-truth demo documents live in `lib/demo-data.ts` and
`lib/console-data.ts`. Their shapes mirror the FastAPI responses so an API base
URL can replace the deterministic showcase data without redesigning components.

## Quality gates

```bash
npm run lint
npm test
```

`npm test` performs a production build, validates the deployable artifact, and
checks both rendered routes. The interface includes visible focus states,
semantic labels, reduced-motion behavior, responsive layouts, and chart
summaries that do not rely on color alone.

## Deployment identity

`.openai/hosting.json` preserves the opaque Sites project identifier. Do not
replace or derive that value when creating a new version. Deployment runbooks
and the FastAPI Cloud Run path are documented in `../docs/deployment.md`.
