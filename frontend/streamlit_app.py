"""Northstar Goods support desk.

The page talks only to the API. It never decides that a refund or cancellation
succeeded; it shows the outcome returned after the backend confirms it.
"""

import html
import os
import time
from datetime import datetime

import httpx
import streamlit as st
import streamlit.components.v1 as components

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

STATUS_LABELS = {
    "placed": "Placed",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
    "refund_requested": "Refund requested",
    "refunded": "Refunded",
}

OUTCOME_LABELS = {
    "awaiting_approval": "Waiting for approval",
    "completed": "Completed",
    "rejected": "Declined",
    "ineligible": "Not eligible",
    "ungrounded": "Policy not verified",
    "clarification": "Needs a detail",
    "unauthorized": "Not on this account",
    "not_found": "Order not found",
    "failed": "Could not finish",
    "step_limit": "Stopped at the step limit",
}

SUGGESTIONS = (
    ("Track a shipment", "What is the status of ORD-1003?"),
    ("Cancel an order", "Cancel order ORD-1002"),
    ("Ask for a refund", "I want a refund for ORD-1004"),
    ("Check the policy", "How long do I have to request a refund?"),
)

ROLE_HOME = {"customer": "Overview", "support_agent": "Overview", "admin": "Overview"}
ROLE_LABELS = {"customer": "Customer", "support_agent": "Support agent", "admin": "Administrator"}
NAV_BY_ROLE = {
    "customer": [
        ("Overview", "Overview"),
        ("Chat", "Chat Support"),
        ("Orders", "My Orders"),
        ("Tickets", "My Tickets"),
        ("History", "Conversation History"),
        ("Profile", "My Profile"),
    ],
    "support_agent": [
        ("Overview", "Overview"),
        ("Assigned", "Assigned Tickets"),
        ("Conversations", "Customer Conversations"),
        ("Escalations", "Escalated Issues"),
        ("Activity", "AI Agent Activity"),
        ("Profile", "My Profile"),
    ],
    "admin": [
        ("Overview", "Overview"),
        ("Users", "User Management"),
        ("Customers", "Customer Management"),
        ("Agents", "Support Agents"),
        ("Tickets", "Ticket Management"),
        ("Policies", "Policy Management"),
        ("Monitoring", "AI Agent Monitoring"),
        ("Logs", "Execution Logs"),
        ("Analytics", "Analytics"),
        ("Settings", "System Settings"),
    ],
}

AGENT_LABELS = {
    "supervisor": "Supervisor",
    "order": "Order agent",
    "policy": "Policy agent",
    "refund": "Refund agent",
    "response": "Response",
    "approval": "Approval",
    "ticket": "Ticket",
    "execute": "Execution",
}

