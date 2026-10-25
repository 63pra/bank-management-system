"""Visual theme for the Streamlit front end.

Presentation only: CSS injected once per run, plus a few small HTML helpers
(page banner, stat cards, user card). No business logic lives here, and every
piece of user-supplied text that reaches raw HTML goes through html.escape.
"""

from __future__ import annotations

import html

import streamlit as st

# Accent gradients used for cards and banners (start, end).
ACCENTS = [
    ("#4f46e5", "#7c3aed"),   # indigo -> violet
    ("#0ea5e9", "#2563eb"),   # sky -> blue
    ("#10b981", "#059669"),   # emerald
    ("#f59e0b", "#ea580c"),   # amber -> orange
    ("#ec4899", "#db2777"),   # pink
    ("#14b8a6", "#0891b2"),   # teal -> cyan
]

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stApp, button, input, textarea, select {
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif !important;
}

/* ---------- canvas ---------- */
.stApp {
  background:
    radial-gradient(1200px 500px at 100% -10%, rgba(124,58,237,.10), transparent 60%),
    radial-gradient(900px 420px at -10% 0%, rgba(14,165,233,.10), transparent 60%),
    #f6f7fb;
}
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1350px; }
.stAppDeployButton, [data-testid="stAppDeployButton"], #MainMenu,
[data-testid="stDecoration"] { display: none !important; }
header[data-testid="stHeader"] { background: transparent; }

