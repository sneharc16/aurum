"""In-page caption overlay.

The overlay is a fixed-position ``<div>`` we inject once at the start of the
recording via ``page.add_style_tag`` + ``page.evaluate``. Each step updates
its text content by calling ``update_caption(page, text)`` — this is what
puts the narration on screen while the recording captures it.

Design tokens mirror spec §11.5.1 (deep navy, Libre Franklin, 12px radius).
"""
from __future__ import annotations

import json
from typing import Any


def build_overlay_script(overlay_cfg: dict[str, Any]) -> str:
    """Return the JS blob that installs the overlay on the current page."""
    style = {
        "position": "fixed",
        "left": "50%",
        "transform": "translateX(-50%)",
        overlay_cfg.get("position", "bottom"): "48px",
        "maxWidth": f"{overlay_cfg.get('max_width_pct', 70)}%",
        "padding": overlay_cfg.get("padding", "18px 28px"),
        "background": overlay_cfg.get("background", "rgba(0, 23, 90, 0.92)"),
        "color": overlay_cfg.get("color", "#FFFFFF"),
        "borderRadius": f"{overlay_cfg.get('border_radius_px', 12)}px",
        "fontFamily": overlay_cfg.get("font_family",
                                      "'Libre Franklin', Helvetica, Arial, sans-serif"),
        "fontSize": "20px",
        "lineHeight": "1.5",
        "fontWeight": "500",
        "textAlign": "center",
        "zIndex": "2147483647",
        "boxShadow": "0 12px 32px rgba(0,0,0,0.35)",
        "whiteSpace": "pre-wrap",
        "letterSpacing": "0.01em",
        "pointerEvents": "none",
        "transition": "opacity 300ms ease",
        "opacity": "0",
    }
    return f"""
    (() => {{
        const OVERLAY_ID = '__aurum_demo_overlay__';
        let el = document.getElementById(OVERLAY_ID);
        if (!el) {{
            el = document.createElement('div');
            el.id = OVERLAY_ID;
            document.body.appendChild(el);
        }}
        const style = {json.dumps(style)};
        Object.assign(el.style, style);
        el.textContent = '';
        window.__aurumSetCaption = (text) => {{
            const node = document.getElementById(OVERLAY_ID);
            if (!node) return;
            if (!text || !text.trim()) {{
                node.style.opacity = '0';
                node.textContent = '';
                return;
            }}
            node.textContent = text;
            requestAnimationFrame(() => {{ node.style.opacity = '1'; }});
        }};
    }})();
    """


async def install_overlay(page, overlay_cfg: dict[str, Any]) -> None:
    """Inject the overlay div + updater fn into the current page."""
    await page.evaluate(build_overlay_script(overlay_cfg))


async def set_caption(page, text: str) -> None:
    """Update the overlay's text (or hide it if text is empty)."""
    await page.evaluate("(t) => window.__aurumSetCaption && window.__aurumSetCaption(t)", text)