st.set_page_config(page_title="Customer Support", page_icon="N", layout="wide", initial_sidebar_state="expanded")
st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
      html, body, [class*="css"] { font-family: Inter, "Segoe UI", sans-serif; }
      h1, h2, h3, [data-testid="stHeading"] {
        font-family: Inter, "Segoe UI", sans-serif !important;
        color: #1b2430;
        font-weight: 700;
        letter-spacing: -0.03em;
      }
      .stApp { background: #f4f0e8; color: #2c2824; }
      .block-container { padding-top: 4.25rem; padding-bottom: 2rem; max-width: 1180px; }
      header[data-testid="stHeader"] { background: #f4f0e8; height: 3.25rem; }
      .stApp:has(.desk) header[data-testid="stHeader"] { height: 0; min-height: 0; overflow: visible; background: transparent; }
      #MainMenu, footer, [data-testid="stDecoration"] { display: none; }
      section[data-testid="stSidebar"] {
        background: #efeae2;
        border-right: 1px solid #e3dcd0;
        position: sticky;
        top: 0;
        align-self: flex-start;
        height: 100vh;
        max-height: 100vh;
        overflow: hidden;
        z-index: 30;
      }
      @media (min-width: 960px) {
        section[data-testid="stSidebar"]:has(.brand) {
          width: 280px !important;
          min-width: 280px !important;
          max-width: 280px !important;
          transform: none !important;
          margin-left: 0 !important;
        }
      }
      .stApp:has(.desk) { height: 100vh; overflow: hidden; }
      .stApp:has(.desk) [data-testid="stMain"] { height: 100vh; overflow: hidden; }
      .stApp:has(.desk) .block-container {
        display: flex !important;
        flex-direction: column !important;
        height: calc(100vh - 0.4rem) !important;
        max-width: none;
        overflow: hidden;
        padding-top: 0.55rem;
        padding-bottom: 0.35rem;
      }
      .stApp:has(.desk) .block-container > div {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        height: 100% !important;
        display: flex !important;
        flex-direction: column !important;
      }
      [data-testid="stHorizontalBlock"]:has(.banner) {
        flex: 1 1 auto !important;
        height: 100% !important;
        min-height: 0 !important;
        align-items: stretch !important;
      }
      [data-testid="stMain"]:has(.login-mark) .block-container {
        max-width: 440px;
        margin-left: auto !important;
        margin-right: auto !important;
        padding-top: 8vh;
      }
      .login-hero { text-align: center; margin: 0 0 1rem; }
      .login-hero .logo { width: 72px; height: 72px; border-radius: 22px; margin: 0 auto 0.85rem; }
      .login-hero h1 { margin: 0; font-size: 1.75rem; color: #2c2824; }
      .login-hero .brand-sub { font-size: 1rem; }
      .login-hero .brand-tag { margin-top: 0.3rem; }
      [data-testid="stSidebarHeader"] {
        height: 0 !important;
        min-height: 0 !important;
        padding: 0 !important;
        margin: 0 !important;
        overflow: visible !important;
      }
      [data-testid="stLogoSpacer"] { display: none !important; }
      [data-testid="stSidebarCollapseButton"] {
        position: absolute !important;
        top: 0.7rem !important;
        right: 0.35rem !important;
        z-index: 6;
      }
      [data-testid="stSidebarContent"] {
        height: 100vh !important;
        max-height: 100vh !important;
        overflow: hidden !important;
        display: flex !important;
        flex-direction: column !important;
        box-sizing: border-box !important;
        padding: 0.55rem 0.75rem 0.7rem !important;
      }
      [data-testid="stSidebarUserContent"] { padding: 0 !important; }
      [data-testid="stSidebarUserContent"],
      [data-testid="stSidebarUserContent"] > div,
      [data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        height: 100% !important;
        display: flex !important;
        flex-direction: column !important;
        overflow: hidden !important;
        gap: 0.05rem;
        justify-content: flex-start;
      }
      [data-testid="stSidebar"] [data-testid="stElementContainer"],
      [data-testid="stSidebar"] [data-testid="stLayoutWrapper"],
      [data-testid="stSidebar"] .stButton { width: 100% !important; }
      [data-testid="stSidebar"] [data-testid="stElementContainer"] {
        flex: 0 0 auto;
        margin-bottom: 0 !important;
      }
      [data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(.st-key-recent),
      [data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.st-key-recent) {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        overflow: hidden !important;
      }
      [data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(.customer-card),
      [data-testid="stSidebar"] [data-testid="stLayoutWrapper"]:has(.powered),
      [data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.customer-card),
      [data-testid="stSidebar"] [data-testid="stElementContainer"]:has(.powered) {
        flex: 0 0 auto !important;
        min-height: 0 !important;
        margin-top: 0 !important;
      }
      [data-testid="stSidebar"] .st-key-recent {
        height: 100% !important;
        max-height: 100% !important;
        min-height: 0 !important;
        overflow-x: hidden !important;
        overflow-y: auto !important;
        background: transparent !important;
        border: none !important;
      }
      [data-testid="stSidebar"] [data-testid="stMarkdown"],
      [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] { margin-bottom: 0 !important; }
      [data-testid="stSidebar"] .stButton > button {
        width: 100% !important;
        justify-content: flex-start;
        text-align: left;
        background: transparent !important;
        color: #3d4a57 !important;
        border: none !important;
        border-radius: 12px;
        min-height: 2.2rem;
        height: 2.2rem;
        padding: 0.3rem 0.7rem;
        font-weight: 550;
        box-shadow: none;
        overflow: hidden;
        transition: background 0.15s ease;
      }
      [data-testid="stSidebar"] .stButton > button > div {
        justify-content: flex-start !important;
        width: 100% !important;
      }
      [data-testid="stSidebar"] .stButton > button p {
        color: #3d4a57 !important;
        font-size: 0.9rem;
        font-weight: 550;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
        line-height: 1.3;
        width: 100% !important;
        text-align: left !important;
      }
      [data-testid="stSidebar"] .stButton > button:hover { background: #f4faf7 !important; }
      [data-testid="stSidebar"] .stButton > button:focus { box-shadow: none; outline: none; }
      [data-testid="stSidebar"] .stButton > button[kind="primary"],
      [data-testid="stSidebar"] .stButton > button[kind="primary"]:hover,
      [data-testid="stSidebar"] .stButton > button[kind="primary"]:focus {
        background: #e5f6ec !important;
      }
      [data-testid="stSidebar"] .stButton > button[kind="primary"] p { color: #12824e !important; font-weight: 650; }

      .brand { display: flex; gap: 0.7rem; align-items: center; padding: 0.15rem 0.35rem 0.65rem; }
      [data-testid="stSidebar"] .brand p,
      [data-testid="stSidebar"] .customer-card p { margin: 0 !important; }
      .logo {
        width: 42px; height: 42px; border-radius: 14px; flex: none;
        background: #e4efe8; color: #3f6f5e; display: grid; place-items: center;
      }
      .brand-title { margin: 0; font-size: 0.98rem; font-weight: 700; color: #1b2430; line-height: 1.2; }
      .brand-sub { margin: 0 !important; font-size: 0.82rem; color: #5d6b78; font-weight: 500; white-space: nowrap; }
      .brand-tag { margin: 0.12rem 0 0 !important; font-size: 0.72rem; color: #8b98a5; line-height: 1.3; }
      .side-label {
        margin: 0.65rem 0.7rem 0.1rem;
        font-size: 0.68rem;
        font-weight: 650;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: #8b98a5;
      }
      .customer-card {
        display: flex; gap: 0.65rem; align-items: center;
        margin: 0 0.15rem; padding: 0.7rem 0.45rem 0.2rem;
        border-top: 1px solid #e0d8cc;
        min-width: 0;
      }
      .customer-card .who { min-width: 0; }
      .avatar, .avatar.bot {
        width: 36px; height: 36px; border-radius: 999px; flex: none;
        display: grid; place-items: center; font-size: 0.75rem; font-weight: 700;
        background: #dff5e8; color: #12824e;
      }
      .who-name { margin: 0; font-weight: 650; font-size: 0.92rem; color: #1b2430; }
      .who-role { margin: 0.05rem 0 0 !important; font-size: 0.72rem; color: #5d6b78; }
      .who-mail {
        margin: 0.08rem 0 0 !important; font-size: 0.72rem; color: #8b98a5; line-height: 1.35;
        overflow-wrap: break-word; word-break: normal; hyphens: none;
      }
      .profile-card {
        max-width: 420px; margin-top: 0.4rem; padding: 1.1rem 1.2rem;
        background: #ffffff; border: 1px solid #e4ddd2; border-radius: 16px;
      }
      .profile-card h3 { margin: 0 0 0.8rem; }
      .profile-card p { margin: 0.2rem 0; color: #263238; }
      .profile-card .profile-mail { color: #5d6b78; word-break: break-all; }
      .profile-card .profile-note { color: #5d6b78; }
      .powered {
        margin: 0.35rem 0.15rem 0; padding: 0.65rem 0.75rem; border-radius: 14px;
        background: #f3fbf6; color: #5d6b78; font-size: 0.75rem; line-height: 1.35;
      }
      .powered strong { display: block; color: #1b2430; font-size: 0.82rem; }

      [data-testid="stColumn"]:has(.banner) {
        background: #faf7f2;
        border: 1px solid #e4ddd2;
        border-radius: 22px;
        padding: 0.1rem 0.85rem 0.2rem;
        min-width: 0 !important;
        align-self: stretch !important;
        min-height: 0 !important;
        max-height: none !important;
        overflow: hidden;
        display: flex !important;
        flex-direction: column !important;
        box-sizing: border-box !important;
      }
      [data-testid="stColumn"]:has(.banner) > div[data-testid="stVerticalBlock"] {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        height: 100% !important;
        max-height: 100% !important;
        display: flex !important;
        flex-direction: column !important;
      }
      [data-testid="stColumn"]:has(.banner) [data-testid="stVerticalBlockBorderWrapper"],
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"] {
        width: 100%;
      }
      [data-testid="stColumn"]:has(.banner) [data-testid="stLayoutWrapper"]:has(.thread),
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.thread) {
        flex: 1 1 0 !important;
        min-height: 0 !important;
        max-height: none !important;
        overflow: visible !important;
        display: flex !important;
        flex-direction: column !important;
      }
      [data-testid="stColumn"]:has(.banner) [data-testid="stLayoutWrapper"]:has(.thread) > div,
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.thread) > div,
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.thread) [data-testid="stMarkdownContainer"] {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        height: auto !important;
        max-height: none !important;
        display: block !important;
        overflow: visible !important;
      }
      [data-testid="stColumn"]:has(.banner) [data-testid="stLayoutWrapper"]:has(.banner),
      [data-testid="stColumn"]:has(.banner) [data-testid="stLayoutWrapper"]:has(.stForm),
      [data-testid="stColumn"]:has(.banner) [data-testid="stLayoutWrapper"]:has(.composer-mark),
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.banner),
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.stForm),
      [data-testid="stColumn"]:has(.banner) [data-testid="stElementContainer"]:has(.composer-mark) {
        flex: 0 0 auto !important;
      }
      [data-testid="stColumn"]:has(.rail) {
        align-self: flex-start;
        min-width: 280px;
        max-height: calc(100vh - 1.4rem);
        overflow-y: auto;
      }
      .thread {
        width: 100% !important;
        min-height: 220px !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        padding: 0.35rem 0.3rem 3rem;
        scroll-behavior: smooth;
        box-sizing: border-box;
        -webkit-overflow-scrolling: touch;
      }
      .thread-end { height: 1.75rem; width: 100%; pointer-events: none; }
      .banner {
        display: flex; gap: 0.75rem; align-items: center;
        margin: 0.35rem 0 0.45rem; padding: 0.7rem 0.9rem; border-radius: 16px;
        background: linear-gradient(90deg, #e4efe8 0%, #f6f1e8 78%);
      }
      .banner h2 { margin: 0; font-size: 1.25rem; }
      .banner p { margin: 0.15rem 0 0; color: #5d6b78; font-size: 0.86rem; }
      .online { display: flex; align-items: center; gap: 0.4rem; justify-content: flex-end; color: #5d6b78; font-size: 0.82rem; margin: 0 0.2rem 0.45rem; }
      .dot { width: 8px; height: 8px; border-radius: 99px; background: #22a35a; display: inline-block; }

      .msg {
        display: flex; gap: 0.55rem; align-items: flex-end; margin: 0.45rem 0;
        flex: none; height: auto; max-height: none; overflow: visible;
      }
      .msg.user { justify-content: flex-end; }
      .bubble {
        max-width: min(78%, 520px); padding: 0.85rem 0.95rem 1.15rem; border-radius: 16px;
        background: #f3eee6; color: #2c2824; font-size: 0.92rem; line-height: 1.5;
        height: auto; max-height: none;
        overflow: visible; overflow-wrap: anywhere;
      }
      .msg.user .bubble { background: #e3eee6; border-radius: 16px 16px 6px 16px; }
      .msg.assistant .bubble { background: #f3eee6; border-radius: 16px 16px 16px 6px; }
      .stamp { margin: 0.15rem 2.6rem 1.1rem; color: #9aa6b2; font-size: 0.72rem; }
      .stamp.user { text-align: right; }

      .panel-title { display: flex; align-items: center; gap: 0.45rem; margin: 0 0 0.75rem; font-weight: 700; color: #1b2430; }
      .row { display: flex; justify-content: space-between; gap: 0.8rem; padding: 0.42rem 0; font-size: 0.9rem; }
      .row span { color: #7d8b98; }
      .row strong { color: #1b2430; font-weight: 600; text-align: right; }
      .pill {
        display: inline-flex; align-items: center; border-radius: 999px;
        padding: 0.12rem 0.5rem; font-size: 0.75rem; font-weight: 650;
        background: #e8f6ee; color: #12824e;
      }
      .pill.wait { background: #fff4e4; color: #b86e12; }
      .pill.stop { background: #fdecec; color: #b42318; }
      .trace-item { display: flex; gap: 0.65rem; padding: 0.35rem 0; }
      .tick {
        width: 18px; height: 18px; border-radius: 99px; flex: none; margin-top: 0.1rem;
        background: #e5f6ec; color: #14915a; display: grid; place-items: center; font-size: 0.72rem;
      }
      .tick.wait { background: #fff4e4; color: #b86e12; }
      .tick.stop { background: #fdecec; color: #b42318; }
      .trace-item strong { display: block; font-size: 0.88rem; color: #1b2430; }
      .trace-item p { margin: 0.05rem 0 0; color: #7d8b98; font-size: 0.78rem; line-height: 1.35; }

      [data-testid="stMain"] .stButton > button {
        background: #faf7f2; color: #2c2824; border: 1px solid #e0d8cc;
        border-radius: 12px; min-height: 2.7rem; font-weight: 600;
        transition: background 0.15s ease, border-color 0.15s ease;
      }
      [data-testid="stMain"] .stButton > button p { color: #1b2430; font-weight: 600; }
      [data-testid="stMain"] .stButton > button:hover { background: #f4fbf7; border-color: #b7e0c8; }
      [data-testid="stMain"] .stButton > button[kind="primary"],
      [data-testid="stMain"] .stButton > button[kind="primary"]:hover {
        background: #3f6f5e; border-color: #3f6f5e;
      }
      [data-testid="stMain"] .stButton > button[kind="primary"] p { color: #ffffff; }
      [data-testid="stVerticalBlockBorderWrapper"] {
        background: #faf7f2; border: 1px solid #e4ddd2 !important; border-radius: 18px !important;
      }
      [data-testid="stMetric"] {
        background: #faf7f2; border: 1px solid #e4ddd2; border-radius: 16px; padding: 0.7rem 0.85rem 0.2rem;
      }
      [data-testid="stForm"] { border: none; padding: 0; margin: 0.15rem 0 0; }
      [data-testid="stColumn"]:has(.banner) .stButton > button { min-height: 2.35rem; }
      .composer-mark { height: 0; margin: 0; padding: 0; overflow: hidden; }
      [data-baseweb="input"] > div, [data-baseweb="select"] > div {
        background: #faf7f2 !important; border-color: #e0d8cc !important; border-radius: 12px !important;
      }
      [data-baseweb="input"] input { color: #2c2824 !important; background: transparent !important; }
      @media (max-width: 760px) {
        section[data-testid="stSidebar"] { overflow-y: auto; }
        [data-testid="stSidebarContent"],
        [data-testid="stSidebarUserContent"],
        [data-testid="stSidebarUserContent"] > div { height: auto !important; overflow: visible !important; }
        .stApp:has(.desk) { height: auto; overflow: auto; }
        .stApp:has(.desk) [data-testid="stMain"],
        .stApp:has(.desk) .block-container { height: auto; overflow: visible; }
        [data-testid="stColumn"]:has(.banner),
        [data-testid="stColumn"]:has(.rail) { height: auto; max-height: none; min-width: 100% !important; overflow: visible; }
        .thread { max-height: none !important; height: auto !important; min-height: 220px !important; }
        .bubble { max-width: 100%; }
      }
    </style>
    """,
    unsafe_allow_html=True,
)

LOGO = (
    '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<rect x="4" y="7" width="16" height="12" rx="4" stroke="#3f6f5e" stroke-width="1.8"/>'
    '<circle cx="9" cy="13" r="1.2" fill="#3f6f5e"/>'
    '<circle cx="15" cy="13" r="1.2" fill="#3f6f5e"/>'
    '<path d="M12 3v3" stroke="#3f6f5e" stroke-width="1.8" stroke-linecap="round"/>'
    "</svg>"
)


def request(method: str, path: str, token: str | None = None, payload: dict | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with httpx.Client(timeout=60) as client:
            response = client.request(method, f"{API_BASE_URL}{path}", headers=headers, json=payload)
    except httpx.HTTPError as exc:
        return None, f"The API at {API_BASE_URL} is not reachable ({exc.__class__.__name__})."
    if response.status_code >= 400:
        detail = response.json().get("detail") if response.headers.get("content-type", "").startswith("application/json") else response.text
        return None, detail or f"Request failed ({response.status_code})."
    return response.json(), None


def status_label(status: str | None) -> str:
    if not status:
        return "Unknown"
    return STATUS_LABELS.get(status, status.replace("_", " ").capitalize())


def pill_class(status: str | None) -> str:
    if status in {"cancelled"}:
        return "pill stop"
    if status in {"placed", "refund_requested"}:
        return "pill wait"
    return "pill"


def outcome_label(outcome: str | None) -> str:
    if not outcome:
        return ""
    return OUTCOME_LABELS.get(outcome, outcome.replace("_", " ").capitalize())


def initials(name: str | None) -> str:
    parts = [part for part in (name or "").split() if part]
    if not parts:
        return "C"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def clock(value: str | None) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return moment.astimezone().strftime("%I:%M %p").lstrip("0")


def pretty_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    return moment.astimezone().strftime("%b %d, %Y")


def text_html(value: str | None) -> str:
    return html.escape(value or "").replace("\n", "<br>")


def short_title(title: str | None) -> str:
    text = (title or "Conversation").strip()
    return text if len(text) <= 34 else f"{text[:33]}…"


def mail_lines(email: str | None) -> str:
    safe = html.escape(email or "")
    if "@" not in safe:
        return safe
    local, domain = safe.split("@", 1)
    return f"{local}@<br>{domain}"


def login_screen() -> None:
    st.markdown('<div class="login-mark"></div>', unsafe_allow_html=True)
    st.markdown(
        f"""
        <div class="login-hero">
          <div class="logo">{LOGO}</div>
          <h1>Agentic AI</h1>
          <p class="brand-sub">Customer Support</p>
          <p class="brand-tag">Smart support. Real solutions.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    accounts, error = request("GET", "/api/auth/demo-accounts")
    if error and "not reachable" in error:
        waited = int(st.session_state.get("api_waits", 0))
        if waited < 15:
            st.session_state.api_waits = waited + 1
            st.markdown(
                '<p class="brand-tag">The workspace is starting. This page will continue on its own.</p>',
                unsafe_allow_html=True,
            )
            time.sleep(2)
            st.rerun()
    else:
        st.session_state.api_waits = 0
    if error:
        st.error(error)
        st.info("The workspace is still starting. Refresh this page in a moment.")
        return
    options = {item["email"]: item for item in accounts.get("accounts", [])}
    if not options:
        st.warning("No demo customers are seeded yet.")
        return
    with st.container(border=True):
        email = st.selectbox("Demo account", list(options))
        selected = options[email]
        role_name = ROLE_LABELS.get(selected.get("role"), "Customer")
        st.write(f"**{selected['full_name']}**")
        st.caption(role_name)
        password = st.text_input("Password", value=accounts.get("password_hint") or "", type="password")
        if st.button("Sign in", type="primary", use_container_width=True):
            body, login_error = request(
                "POST",
                "/api/auth/login",
                payload={"email": email, "password": password},
            )
            if login_error:
                st.error(login_error)
                return
            st.session_state.token = body["token"]
            st.session_state.customer = body["customer"]
            st.session_state.conversation_id = None
            st.session_state.messages = []
            st.session_state.latest = {}
            st.session_state.page = ROLE_HOME.get(body["customer"].get("role"), "Overview")
            st.rerun()
    st.caption("Each role opens its own workspace. The demo password is shared.")


def load_messages(conversation_id: str) -> None:
    body, error = request("GET", f"/api/conversations/{conversation_id}", token=st.session_state.token)
    if error:
        st.error(error)
        return
    st.session_state.messages = body.get("messages", [])
    st.session_state.conversation_id = conversation_id
    latest = st.session_state.get("latest") or {}
    if latest.get("conversation_id") != conversation_id:
        st.session_state.latest = {}


def start_new_conversation() -> None:
    st.session_state.conversation_id = None
    st.session_state.messages = []
    st.session_state.latest = {}
    st.session_state.page = "Chat"


def sidebar() -> str:
    customer = st.session_state.customer
    role = customer.get("role") or "customer"
    nav = NAV_BY_ROLE.get(role, NAV_BY_ROLE["customer"])
    allowed = {key for key, _label in nav}
    if role == "support_agent":
        allowed.add("Ticket")
    st.sidebar.markdown(
        f'<div class="brand"><div class="logo">{LOGO}</div><div>'
        f'<p class="brand-title">Agentic AI</p>'
        f'<p class="brand-sub">{html.escape(ROLE_LABELS.get(role, "Customer"))}</p>'
        f'<p class="brand-tag">Smart support.<br>Real solutions.</p></div></div>',
        unsafe_allow_html=True,
    )
    health, health_error = request("GET", "/health")
    st.session_state.api_online = health_error is None and (health or {}).get("database") == "ok"
    if health_error:
        st.sidebar.error("The API is not responding.")

    if st.session_state.get("page") not in allowed:
        st.session_state.page = ROLE_HOME.get(role, "Overview")
    for key, label in nav:
        active = st.session_state.page == key
        if st.sidebar.button(label, key=f"nav-{role}-{key}", type="primary" if active else "secondary"):
            st.session_state.page = key
            st.rerun()
    if role == "customer":
        if st.sidebar.button("New conversation"):
            start_new_conversation()
            st.session_state.page = "Chat"
            st.rerun()
        conversations, error = request("GET", "/api/conversations", token=st.session_state.token)
        if error:
            st.sidebar.error(error)
        else:
            items = conversations.get("conversations", [])
            if items:
                st.sidebar.html('<p class="side-label">Recent</p>')
                with st.sidebar.container(border=False, key="recent"):
                    for item in items[:6]:
                        if st.button(short_title(item.get("title")), key=f"conv-{item['id']}"):
                            load_messages(item["id"])
                            st.session_state.page = "Chat"
                            st.rerun()

    st.sidebar.html(
        f'<div class="customer-card"><div class="avatar">{html.escape(initials(customer.get("full_name")))}</div>'
        f'<div class="who"><p class="who-name">{html.escape(customer.get("full_name") or "Account")}</p>'
        f'<p class="who-role">{html.escape(ROLE_LABELS.get(role, "Customer"))}</p>'
        f'<p class="who-mail">{html.escape(customer.get("email") or "")}</p></div></div>'
    )
    if st.sidebar.button("Sign out", key="sign-out"):
        for key in ("token", "customer", "conversation_id", "messages", "latest", "page", "api_online"):
            st.session_state.pop(key, None)
        st.rerun()
    st.sidebar.html(
        '<div class="powered">Powered by<br><strong>Agentic AI</strong>Multi-agent support</div>'
    )
    return st.session_state.page


def render_messages() -> None:
    customer = st.session_state.customer
    mark = html.escape(initials(customer.get("full_name")))
    blocks = []
    for message in st.session_state.messages:
        role = "user" if message.get("role") == "user" else "assistant"
        stamp = clock(message.get("created_at"))
        avatar = f'<div class="avatar">{mark}</div>' if role == "user" else f'<div class="avatar bot">{LOGO}</div>'
        body = f'<div class="bubble">{text_html(message.get("content"))}</div>'
        inner = f"{body}{avatar}" if role == "user" else f"{avatar}{body}"
        when = f'<div class="stamp {role}">{stamp}</div>' if stamp else ""
        blocks.append(f'<div class="msg {role}">{inner}</div>{when}')
    st.markdown(
        f'<div class="thread">{"".join(blocks)}<div class="thread-end" id="thread-end"></div></div>',
        unsafe_allow_html=True,
    )
    components.html(
        """
        <script>
        const root = window.parent.document;
        const fitThread = () => {
          const thread = root.querySelector('.thread');
          if (!thread) return;
          const view = root.defaultView;
          if (view && view.innerWidth <= 760) {
            thread.style.height = 'auto';
            thread.style.maxHeight = 'none';
            return;
          }
          const column = thread.closest('[data-testid="stColumn"]');
          const row = column && column.closest('[data-testid="stHorizontalBlock"]');
          const banner = column && column.querySelector('.banner');
          const form = column && column.querySelector('[data-testid="stForm"]');
          const shell = thread.closest('[data-testid="stElementContainer"]');
          const block = root.querySelector('.block-container');
          if (!column || !banner || !form || !shell) return;
          const targetH = block
            ? Math.max(320, Math.floor(block.getBoundingClientRect().height - 12))
            : Math.max(320, Math.floor(view.innerHeight - 24));
          if (row) {
            row.style.setProperty('height', targetH + 'px', 'important');
            row.style.setProperty('min-height', targetH + 'px', 'important');
            row.style.setProperty('flex', '1 1 auto', 'important');
          }
          column.style.setProperty('height', targetH + 'px', 'important');
          column.style.setProperty('max-height', targetH + 'px', 'important');
          const formHeight = Math.max(Math.ceil(form.getBoundingClientRect().height) || 0, 64);
          const bannerHeight = Math.max(Math.ceil(banner.getBoundingClientRect().height) || 0, 72);
          const height = Math.max(240, targetH - bannerHeight - formHeight - 28);
          let node = thread;
          while (node && node !== column) {
            node.style.setProperty('height', height + 'px', 'important');
            node.style.setProperty('min-height', height + 'px', 'important');
            node.style.setProperty('max-height', height + 'px', 'important');
            node.style.overflow = node === thread ? 'auto' : 'hidden';
            if (node.getAttribute && node.getAttribute('data-testid') === 'stElementContainer') {
              node.style.setProperty('flex', '0 0 auto', 'important');
              break;
            }
            node = node.parentElement;
          }
          thread.style.setProperty('overflow-y', 'auto', 'important');
          thread.style.setProperty('overflow-x', 'hidden', 'important');
        };
        const scrollThread = () => {
          const thread = root.querySelector('.thread');
          if (!thread) return;
          fitThread();
          const end = thread.querySelector('.thread-end') || thread.lastElementChild;
          thread.scrollTop = thread.scrollHeight;
          if (end && end.scrollIntoView) {
            end.scrollIntoView({ block: 'nearest', inline: 'nearest' });
          }
          thread.scrollTop = thread.scrollHeight;
        };
        scrollThread();
        requestAnimationFrame(() => {
          scrollThread();
          setTimeout(scrollThread, 80);
          setTimeout(scrollThread, 250);
          setTimeout(scrollThread, 600);
        });
        if (!root.__threadFitBound) {
          root.__threadFitBound = true;
          root.defaultView.addEventListener('resize', () => {
            fitThread();
            scrollThread();
          });
        }
        </script>
        """,
        height=0,
    )


def quick_actions() -> None:
    columns = st.columns(2)
    for index, (label, prompt) in enumerate(SUGGESTIONS):
        kind = "primary" if index == 0 else "secondary"
        if columns[index % 2].button(label, key=f"suggest-{index}", type=kind, use_container_width=True):
            send_message(prompt)


def order_panel(order: dict | None, *, ask: bool = False, view: bool = False) -> None:
    with st.container(border=True):
        if not order:
            st.markdown('<div class="panel-title">Order details</div>', unsafe_allow_html=True)
            st.caption("Ask about an order and the details appear here.")
            return
        rows = [
            ("Order ID", order.get("order_id") or ""),
            ("Product", order.get("item") or ""),
            ("Amount", order.get("amount") or ""),
            ("Delivery", order.get("delivery_state") or ""),
        ]
        if order.get("ordered_at"):
            rows.append(("Order date", pretty_date(order.get("ordered_at"))))
        if order.get("destination"):
            rows.append(("Destination", order.get("destination")))
        if order.get("tracking_number"):
            carrier = order.get("carrier") or "Tracking"
            rows.append(("Tracking", f"{carrier} {order['tracking_number']}"))
        body = "".join(
            f'<div class="row"><span>{html.escape(label)}</span><strong>{html.escape(str(value))}</strong></div>'
            for label, value in rows
            if value
        )
        status = order.get("status")
        st.markdown(
            f"""
            <div class="panel-title">Order details</div>
            <div class="row"><span>Status</span><strong class="{pill_class(status)}">{html.escape(status_label(status))}</strong></div>
            {body}
            """,
            unsafe_allow_html=True,
        )
        if view and st.button("View orders", key="goto-orders", use_container_width=True):
            st.session_state.page = "Orders"
            st.rerun()
        if ask and order.get("order_id") and st.button(
            "Ask about this order", key=f"ask-{order['order_id']}", use_container_width=True
        ):
            st.session_state.page = "Chat"
            send_message(f"What is the status of {order['order_id']}?")


def trace_panel(trace: list) -> None:
    with st.container(border=True):
        if not trace:
            st.markdown('<div class="panel-title">Agent trace</div>', unsafe_allow_html=True)
            st.caption("The trace appears after a message.")
            return
        items = []
        for entry in trace:
            status = (entry.get("status") or "").lower()
            tone = "wait" if status in {"needs_approval", "routed"} else "stop" if status in {"rejected", "failed"} else ""
            name = AGENT_LABELS.get(entry.get("agent"), (entry.get("agent") or "Agent").replace("_", " ").title())
            summary = entry.get("summary") or status
            items.append(
                f'<div class="trace-item"><div class="tick {tone}">✓</div><div>'
                f"<strong>{html.escape(name)}</strong><p>{html.escape(summary)}</p></div></div>"
            )
        st.markdown(f'<div class="panel-title">Agent trace</div>{"".join(items)}', unsafe_allow_html=True)


def support_page() -> None:
    opening = st.session_state.pop("open_conversation", None)
    if opening:
        load_messages(opening)
    st.markdown('<div class="desk"></div>', unsafe_allow_html=True)
    latest = st.session_state.get("latest") or {}
    left, right = st.columns([1.55, 0.9], gap="medium")
    with left:
        st.markdown(
            f"""
            <div class="banner">
              <div class="logo">{LOGO}</div>
              <div>
                <h2>Customer Support</h2>
                <p>Ask anything — from order status to refunds and more.</p>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.session_state.messages:
            render_messages()
        else:
            st.caption("Include an order ID such as ORD-1003.")
            quick_actions()
        pending = latest.get("pending_action")
        if pending and pending.get("status") == "pending":
            with st.container(border=True):
                st.markdown("**Your approval**")
                st.write(pending.get("summary") or "This action is waiting for you.")
                st.caption("Approve submits it. Reject leaves the order unchanged.")
                approve, reject = st.columns(2)
                if approve.button("Approve", type="primary", use_container_width=True):
                    decide(pending["id"], "approve")
                if reject.button("Reject", use_container_width=True):
                    decide(pending["id"], "reject")
        st.markdown('<div class="composer-mark"></div>', unsafe_allow_html=True)
        with st.form("composer", clear_on_submit=True):
            field, action = st.columns([5, 1])
            typed = field.text_input("Message", placeholder="Type your message...", label_visibility="collapsed")
            submitted = action.form_submit_button("Send", type="primary", use_container_width=True)
        if submitted and (typed or "").strip():
            send_message(typed.strip())
    with right:
        st.markdown('<div class="rail"></div>', unsafe_allow_html=True)
        if st.session_state.get("api_online"):
            st.markdown('<div class="online"><span class="dot"></span>Online</div>', unsafe_allow_html=True)
        order_panel(latest.get("order"), view=True)
        sources = latest.get("sources") or []
        if sources:
            with st.container(border=True):
                st.markdown('<div class="panel-title">Policy</div>', unsafe_allow_html=True)
                for source in sources:
                    with st.expander(source.get("source") or "Policy"):
                        st.write(source.get("text") or "")
        result = latest.get("action_result")
        if result:
            with st.container(border=True):
                st.markdown('<div class="panel-title">What happened</div>', unsafe_allow_html=True)
                st.write(result.get("message") or "The backend returned a result.")
                if result.get("reference"):
                    st.caption(f"Reference {result['reference']}")
                if result.get("payment_processing") == "simulated":
                    st.caption("Simulated. No payment was processed.")
        trace_panel(latest.get("trace") or [])


def send_message(prompt: str) -> None:
    with st.spinner("Checking the order and the policy..."):
        body, error = request(
            "POST",
            "/api/chat",
            token=st.session_state.token,
            payload={"message": prompt, "conversation_id": st.session_state.conversation_id},
        )
    if error:
        st.error(error)
        return
    st.session_state.conversation_id = body["conversation_id"]
    st.session_state.latest = body
    st.session_state.page = "Chat"
    load_messages(body["conversation_id"])
    st.rerun()


def decide(action_id: int, decision: str) -> None:
    with st.spinner("Recording your decision..."):
        body, error = request("POST", f"/api/approvals/{action_id}/{decision}", token=st.session_state.token)
    if error:
        st.error(error)
        return
    st.session_state.latest = body
    load_messages(body["conversation_id"])
    st.rerun()


def orders_page() -> None:
    st.markdown('<p class="brand-title">Orders</p>', unsafe_allow_html=True)
    st.caption("These are the orders on the signed-in account.")
    body, error = request("GET", "/api/orders", token=st.session_state.token)
    if error:
        st.error(error)
        return
    orders = body.get("orders", [])
    if not orders:
        st.info("No orders are on this account.")
        return
    for start in range(0, len(orders), 2):
        columns = st.columns(2, gap="medium")
        for column, order in zip(columns, orders[start : start + 2]):
            with column:
                order_panel(order, ask=True)


if "token" not in st.session_state:
    login_screen()
else:
    page = sidebar()
    role = st.session_state.customer.get("role") or "customer"
    if role == "customer" and page == "Chat":
        support_page()
    elif role == "customer" and page == "Orders":
        orders_page()
    else:
        import desks

        desks.render(role, page)
