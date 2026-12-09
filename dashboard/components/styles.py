"""Reusable styling, KPI cards, banners, and Plotly blue/white theme helpers."""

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
SLATE_TEXT = "#1E293B"
MUTED_TEXT = "#475569"
BORDER_BLUE = "#CFE2F3"
AMBER_WARN = "#B45309"
RED_ALERT = "#B91C1C"
GREEN_OK = "#15803D"

BLUE_PALETTE: list[str] = [
    "#0B4F8A",
    "#1D6FA5",
    "#3898EC",
    "#0E8A9D",
    "#5B8FB9",
    "#7CC0F7",
    "#164E63",
    "#64748B",
]


def inject_dashboard_styles() -> None:
    """Apply CivicPulse blue-and-white enterprise CSS with tablet/mobile responsiveness."""
    st.markdown(
        """
        <style>
            .stApp {
                background-color: #F4F8FB;
                color: #1E293B;
            }
            section[data-testid="stSidebar"] {
                background-color: #FFFFFF;
                border-right: 1px solid #D6E6F5;
            }
            .block-container {
                padding-top: 1.5rem;
                padding-bottom: 2rem;
            }
            .cp-header {
                background: linear-gradient(135deg, #0B4F8A 0%, #1D6FA5 100%);
                color: #FFFFFF;
                padding: 1.15rem 1.4rem;
                border-radius: 10px;
                margin-bottom: 0.9rem;
                box-shadow: 0 2px 8px rgba(11, 79, 138, 0.12);
            }
            .cp-header h1 {
                margin: 0;
                font-size: 1.45rem;
                font-weight: 700;
                letter-spacing: -0.01em;
                color: #FFFFFF;
            }
            .cp-header p {
                margin: 0.25rem 0 0 0;
                font-size: 0.9rem;
                color: #DCEEFF;
            }
            .cp-filter-pills {
                display: flex;
                flex-wrap: wrap;
                gap: 0.4rem;
                margin-bottom: 0.8rem;
            }
            .cp-pill {
                background-color: #FFFFFF;
                border: 1px solid #CFE2F3;
                color: #0B4F8A;
                border-radius: 999px;
                padding: 0.2rem 0.65rem;
                font-size: 0.76rem;
                font-weight: 600;
            }
            .cp-kpi-grid {
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
                gap: 0.75rem;
                margin-bottom: 1rem;
            }
            .cp-kpi-card {
                background-color: #FFFFFF;
                border: 1px solid #CFE2F3;
                border-top: 4px solid #1D6FA5;
                border-radius: 8px;
                padding: 0.85rem 1rem;
                box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
            }
            .cp-kpi-card.warn {
                border-top-color: #B45309;
            }
            .cp-kpi-card.alert {
                border-top-color: #B91C1C;
            }
            .cp-kpi-label {
                font-size: 0.76rem;
                font-weight: 600;
                text-transform: uppercase;
                letter-spacing: 0.03em;
                color: #475569;
                margin-bottom: 0.25rem;
            }
            .cp-kpi-value {
                font-size: 1.45rem;
                font-weight: 700;
                color: #0B4F8A;
                line-height: 1.2;
            }
            .cp-kpi-sub {
                font-size: 0.74rem;
                color: #64748B;
                margin-top: 0.25rem;
            }
            .cp-banner {
                background-color: #EBF4FC;
                border-left: 4px solid #1D6FA5;
                border-radius: 6px;
                padding: 0.7rem 0.95rem;
                margin-bottom: 0.9rem;
                font-size: 0.87rem;
                color: #1E293B;
            }
            .cp-banner-warn {
                background-color: #FEF3C7;
                border-left: 4px solid #B45309;
                border-radius: 6px;
                padding: 0.7rem 0.95rem;
                margin-bottom: 0.9rem;
                font-size: 0.87rem;
                color: #78350F;
            }
            @media (max-width: 1024px) {
                div[data-testid="stHorizontalBlock"] {
                    flex-wrap: wrap;
                    gap: 0.6rem;
                }
            }
            @media (max-width: 768px) {
                .block-container {
                    padding-left: 0.85rem;
                    padding-right: 0.85rem;
                }
                .cp-header {
                    padding: 0.9rem 1rem;
                }
                .cp-header h1 {
                    font-size: 1.15rem;
                }
                .cp-header p {
                    font-size: 0.8rem;
                }
                .cp-kpi-grid {
                    grid-template-columns: repeat(2, 1fr);
                    gap: 0.5rem;
                }
                .cp-kpi-value {
                    font-size: 1.18rem;
                }
                div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {
                    min-width: 100% !important;
                    flex: 1 1 100% !important;
                }
            }
            @media (max-width: 420px) {
                .cp-kpi-grid {
                    grid-template-columns: 1fr;
                }
            }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app_header(page_subtitle: str | None = None) -> None:
    """Render the CivicPulse enterprise header banner."""
    sub = "Kshipra Jal Seva Limited | Ujjain"
    if page_subtitle:
        sub = f"{sub} — {page_subtitle}"
    st.markdown(
        f"""
        <div class="cp-header">
            <h1>CivicPulse – Water &amp; Sewer Service Analytics</h1>
            <p>{html.escape(sub)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_cards(cards: list[dict[str, Any]]) -> None:
    """Render a responsive grid of KPI cards with HTML escaping."""
    blocks: list[str] = ['<div class="cp-kpi-grid">']
    for card in cards:
        tone = str(card.get("tone", "")).strip()
        cls = f"cp-kpi-card {tone}".strip()
        label = html.escape(str(card.get("label", "")))
        value = html.escape(str(card.get("value", "")))
        sub = html.escape(str(card.get("sub", "")))
        sub_html = f'<div class="cp-kpi-sub">{sub}</div>' if sub else ""
        blocks.append(
            f'<div class="{cls}">'
            f'<div class="cp-kpi-label">{label}</div>'
            f'<div class="cp-kpi-value">{value}</div>'
            f"{sub_html}"
            f"</div>"
        )
    blocks.append("</div>")
    st.markdown("".join(blocks), unsafe_allow_html=True)


def render_info_banner(message: str, warning: bool = False) -> None:
    """Render a clean blue info or amber provisional notice banner."""
    cls = "cp-banner-warn" if warning else "cp-banner"
    st.markdown(
        f'<div class="{cls}">{html.escape(message)}</div>',
        unsafe_allow_html=True,
    )


def apply_blue_theme(
    fig: go.Figure,
    title: str = "",
    height: int = 360,
    show_legend: bool = True,
) -> go.Figure:
    """Apply consistent blue/white enterprise styling and disable Plotly animations."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=PRIMARY_NAVY), x=0.01),
        autosize=True,
        height=height,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(color=SLATE_TEXT, size=12),
        margin=dict(l=40, r=20, t=48 if title else 24, b=40),
        showlegend=show_legend,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
            title_text="",
        ),
        transition_duration=0,
    )
    fig.update_xaxes(showgrid=False, linecolor="#CBD5E1", tickfont=dict(color=MUTED_TEXT))
    fig.update_yaxes(gridcolor="#E2E8F0", linecolor="#CBD5E1", tickfont=dict(color=MUTED_TEXT))
    return fig
