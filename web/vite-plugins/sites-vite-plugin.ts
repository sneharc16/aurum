// AURUM · sites-vite-plugin shim.
//
// The original plugin was specific to ChatGPT sites hosting (used at
// aurum-value.dxtx8yxfjr.chatgpt.site) and was never committed to git.
// For generic environments (Vercel, local dev, CI), a no-op passthrough
// is safe — the plugin adds no application behavior, only hosting-side
// integrations that Vercel doesn't need.
import type { Plugin } from "vite";
export function sites(): Plugin {
  return {
    name: "aurum-sites-shim",
  };
}
