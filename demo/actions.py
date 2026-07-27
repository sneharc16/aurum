"""Storyboard action executors.

Each `action` in ``config.yaml`` maps to one of the async functions here.
The functions are intentionally forgiving: a missing selector logs a warning
and skips rather than crashing, because the recording is a one-shot artifact
and we'd rather ship a slightly-worse video than no video at all.

Available actions (see config.yaml comments):
    navigate      — page.goto(base_url + args.path)
    caption       — pure-overlay beat, no browser interaction
    wait          — hold the current frame for the step duration
    scroll_to     — text-content search, then scroll into view
    hover         — text-content search, then hover
    click         — text-content search, then click
    screenshot    — snapshot the current viewport
    eval          — run arbitrary JS in the page (advanced)
    pause         — same as wait; alias for readability
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from .overlay import set_caption

log = logging.getLogger("aurum.demo")


async def _wait_ms(page, ms: int) -> None:
    await page.wait_for_timeout(ms)


async def _find_text_loc(page, texts: list[str], strategy: str = "any"):
    """Return the first visible Locator matching any of the target texts.

    Uses Playwright's built-in ``get_by_text`` with a permissive substring
    match. Returns None if nothing visible was found — the caller decides
    whether that's a fatal or skippable outcome.
    """
    for t in texts:
        # exact=False + partial substring; Playwright already de-dupes.
        loc = page.get_by_text(t, exact=False).first
        try:
            if await loc.is_visible():
                return loc
        except Exception:
            continue
    if strategy == "any":
        return None
    raise LookupError(f"none of {texts!r} visible on page")


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

async def act_navigate(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    path = args.get("path", "/")
    url = site_cfg["base_url"].rstrip("/") + path
    timeout = int(site_cfg.get("page_load_timeout_ms", 20000))
    log.info("navigate → %s", url)
    await page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    try:
        await page.wait_for_load_state("networkidle", timeout=timeout)
    except Exception as e:                                              # noqa: BLE001
        log.warning("networkidle wait timed out (%s); continuing anyway", e)


async def act_caption(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    # Caption content is applied by the runner before this executes; here we
    # just hold the frame stable.
    pass


async def act_wait(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    pass  # Runner handles the pause via duration_s.


async def act_scroll_to(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    texts = args.get("text") or args.get("texts") or []
    if isinstance(texts, str):
        texts = [texts]
    strategy = args.get("strategy", "any")
    loc = await _find_text_loc(page, texts, strategy)
    if loc is None:
        log.warning("scroll_to: no visible match for %r — staying at current scroll", texts)
        return
    try:
        await loc.scroll_into_view_if_needed(timeout=4000)
    except Exception as e:                                              # noqa: BLE001
        log.warning("scroll_into_view failed: %s", e)


async def act_hover(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    texts = args.get("text") or []
    if isinstance(texts, str):
        texts = [texts]
    loc = await _find_text_loc(page, texts, "any")
    if loc is None:
        log.warning("hover: no visible match for %r", texts)
        return
    try:
        await loc.hover(timeout=3000)
    except Exception as e:                                              # noqa: BLE001
        log.warning("hover failed: %s", e)


async def act_click(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    texts = args.get("text") or []
    if isinstance(texts, str):
        texts = [texts]
    loc = await _find_text_loc(page, texts, "any")
    if loc is None:
        log.warning("click: no visible match for %r", texts)
        return
    try:
        await loc.click(timeout=3000, delay=80)
    except Exception as e:                                              # noqa: BLE001
        log.warning("click failed: %s", e)


async def act_screenshot(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> str | None:
    path = args.get("path")
    if not path:
        return None
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    await page.screenshot(path=path, full_page=bool(args.get("full_page", False)))
    return path


async def act_eval(page, args: dict[str, Any], site_cfg: dict[str, Any]) -> None:
    js = args.get("js", "")
    if js:
        await page.evaluate(js)


ACTION_MAP = {
    "navigate":   act_navigate,
    "caption":    act_caption,
    "wait":       act_wait,
    "scroll_to":  act_scroll_to,
    "hover":      act_hover,
    "click":      act_click,
    "screenshot": act_screenshot,
    "eval":       act_eval,
    "pause":      act_wait,
}