/* ---------- sidebar ---------- */
section[data-testid="stSidebar"] > div:first-child {
  background: linear-gradient(180deg, #1e1b4b 0%, #312e81 45%, #4c1d95 100%);
}
section[data-testid="stSidebar"] * { color: #e0e7ff; }
section[data-testid="stSidebar"] hr { border-color: rgba(255,255,255,.15); }
section[data-testid="stSidebar"] [role="radiogroup"] { gap: 4px; }
section[data-testid="stSidebar"] [role="radiogroup"] label {
  padding: 10px 14px; border-radius: 12px; margin: 0;
  transition: background .15s ease, transform .15s ease; width: 100%;
}
section[data-testid="stSidebar"] [role="radiogroup"] label:hover {
  background: rgba(255,255,255,.10); transform: translateX(3px);
}
section[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
  background: linear-gradient(90deg, rgba(255,255,255,.22), rgba(255,255,255,.08));
  box-shadow: inset 3px 0 0 #a5b4fc;
}
section[data-testid="stSidebar"] [role="radiogroup"] label *:has(~ [data-testid="stMarkdownContainer"]) {
  display: none !important;
}
section[data-testid="stSidebar"] .stElementContainer:has(.stRadio),
section[data-testid="stSidebar"] .element-container:has(.stRadio),
section[data-testid="stSidebar"] .stRadio, section[data-testid="stSidebar"] .stRadio div,
section[data-testid="stSidebar"] [role="radiogroup"] { width: 100% !important; }
section[data-testid="stSidebar"] [role="radiogroup"] label[data-selected="true"] {
  background: linear-gradient(90deg, rgba(255,255,255,.22), rgba(255,255,255,.08));
  box-shadow: inset 3px 0 0 #a5b4fc;
}
section[data-testid="stSidebar"] [role="radiogroup"] label p { font-size: .98rem; font-weight: 500; }
section[data-testid="stSidebar"] .stButton button {
  background: rgba(255,255,255,.10); border: 1px solid rgba(255,255,255,.25);
  color: #fff; border-radius: 12px;
}
section[data-testid="stSidebar"] .stButton button:hover {
  background: rgba(248,113,113,.25); border-color: #fca5a5;
}
.bms-brand { display:flex; align-items:center; gap:10px; margin: 4px 0 14px; }
.bms-brand .logo {
  width:42px; height:42px; border-radius:12px; display:grid; place-items:center;
  font-size:22px; background: linear-gradient(135deg,#818cf8,#c084fc);
  box-shadow: 0 6px 18px rgba(0,0,0,.25);
}
.bms-brand .name { font-weight:800; font-size:1.15rem; color:#fff; letter-spacing:.2px; }
.bms-brand .tag { font-size:.72rem; color:#c7d2fe; }
.bms-user {
  display:flex; align-items:center; gap:12px; padding:12px;
  border-radius:14px; background: rgba(255,255,255,.08);
  border:1px solid rgba(255,255,255,.12);
}
.bms-user .avatar {
  width:44px; height:44px; border-radius:50%; display:grid; place-items:center;
  font-weight:700; color:#fff; background: linear-gradient(135deg,#f472b6,#fb923c);
  flex-shrink:0;
}
.bms-user .who { font-weight:600; color:#fff; line-height:1.2; }
.bms-user .where { font-size:.78rem; color:#c7d2fe; }
.bms-role {
  display:inline-block; margin-top:4px; padding:2px 9px; border-radius:999px;
  font-size:.68rem; font-weight:700; letter-spacing:.6px; color:#1e1b4b !important;
}
.bms-side-note { font-size:.76rem; color:#c7d2fe; line-height:1.5; opacity:.85; }

/* ---------- page banner ---------- */
.bms-banner {
  position:relative; overflow:hidden; border-radius:20px; padding:24px 28px;
  margin-bottom:22px; color:#fff;
  box-shadow: 0 14px 34px -14px rgba(79,70,229,.55);
}
.bms-banner::after {
  content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px;
  border-radius:50%; background: rgba(255,255,255,.12);
}
.bms-banner::before {
  content:""; position:absolute; right:90px; bottom:-90px; width:180px; height:180px;
  border-radius:50%; background: rgba(255,255,255,.08);
}
.bms-banner .icon { font-size:2rem; margin-right:12px; }
.bms-banner h1 {
  display:flex; align-items:center; margin:0; padding:0; color:#fff !important;
  font-size:1.75rem; font-weight:800;
}
.bms-banner p { margin:6px 0 0; color:rgba(255,255,255,.88); font-size:.95rem; }

/* ---------- section headings (#### in markdown) ---------- */
.block-container h4 {
  font-weight:700; color:#1e1b4b; padding-left:12px; margin-top:8px;
  border-left:4px solid; border-image: linear-gradient(180deg,#6366f1,#ec4899) 1;
}

/* ---------- stat cards ---------- */
.bms-card {
  position:relative; overflow:hidden; border-radius:18px; padding:18px 20px;
  color:#fff; min-height:118px; margin-bottom:14px;
  box-shadow: 0 10px 26px -12px rgba(15,23,42,.45);
  transition: transform .18s ease, box-shadow .18s ease;
}
.bms-card:hover { transform: translateY(-3px); box-shadow: 0 16px 32px -12px rgba(15,23,42,.5); }
.bms-card::after {
  content:""; position:absolute; right:-28px; bottom:-28px; width:110px; height:110px;
  border-radius:50%; background: rgba(255,255,255,.14);
}
.bms-card .label { font-size:.78rem; font-weight:600; letter-spacing:.7px;
  text-transform:uppercase; opacity:.9; }
.bms-card .value { font-size:1.75rem; font-weight:800; margin-top:6px; line-height:1.1; }
.bms-card .cap { font-size:.8rem; opacity:.88; margin-top:6px; }

/* ---------- widgets ---------- */
.stTabs [data-baseweb="tab-list"] {
  gap:6px; background:#fff; padding:6px; border-radius:14px;
  box-shadow: 0 2px 10px rgba(15,23,42,.06);
}
.stTabs [data-baseweb="tab"] { border-radius:10px; padding:8px 18px; font-weight:600; }
.stTabs [aria-selected="true"] {
  background: linear-gradient(135deg,#6366f1,#8b5cf6); color:#fff !important;
}
.stTabs [aria-selected="true"] p { color:#fff !important; }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display:none; }

.stButton button, .stFormSubmitButton button, .stDownloadButton button {
  border-radius:12px; font-weight:600; transition: all .15s ease;
}
button[kind="primary"], button[data-testid="stBaseButton-primary"],
button[kind="primaryFormSubmit"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg,#6366f1,#8b5cf6) !important; border:none !important;
  color:#fff !important; box-shadow: 0 8px 18px -8px rgba(99,102,241,.8);
}
button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover,
button[kind="primaryFormSubmit"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover {
  transform: translateY(-1px); filter: brightness(1.07);
}

[data-testid="stForm"] {
  background:#fff; border:1px solid #e8e8f3; border-radius:18px; padding:22px;
  box-shadow: 0 10px 30px -18px rgba(30,27,75,.35);
}
.stTextInput input, .stNumberInput input, .stTextArea textarea,
[data-baseweb="select"] > div {
  border-radius:10px !important;
}
[data-testid="stDataFrame"], [data-testid="stTable"] {
  background:#fff; border-radius:14px; padding:4px;
  box-shadow: 0 4px 18px -10px rgba(15,23,42,.25);
}
[data-testid="stExpander"] {
  background:#fff; border-radius:14px; border:1px solid #e8e8f3;
}
[data-testid="stMetric"] {
  background:#fff; border-radius:16px; padding:14px 16px;
  box-shadow: 0 4px 18px -10px rgba(15,23,42,.25); border-left:5px solid #6366f1;
}
[data-testid="stAlert"] { border-radius:14px; }
[data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"] {
  background:#fff; border-radius:16px; padding:12px;
  box-shadow: 0 4px 18px -10px rgba(15,23,42,.25);
}

/* ---------- login ---------- */
.bms-hero {
  border-radius:24px; padding:38px 34px; color:#fff; min-height:470px;
  background:
    radial-gradient(400px 260px at 110% 110%, rgba(236,72,153,.55), transparent 60%),
    radial-gradient(380px 240px at -10% -10%, rgba(14,165,233,.55), transparent 60%),
    linear-gradient(135deg,#312e81 0%,#4f46e5 50%,#7c3aed 100%);
  box-shadow: 0 24px 50px -20px rgba(79,70,229,.6);
}
.bms-hero .logo {
  width:58px; height:58px; border-radius:16px; display:grid; place-items:center;
  font-size:30px; background: rgba(255,255,255,.18); margin-bottom:18px;
}
.bms-hero h1 { color:#fff !important; font-size:2.1rem; font-weight:800; margin:0; line-height:1.15; }
.bms-hero .sub { color:#e0e7ff; margin:10px 0 26px; font-size:1rem; }
.bms-feature { display:flex; gap:12px; align-items:flex-start; margin:14px 0; }
.bms-feature .dot {
  width:34px; height:34px; border-radius:10px; display:grid; place-items:center;
  background: rgba(255,255,255,.16); flex-shrink:0; font-size:17px;
}
.bms-feature b { display:block; color:#fff; }
.bms-feature span { color:#c7d2fe; font-size:.86rem; }
.bms-login-title { font-size:1.6rem; font-weight:800; color:#1e1b4b; margin:6px 0 2px; }
.bms-login-sub { color:#6b7280; margin-bottom:14px; }
.bms-demo-label { font-size:.8rem; font-weight:700; letter-spacing:.6px; color:#6b7280;
  text-transform:uppercase; margin:18px 0 8px; }
</style>
"""

ROLE_COLORS = {"ADMIN": "#fca5a5", "MANAGER": "#fde68a", "TELLER": "#a7f3d0"}


def apply() -> None:
    """Inject the global stylesheet. Cheap; safe to call on every rerun."""
    st.session_state["_bms_accent"] = 0
    st.markdown(_CSS, unsafe_allow_html=True)


def _gradient(index: int) -> str:
    start, end = ACCENTS[index % len(ACCENTS)]
    return f"linear-gradient(135deg, {start} 0%, {end} 100%)"


def page_header(title: str, subtitle: str = "", icon: str = "", accent: int = 0) -> None:
    sub = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    ico = f'<span class="icon">{icon}</span>' if icon else ""
    st.markdown(
        f'<div class="bms-banner" style="background:{_gradient(accent)}">'
        f"<h1>{ico}{html.escape(title)}</h1>{sub}</div>",
        unsafe_allow_html=True,
    )


def stat_card(label: str, value: str, caption: str | None, accent: int) -> None:
    cap = f'<div class="cap">{html.escape(caption)}</div>' if caption else ""
    st.markdown(
        f'<div class="bms-card" style="background:{_gradient(accent)}">'
        f'<div class="label">{html.escape(str(label))}</div>'
        f'<div class="value">{html.escape(str(value))}</div>{cap}</div>',
        unsafe_allow_html=True,
    )


def sidebar_brand() -> None:
    st.markdown(
        '<div class="bms-brand"><div class="logo">🏦</div>'
        '<div><div class="name">BMS Bank</div>'
        '<div class="tag">Core banking console</div></div></div>',
        unsafe_allow_html=True,
    )


def user_card(user: dict) -> None:
    name = str(user.get("full_name") or "")
    initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
    role = str(user.get("role") or "")
    colour = ROLE_COLORS.get(role, "#c7d2fe")
    st.markdown(
        '<div class="bms-user">'
        f'<div class="avatar">{html.escape(initials)}</div>'
        f'<div><div class="who">{html.escape(name)}</div>'
        f'<div class="where">{html.escape(str(user.get("branch_name") or ""))}</div>'
        f'<span class="bms-role" style="background:{colour}">{html.escape(role)}</span>'
        "</div></div>",
        unsafe_allow_html=True,
    )
