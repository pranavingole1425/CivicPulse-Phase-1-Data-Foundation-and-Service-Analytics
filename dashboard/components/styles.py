"""Theme-adaptive executive styling, glassmorphic KPI cards, banners, and Plotly helpers."""

from __future__ import annotations

import html
from typing import Any

import plotly.graph_objects as go
import streamlit as st

PRIMARY_NAVY = "#0B4F8A"
PRIMARY_BLUE = "#1D6FA5"
ACCENT_BLUE = "#3898EC"
LIGHT_BLUE = "#EBF4FC"
TEAL_BLUE = "#0E8A9D"
SLATE_TEXT = "#0F172A"
MUTED_TEXT = "#334155"
BORDER_BLUE = "#CFE2F3"
AMBER_WARN = "#D97706"
RED_ALERT = "#DC2626"
GREEN_OK = "#15803D"

# Mid-to-vibrant palette chosen for strong contrast on BOTH Light and Dark backgrounds
BLUE_PALETTE: list[str] = [
    "#155E9A",
    "#1D6FA5",
    "#0EA5E9",
    "#0D9488",
    "#3B82F6",
    "#6366F1",
    "#0284C7",
    "#64748B",
]

DARK_PALETTE: list[str] = [
    "#38BDF8",
    "#60A5FA",
    "#22D3EE",
    "#2DD4BF",
    "#818CF8",
    "#A78BFA",
    "#34D399",
    "#94A3B8",
]

THEME_OPTIONS: tuple[str, ...] = ("Auto", "Light", "Dark")


def _is_hex_dark(hex_color: str) -> bool | None:
    """Return True if a #RRGGBB color has relative luminance < 0.5."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return None
    try:
        r = int(cleaned[0:2], 16) / 255.0
        g = int(cleaned[2:4], 16) / 255.0
        b = int(cleaned[4:6], 16) / 255.0
    except ValueError:
        return None
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 0.5


def resolve_theme_mode() -> str:
    """Return active effective theme (`'dark'` or `'light'`).

    Respects the optional sidebar override (`cp_theme_mode`), otherwise inspects
    Streamlit's live `st.context.theme` (or configured `theme.base`).
    """
    override = str(st.session_state.get("cp_theme_mode", "Auto")).strip().lower()
    if override in {"dark", "light"}:
        return override

    try:
        ctx_theme = getattr(st.context, "theme", None)
        if ctx_theme is not None:
            raw_type = (
                ctx_theme.get("type")
                if isinstance(ctx_theme, dict)
                else getattr(ctx_theme, "type", None)
            )
            if str(raw_type).lower() == "dark":
                return "dark"
            if str(raw_type).lower() == "light":
                return "light"
            bg_col = (
                ctx_theme.get("backgroundColor")
                if isinstance(ctx_theme, dict)
                else getattr(ctx_theme, "backgroundColor", None)
            )
            if isinstance(bg_col, str):
                lum_dark = _is_hex_dark(bg_col)
                if lum_dark is not None:
                    return "dark" if lum_dark else "light"
    except Exception:
        pass

    try:
        base_opt = st.get_option("theme.base")
        if str(base_opt).lower() == "dark":
            return "dark"
    except Exception:
        pass
    return "light"


def is_dark_theme() -> bool:
    """Return True when the active effective dashboard theme is dark."""
    return resolve_theme_mode() == "dark"


def get_theme_palette() -> dict[str, Any]:
    """Return high-contrast colors tuned for the active Light or Dark theme."""
    if is_dark_theme():
        return {
            "is_dark": True,
            "navy": "#60A5FA",
            "blue": "#38BDF8",
            "accent": "#22D3EE",
            "teal": "#2DD4BF",
            "warn": "#FBBF24",
            "alert": "#F87171",
            "ok": "#34D399",
            "text": "#F1F5F9",
            "muted": "#CBD5E1",
            "title": "#E0F2FE",
            "grid": "rgba(148, 163, 184, 0.18)",
            "axis_line": "rgba(148, 163, 184, 0.36)",
            "hover_bg": "#0F172A",
            "hover_fg": "#F8FAFC",
            "palette": DARK_PALETTE,
            "heat_scale": ["#EF4444", "#38BDF8", "#22D3EE"],
            "heat_scale_inv": ["#22D3EE", "#38BDF8", "#EF4444"],
            "volume_scale": ["#38BDF8", "#60A5FA", "#818CF8"],
        }
    return {
        "is_dark": False,
        "navy": PRIMARY_NAVY,
        "blue": PRIMARY_BLUE,
        "accent": ACCENT_BLUE,
        "teal": TEAL_BLUE,
        "warn": "#D97706",
        "alert": "#DC2626",
        "ok": GREEN_OK,
        "text": SLATE_TEXT,
        "muted": MUTED_TEXT,
        "title": PRIMARY_NAVY,
        "grid": "rgba(100, 116, 139, 0.20)",
        "axis_line": "rgba(100, 116, 139, 0.45)",
        "hover_bg": "#FFFFFF",
        "hover_fg": "#0F172A",
        "palette": BLUE_PALETTE,
        "heat_scale": ["#DC2626", "#3898EC", "#0B4F8A"],
        "heat_scale_inv": ["#3898EC", "#0B4F8A", "#DC2626"],
        "volume_scale": ["#7CC0F7", "#1D6FA5", "#0B4F8A"],
    }


# Adaptive CSS tokens derived directly from Streamlit's live --text-color,
# --background-color, and --secondary-background-color so Auto mode stays 100%
# readable instantaneously when the user switches Light <-> Dark in Settings.
_AUTO_ADAPTIVE_TOKENS = """
    --cp-bg: var(--background-color, #F4F8FB);
    --cp-bg-glow-1: color-mix(in srgb, #0EA5E9 11%, transparent);
    --cp-bg-glow-2: color-mix(in srgb, #0B4F8A 9%, transparent);
    --cp-sidebar-bg: color-mix(in srgb, var(--secondary-background-color, #FFFFFF) 94%, var(--background-color, #F4F8FB));
    --cp-surface: color-mix(in srgb, var(--background-color, #FFFFFF) 82%, var(--secondary-background-color, #F8FAFC));
    --cp-surface-solid: var(--secondary-background-color, #FFFFFF);
    --cp-surface-hover: color-mix(in srgb, var(--background-color, #FFFFFF) 70%, var(--secondary-background-color, #FFFFFF));
    --cp-input-bg: var(--secondary-background-color, #FFFFFF);
    --cp-text: var(--text-color, #0F172A);
    --cp-heading: color-mix(in srgb, #1D6FA5 60%, var(--text-color, #0B4F8A));
    --cp-muted: color-mix(in srgb, var(--text-color, #334155) 82%, var(--background-color, #FFFFFF));
    --cp-subtle: color-mix(in srgb, var(--text-color, #475569) 70%, var(--background-color, #FFFFFF));
    --cp-border: color-mix(in srgb, var(--text-color, #0F172A) 15%, transparent);
    --cp-border-hover: color-mix(in srgb, #3898EC 55%, var(--border-color, transparent));
    --cp-accent: color-mix(in srgb, #1D6FA5 72%, var(--text-color, #0B4F8A));
    --cp-accent-2: #0E8A9D;
    --cp-accent-glow: color-mix(in srgb, #3898EC 22%, transparent);
    --cp-pill-bg: color-mix(in srgb, var(--secondary-background-color, #FFFFFF) 88%, var(--background-color, #FFFFFF));
    --cp-pill-text: color-mix(in srgb, #1D6FA5 65%, var(--text-color, #0B4F8A));
    --cp-banner-bg: color-mix(in srgb, #1D6FA5 12%, var(--background-color, #FFFFFF));
    --cp-banner-border: #1D6FA5;
    --cp-banner-text: var(--text-color, #0F172A);
    --cp-warn-bg: color-mix(in srgb, #D97706 14%, var(--background-color, #FFFFFF));
    --cp-warn-border: #D97706;
    --cp-warn-text: var(--text-color, #78350F);
    --cp-kpi-value: color-mix(in srgb, #1D6FA5 68%, var(--text-color, #0B4F8A));
    --cp-kpi-warn: color-mix(in srgb, #D97706 82%, var(--text-color, #92400E));
    --cp-kpi-alert: color-mix(in srgb, #DC2626 82%, var(--text-color, #B91C1C));
    --cp-kpi-ok: color-mix(in srgb, #16A34A 82%, var(--text-color, #15803D));
    --cp-shadow: 0 8px 24px -8px rgba(15, 23, 42, 0.14), 0 2px 6px -1px rgba(15, 23, 42, 0.06);
    --cp-shadow-hover: 0 18px 36px -10px rgba(29, 111, 165, 0.24), 0 4px 12px -2px rgba(15, 23, 42, 0.10);
    --cp-inner-hi: inset 0 1px 0 color-mix(in srgb, var(--text-color, #FFFFFF) 6%, transparent);
    --cp-tab-bg: color-mix(in srgb, #1D6FA5 16%, var(--secondary-background-color, #E2E8F0));
"""

_EXPLICIT_LIGHT_TOKENS = """
    --background-color: #F4F8FB;
    --secondary-background-color: #FFFFFF;
    --text-color: #0F172A;
    --cp-bg: #F4F8FB;
    --cp-bg-glow-1: rgba(14, 165, 233, 0.11);
    --cp-bg-glow-2: rgba(11, 79, 138, 0.08);
    --cp-sidebar-bg: #FFFFFF;
    --cp-surface: rgba(255, 255, 255, 0.94);
    --cp-surface-solid: #FFFFFF;
    --cp-surface-hover: #FFFFFF;
    --cp-input-bg: #FFFFFF;
    --cp-text: #0F172A;
    --cp-heading: #0B4F8A;
    --cp-muted: #334155;
    --cp-subtle: #475569;
    --cp-border: rgba(15, 23, 42, 0.14);
    --cp-border-hover: rgba(29, 111, 165, 0.45);
    --cp-accent: #0B4F8A;
    --cp-accent-2: #0E8A9D;
    --cp-accent-glow: rgba(56, 152, 236, 0.18);
    --cp-pill-bg: #FFFFFF;
    --cp-pill-text: #0B4F8A;
    --cp-banner-bg: #EBF4FC;
    --cp-banner-border: #1D6FA5;
    --cp-banner-text: #0F172A;
    --cp-warn-bg: #FEF3C7;
    --cp-warn-border: #D97706;
    --cp-warn-text: #78350F;
    --cp-kpi-value: #0B4F8A;
    --cp-kpi-warn: #92400E;
    --cp-kpi-alert: #B91C1C;
    --cp-kpi-ok: #15803D;
    --cp-shadow: 0 8px 24px -8px rgba(15, 23, 42, 0.10), 0 2px 6px -1px rgba(15, 23, 42, 0.05);
    --cp-shadow-hover: 0 18px 36px -10px rgba(11, 79, 138, 0.20), 0 4px 12px -2px rgba(15, 23, 42, 0.08);
    --cp-inner-hi: inset 0 1px 0 rgba(255, 255, 255, 0.90);
    --cp-tab-bg: #DCEEFF;
"""

_EXPLICIT_DARK_TOKENS = """
    --background-color: #060B16;
    --secondary-background-color: #0F172A;
    --text-color: #F1F5F9;
    --cp-bg: #060B16;
    --cp-bg-glow-1: rgba(56, 189, 248, 0.16);
    --cp-bg-glow-2: rgba(20, 184, 166, 0.12);
    --cp-sidebar-bg: #0B1221;
    --cp-surface: rgba(15, 23, 42, 0.88);
    --cp-surface-solid: #0F172A;
    --cp-surface-hover: rgba(22, 33, 58, 0.96);
    --cp-input-bg: #1E293B;
    --cp-text: #F1F5F9;
    --cp-heading: #7DD3FC;
    --cp-muted: #CBD5E1;
    --cp-subtle: #94A3B8;
    --cp-border: rgba(56, 189, 248, 0.22);
    --cp-border-hover: rgba(56, 189, 248, 0.52);
    --cp-accent: #38BDF8;
    --cp-accent-2: #2DD4BF;
    --cp-accent-glow: rgba(56, 189, 248, 0.24);
    --cp-pill-bg: #1E293B;
    --cp-pill-text: #7DD3FC;
    --cp-banner-bg: rgba(14, 116, 144, 0.24);
    --cp-banner-border: #38BDF8;
    --cp-banner-text: #F1F5F9;
    --cp-warn-bg: rgba(180, 83, 9, 0.26);
    --cp-warn-border: #FBBF24;
    --cp-warn-text: #FEF3C7;
    --cp-kpi-value: #7DD3FC;
    --cp-kpi-warn: #FBBF24;
    --cp-kpi-alert: #FCA5A5;
    --cp-kpi-ok: #6EE7B7;
    --cp-shadow: 0 10px 30px -8px rgba(0, 0, 0, 0.55), 0 2px 8px -2px rgba(0, 0, 0, 0.35);
    --cp-shadow-hover: 0 20px 44px -10px rgba(56, 189, 248, 0.22), 0 4px 14px -2px rgba(0, 0, 0, 0.50);
    --cp-inner-hi: inset 0 1px 0 rgba(255, 255, 255, 0.08);
    --cp-tab-bg: rgba(30, 41, 59, 0.90);
"""


def inject_dashboard_styles() -> None:
    """Apply theme-adaptive CivicPulse executive CSS with instant Light/Dark readability."""
    override = str(st.session_state.get("cp_theme_mode", "Auto")).strip().lower()
    if override == "dark":
        token_block = _EXPLICIT_DARK_TOKENS
    elif override == "light":
        token_block = _EXPLICIT_LIGHT_TOKENS
    else:
        token_block = _AUTO_ADAPTIVE_TOKENS

    explicit_chrome_override = ""
    if override in {"light", "dark"}:
        explicit_chrome_override = """
            .stApp,
            [data-testid="stAppViewContainer"] {
                background-color: var(--cp-bg) !important;
                color: var(--cp-text) !important;
            }
            header[data-testid="stHeader"] {
                background-color: transparent !important;
            }
            section[data-testid="stSidebar"],
            section[data-testid="stSidebar"] > div {
                background-color: var(--cp-sidebar-bg) !important;
                color: var(--cp-text) !important;
            }
            .stApp [data-baseweb="select"] > div,
            .stApp [data-baseweb="input"] > div,
            .stApp input,
            .stApp textarea,
            section[data-testid="stSidebar"] [data-baseweb="select"] > div,
            section[data-testid="stSidebar"] [data-baseweb="input"] > div,
            section[data-testid="stSidebar"] input {
                background-color: var(--cp-input-bg) !important;
                color: var(--cp-text) !important;
                border-color: var(--cp-border) !important;
            }
            .stApp [data-baseweb="select"] span,
            section[data-testid="stSidebar"] [data-baseweb="select"] span,
            .stApp [data-baseweb="select"] svg,
            section[data-testid="stSidebar"] [data-baseweb="select"] svg {
                color: var(--cp-text) !important;
                fill: var(--cp-text) !important;
            }
            [data-baseweb="popover"],
            [data-baseweb="menu"],
            [role="listbox"],
            [role="option"] {
                background-color: var(--cp-surface-solid) !important;
                color: var(--cp-text) !important;
            }
        """

    st.markdown(
        f"""
        <style>
            :root,
            .stApp {{
                {token_block}
            }}

            @keyframes cpFadeUp {{
                from {{
                    opacity: 0;
                    transform: translateY(8px);
                }}
                to {{
                    opacity: 1;
                    transform: translateY(0);
                }}
            }}
            @keyframes cpSheen {{
                0% {{ transform: translateX(-120%) skewX(-18deg); }}
                100% {{ transform: translateX(260%) skewX(-18deg); }}
            }}

            .stApp {{
                background-image:
                    radial-gradient(880px 420px at 6% -6%, var(--cp-bg-glow-1), transparent 65%),
                    radial-gradient(760px 380px at 96% 8%, var(--cp-bg-glow-2), transparent 62%);
                background-attachment: fixed;
                color: var(--cp-text);
            }}
            {explicit_chrome_override}

            /* Headings, body copy, sidebar labels, and captions adapt cleanly in BOTH Light & Dark */
            .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
            section[data-testid="stSidebar"] h1,
            section[data-testid="stSidebar"] h2,
            section[data-testid="stSidebar"] h3 {{
                color: var(--cp-heading) !important;
                letter-spacing: -0.015em;
            }}
            .stApp [data-testid="stMarkdownContainer"],
            .stApp [data-testid="stMarkdownContainer"] p,
            .stApp [data-testid="stMarkdownContainer"] li,
            .stApp [data-testid="stMarkdownContainer"] strong,
            .stApp [data-testid="stWidgetLabel"] p,
            .stApp [data-testid="stWidgetLabel"] label,
            .stApp [data-testid="stRadio"] label p,
            .stApp [data-testid="stCheckbox"] label p,
            .stApp [data-testid="stMetricLabel"],
            section[data-testid="stSidebar"] label,
            section[data-testid="stSidebar"] label p,
            section[data-testid="stSidebar"] span {{
                color: var(--cp-text) !important;
            }}
            .stApp [data-testid="stCaptionContainer"],
            .stApp [data-testid="stCaptionContainer"] p,
            section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{
                color: var(--cp-muted) !important;
            }}
            .stApp code {{
                color: var(--cp-accent) !important;
                background-color: var(--cp-pill-bg) !important;
                border: 1px solid var(--cp-border);
                border-radius: 5px;
                padding: 0.08rem 0.35rem;
            }}

            section[data-testid="stSidebar"] {{
                background: var(--cp-sidebar-bg);
                backdrop-filter: blur(16px);
                -webkit-backdrop-filter: blur(16px);
                border-right: 1px solid var(--cp-border);
            }}
            .block-container {{
                padding-top: 1.35rem;
                padding-bottom: 2.25rem;
                max-width: 1460px;
            }}

            /* Executive Hero Header */
            .cp-header {{
                position: relative;
                overflow: hidden;
                background: linear-gradient(135deg, #072F54 0%, #0B4F8A 48%, #0E8A9D 100%);
                color: #FFFFFF;
                padding: 1.25rem 1.55rem;
                border-radius: 16px;
                border: 1px solid rgba(125, 211, 252, 0.28);
                margin-bottom: 1rem;
                box-shadow: 0 18px 40px -16px rgba(11, 79, 138, 0.52),
                            inset 0 1px 0 rgba(255, 255, 255, 0.22);
            }}
            .cp-header::after {{
                content: "";
                position: absolute;
                top: 0;
                left: 0;
                width: 42%;
                height: 100%;
                background: linear-gradient(
                    90deg,
                    transparent 0%,
                    rgba(255, 255, 255, 0.10) 50%,
                    transparent 100%
                );
                animation: cpSheen 8s ease-in-out infinite;
                pointer-events: none;
            }}
            .cp-header-top {{
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 0.75rem;
                flex-wrap: wrap;
            }}
            .cp-header h1 {{
                margin: 0;
                font-size: 1.5rem;
                font-weight: 700;
                letter-spacing: -0.02em;
                color: #FFFFFF !important;
            }}
            .cp-header-badge {{
                display: inline-flex;
                align-items: center;
                gap: 0.4rem;
                background: rgba(255, 255, 255, 0.14);
                border: 1px solid rgba(255, 255, 255, 0.28);
                backdrop-filter: blur(8px);
                color: #F0F9FF !important;
                border-radius: 999px;
                padding: 0.24rem 0.72rem;
                font-size: 0.72rem;
                font-weight: 600;
                letter-spacing: 0.04em;
                text-transform: uppercase;
            }}
            .cp-badge-dot {{
                width: 7px;
                height: 7px;
                border-radius: 50%;
                background: #34D399;
                box-shadow: 0 0 8px #34D399;
            }}
            .cp-header p {{
                margin: 0.32rem 0 0 0;
                font-size: 0.9rem;
                color: #E0F2FE !important;
            }}

            /* Filter Pills */
            .cp-filter-pills {{
                display: flex;
                flex-wrap: wrap;
                gap: 0.45rem;
                margin-bottom: 0.9rem;
            }}
            .cp-pill {{
                background: var(--cp-pill-bg);
                backdrop-filter: blur(10px);
                border: 1px solid var(--cp-border);
                color: var(--cp-pill-text);
                border-radius: 999px;
                padding: 0.24rem 0.75rem;
                font-size: 0.76rem;
                font-weight: 600;
                box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05);
                transition: transform 0.18s ease, border-color 0.18s ease;
            }}
            .cp-pill:hover {{
                transform: translateY(-1px);
                border-color: var(--cp-border-hover);
            }}

            /* Glassmorphic KPI Cards */
            .cp-kpi-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(168px, 1fr));
                gap: 0.85rem;
                margin-bottom: 1.1rem;
            }}
            .cp-kpi-card {{
                position: relative;
                overflow: hidden;
                background: var(--cp-surface);
                backdrop-filter: blur(14px);
                -webkit-backdrop-filter: blur(14px);
                border: 1px solid var(--cp-border);
                border-radius: 14px;
                padding: 0.95rem 1.08rem;
                box-shadow: var(--cp-shadow), var(--cp-inner-hi);
                transition: transform 0.22s cubic-bezier(0.22, 1, 0.36, 1),
                            box-shadow 0.22s ease,
                            border-color 0.22s ease,
                            background 0.22s ease;
                animation: cpFadeUp 0.32s ease-out both;
            }}
            .cp-kpi-card::before {{
                content: "";
                position: absolute;
                top: 0;
                left: 0;
                right: 0;
                height: 3.5px;
                background: linear-gradient(90deg, var(--cp-accent), var(--cp-accent-2));
            }}
            .cp-kpi-card:hover {{
                transform: translateY(-3px);
                background: var(--cp-surface-hover);
                border-color: var(--cp-border-hover);
                box-shadow: var(--cp-shadow-hover), var(--cp-inner-hi);
            }}
            .cp-kpi-card.warn::before {{
                background: linear-gradient(90deg, #F59E0B, #D97706);
            }}
            .cp-kpi-card.alert::before {{
                background: linear-gradient(90deg, #F87171, #DC2626);
            }}
            .cp-kpi-card.ok::before {{
                background: linear-gradient(90deg, #34D399, #059669);
            }}
            .cp-kpi-label {{
                font-size: 0.72rem;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.05em;
                color: var(--cp-muted);
                margin-bottom: 0.32rem;
            }}
            .cp-kpi-value {{
                font-size: 1.52rem;
                font-weight: 750;
                font-variant-numeric: tabular-nums;
                color: var(--cp-kpi-value);
                line-height: 1.18;
            }}
            .cp-kpi-card.warn .cp-kpi-value {{ color: var(--cp-kpi-warn); }}
            .cp-kpi-card.alert .cp-kpi-value {{ color: var(--cp-kpi-alert); }}
            .cp-kpi-card.ok .cp-kpi-value {{ color: var(--cp-kpi-ok); }}
            .cp-kpi-sub {{
                font-size: 0.76rem;
                color: var(--cp-subtle);
                margin-top: 0.28rem;
            }}

            /* Info & Warning Banners */
            .cp-banner {{
                background: var(--cp-banner-bg);
                backdrop-filter: blur(10px);
                border: 1px solid var(--cp-border);
                border-left: 4px solid var(--cp-banner-border);
                border-radius: 10px;
                padding: 0.75rem 1rem;
                margin-bottom: 0.95rem;
                font-size: 0.88rem;
                font-weight: 500;
                color: var(--cp-banner-text);
                box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
            }}
            .cp-banner-warn {{
                background: var(--cp-warn-bg);
                backdrop-filter: blur(10px);
                border: 1px solid rgba(217, 119, 6, 0.32);
                border-left: 4px solid var(--cp-warn-border);
                border-radius: 10px;
                padding: 0.75rem 1rem;
                margin-bottom: 0.95rem;
                font-size: 0.88rem;
                font-weight: 500;
                color: var(--cp-warn-text);
                box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
            }}

            /* Elevated Chart & DataFrame Glass Containers */
            div[data-testid="stPlotlyChart"],
            div[data-testid="stDataFrame"] {{
                background: var(--cp-surface);
                backdrop-filter: blur(12px);
                -webkit-backdrop-filter: blur(12px);
                border: 1px solid var(--cp-border);
                border-radius: 14px;
                padding: 0.5rem 0.6rem;
                box-shadow: var(--cp-shadow), var(--cp-inner-hi);
                transition: border-color 0.2s ease, box-shadow 0.2s ease;
            }}
            div[data-testid="stPlotlyChart"]:hover {{
                border-color: var(--cp-border-hover);
                box-shadow: var(--cp-shadow-hover), var(--cp-inner-hi);
            }}

            /* Instant CSS Theme Sync for All Plotly SVG Text Elements */
            div[data-testid="stPlotlyChart"] svg text.gtitle {{
                fill: var(--cp-heading) !important;
            }}
            div[data-testid="stPlotlyChart"] svg .xtick text,
            div[data-testid="stPlotlyChart"] svg .ytick text,
            div[data-testid="stPlotlyChart"] svg .cbtick text {{
                fill: var(--cp-muted) !important;
            }}
            div[data-testid="stPlotlyChart"] svg text.xtitle,
            div[data-testid="stPlotlyChart"] svg text.ytitle,
            div[data-testid="stPlotlyChart"] svg text.cbtitle,
            div[data-testid="stPlotlyChart"] svg text.legendtext,
            div[data-testid="stPlotlyChart"] svg text.bartext-outside {{
                fill: var(--cp-text) !important;
            }}

            /* Polished Tabs & Buttons */
            div[data-testid="stTabs"] button[role="tab"],
            div[data-testid="stTabs"] button[role="tab"] p {{
                border-radius: 999px;
                color: var(--cp-muted) !important;
                font-weight: 600;
            }}
            div[data-testid="stTabs"] button[role="tab"] {{
                padding: 0.35rem 0.9rem;
                transition: background-color 0.18s ease, color 0.18s ease;
            }}
            div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {{
                background: var(--cp-tab-bg);
            }}
            div[data-testid="stTabs"] button[role="tab"][aria-selected="true"],
            div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] p {{
                color: var(--cp-heading) !important;
            }}

            .stDownloadButton button,
            .stDownloadButton button p,
            .stButton button,
            .stButton button p {{
                color: var(--cp-text) !important;
                font-weight: 600 !important;
            }}
            .stDownloadButton button,
            .stButton button {{
                border-radius: 10px !important;
                border: 1px solid var(--cp-border) !important;
                background: var(--cp-surface-solid) !important;
                transition: transform 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease !important;
            }}
            .stDownloadButton button:hover,
            .stButton button:hover {{
                transform: translateY(-1px);
                border-color: var(--cp-border-hover) !important;
                box-shadow: 0 6px 16px var(--cp-accent-glow) !important;
            }}

            @media (prefers-reduced-motion: reduce) {{
                .cp-header::after,
                .cp-kpi-card {{
                    animation: none !important;
                }}
                .cp-kpi-card,
                .cp-pill,
                div[data-testid="stPlotlyChart"] {{
                    transition: none !important;
                }}
            }}
            @media (max-width: 1024px) {{
                div[data-testid="stHorizontalBlock"] {{
                    flex-wrap: wrap;
                    gap: 0.65rem;
                }}
            }}
            @media (max-width: 768px) {{
                .block-container {{
                    padding-left: 0.85rem;
                    padding-right: 0.85rem;
                }}
                .cp-header {{
                    padding: 0.95rem 1rem;
                    border-radius: 12px;
                }}
                .cp-header h1 {{
                    font-size: 1.15rem;
                }}
                .cp-header p {{
                    font-size: 0.8rem;
                }}
                .cp-kpi-grid {{
                    grid-template-columns: repeat(2, 1fr);
                    gap: 0.55rem;
                }}
                .cp-kpi-value {{
                    font-size: 1.2rem;
                }}
                div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {{
                    min-width: 100% !important;
                    flex: 1 1 100% !important;
                }}
            }}
            @media (max-width: 420px) {{
                .cp-kpi-grid {{
                    grid-template-columns: 1fr;
                }}
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app_header(page_subtitle: str | None = None) -> None:
    """Render the CivicPulse executive header banner."""
    sub = "Kshipra Jal Seva Limited | Ujjain"
    if page_subtitle:
        sub = f"{sub} — {page_subtitle}"
    st.markdown(
        f"""
        <div class="cp-header">
            <div class="cp-header-top">
                <h1>CivicPulse – Water &amp; Sewer Service Analytics</h1>
                <span class="cp-header-badge">
                    <span class="cp-badge-dot"></span>
                    DuckDB Warehouse · Zero PII
                </span>
            </div>
            <p>{html.escape(sub)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_cards(cards: list[dict[str, Any]]) -> None:
    """Render a responsive grid of glassmorphic KPI cards with HTML escaping."""
    blocks: list[str] = ['<div class="cp-kpi-grid">']
    for idx, card in enumerate(cards):
        tone = str(card.get("tone", "")).strip()
        cls = f"cp-kpi-card {tone}".strip()
        label = html.escape(str(card.get("label", "")))
        value = html.escape(str(card.get("value", "")))
        sub = html.escape(str(card.get("sub", "")))
        sub_html = f'<div class="cp-kpi-sub">{sub}</div>' if sub else ""
        delay_ms = min(idx * 35, 210)
        blocks.append(
            f'<div class="{cls}" style="animation-delay:{delay_ms}ms;">'
            f'<div class="cp-kpi-label">{label}</div>'
            f'<div class="cp-kpi-value">{value}</div>'
            f"{sub_html}"
            f"</div>"
        )
    blocks.append("</div>")
    st.markdown("".join(blocks), unsafe_allow_html=True)


def render_info_banner(message: str, warning: bool = False) -> None:
    """Render a theme-adaptive info or provisional notice banner."""
    cls = "cp-banner-warn" if warning else "cp-banner"
    st.markdown(
        f'<div class="{cls}">{html.escape(message)}</div>',
        unsafe_allow_html=True,
    )


def _adapt_trace_typography_and_colors(fig: go.Figure, pal: dict[str, Any]) -> None:
    """Ensure bar/pie labels have high contrast and upgrade dark navy traces in Dark Mode."""
    color_remap = (
        {
            PRIMARY_NAVY.lower(): pal["navy"],
            PRIMARY_BLUE.lower(): pal["blue"],
            ACCENT_BLUE.lower(): pal["accent"],
            "#164e63": pal["teal"],
            "#b91c1c": pal["alert"],
        }
        if pal["is_dark"]
        else {}
    )
    for trace in fig.data:
        if trace.type == "bar":
            trace.update(
                outsidetextfont=dict(color=pal["text"], size=11),
                insidetextfont=dict(color="#FFFFFF", size=11),
            )
            if color_remap:
                marker_color = getattr(trace.marker, "color", None)
                if isinstance(marker_color, str) and marker_color.lower() in color_remap:
                    trace.update(marker_color=color_remap[marker_color.lower()])
        elif trace.type == "scatter" and color_remap:
            line_color = getattr(trace.line, "color", None)
            if isinstance(line_color, str) and line_color.lower() in color_remap:
                trace.update(line_color=color_remap[line_color.lower()])
        elif trace.type == "pie":
            trace.update(textfont=dict(color="#FFFFFF"))


def apply_blue_theme(
    fig: go.Figure,
    title: str = "",
    height: int = 360,
    show_legend: bool = True,
) -> go.Figure:
    """Apply theme-adaptive Light/Dark executive styling and disable slow Plotly transitions."""
    pal = get_theme_palette()
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=pal["title"]), x=0.01),
        autosize=True,
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=pal["text"], size=12),
        margin=dict(l=40, r=20, t=48 if title else 24, b=40),
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            title_text="",
            font=dict(color=pal["text"], size=11),
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(
            bgcolor=pal["hover_bg"],
            bordercolor=pal["accent"],
            font=dict(color=pal["hover_fg"], size=12),
        ),
        transition_duration=0,
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=pal["axis_line"],
        tickfont=dict(color=pal["muted"]),
        title_font=dict(color=pal["text"]),
    )
    fig.update_yaxes(
        gridcolor=pal["grid"],
        linecolor=pal["axis_line"],
        tickfont=dict(color=pal["muted"]),
        title_font=dict(color=pal["text"]),
    )
    _adapt_trace_typography_and_colors(fig, pal)
    return fig
