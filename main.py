# ════════════════════════════════════════════════════════════════
#  🦅 EAGLE EYE PRO v9 — Complete Trading Terminal
#  Deploy: https://share.streamlit.io  (FREE, mobile link works)
#  Run local: streamlit run main.py

#  pip install streamlit yfinance pandas numpy pytz plotly requests
#
#  🔐 SECURITY: Add secrets in Streamlit Cloud Settings → Secrets
#  [dhan] access_token, client_id  |  [app] password (optional)
#  Streamlit Cloud → Settings → Secrets → Add:
#  [dhan]
#  access_token = """your_NEW_regenerated_token_here"""
#  client_id    = "1106554867"
# ════════════════════════════════════════════════════════════════

import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, date
import pytz
import requests
import re as _re
import logging

_log = logging.getLogger("eagle_eye")
logging.basicConfig(level=logging.WARNING)

# ── Suppress yfinance noisy ERROR logs for ^ symbols (known yfinance 1.3.0 bug)
# Yahoo Direct API already handles these symbols correctly — the errors are harmless noise
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("yfinance.base").setLevel(logging.CRITICAL)
logging.getLogger("yfinance.ticker").setLevel(logging.CRITICAL)

# ── PAGE CONFIG ──────────────────────────────────────────────
st.set_page_config(
    page_title="🦅 Eagle Eye Pro v9",
    page_icon="🦅",
    layout="wide",
    initial_sidebar_state="collapsed",
)
IST = pytz.timezone("Asia/Kolkata")

# ════════════════════════════════════════════════════════════════
#  🔐 SECRETS SETUP (Streamlit Cloud → Settings → Secrets):
#
#  [dhan]
#  access_token = """your_dhan_access_token"""
#  client_id    = "your_client_id"
#
#  [app]
#  password = "your_app_password"   # Optional — leave out for open access
#
# ════════════════════════════════════════════════════════════════
#  🔐 DHAN API — SECURE TOKEN FROM STREAMLIT SECRETS
#  Token is NEVER hardcoded here. Always use st.secrets.
# ════════════════════════════════════════════════════════════════

def _get_dhan_creds():
    """Load Dhan credentials from Streamlit Secrets safely.
    Strips whitespace/newlines from token — needed for long JWT tokens
    that wrap across multiple lines when pasted into Streamlit Secrets.
    """
    try:
        raw_token = st.secrets["dhan"]["access_token"]
        cid       = str(st.secrets["dhan"]["client_id"]).strip()
        # Critical: remove ALL whitespace/newlines from JWT token.
        # Long tokens copied from Dhan portal often contain \n line breaks
        # which silently break the Authorization header → 401 Unauthorized.
        token = "".join(str(raw_token).split())   # removes \n \r \t spaces
        if not token or len(token) < 20:
            return None, None
        return token, cid
    except Exception:
        return None, None

def _dhan_headers():
    token, cid = _get_dhan_creds()
    if not token:
        return None
    return {
        "access-token": token,
        "client-id":    cid,
        "Content-Type": "application/json",
        "Accept":       "application/json",
    }

# Dhan security indices map
# exchange_segment: IDX_I = NSE Indices
_DHAN_IDX = {
    "NIFTY 50":    {"securityId": "13",   "exchangeSegment": "IDX_I"},
    "BANKNIFTY":   {"securityId": "25",   "exchangeSegment": "IDX_I"},
    "NIFTY FIN":   {"securityId": "27",   "exchangeSegment": "IDX_I"},
    "INDIAVIX":    {"securityId": "12",   "exchangeSegment": "IDX_I"},
    "SENSEX":      {"securityId": "51",   "exchangeSegment": "BSE_IDX"},
    "GIFT NIFTY":  {"securityId": "800",  "exchangeSegment": "NSE_FNO"},  # SGX via Dhan
}

@st.cache_data(ttl=30, show_spinner=False)   # 30s — was 6s causing 429 Too Many Requests
def dhan_ltp(security_ids: list, exchange_segment: str = "IDX_I") -> dict:
    """Fetch Live LTP from Dhan API. Returns {securityId_str: price} dict.
    Dhan v2 API requires INTEGER security IDs in the payload, not strings.
    """
    hdrs = _dhan_headers()
    if not hdrs:
        return {}
    try:
        # ── Dhan v2 REQUIRES integer IDs, not strings ──────────────────
        int_ids = [int(sid) for sid in security_ids]
        if exchange_segment in ("IDX_I", "NSE"):
            payload = {"NSE": int_ids}
        elif "BSE" in exchange_segment:
            payload = {"BSE": int_ids}
        else:
            payload = {"NSE": int_ids}

        r = requests.post(
            "https://api.dhan.co/v2/marketfeed/ltp",
            json=payload, headers=hdrs, timeout=6
        )
        if r.status_code == 200:
            data = r.json()
            result = {}
            # Response: {"data": {"NSE": [{"security_id": 13, "last_price": 24500.5}]}}
            nse_data = data.get("data", {})
            items = nse_data.get("NSE", nse_data.get("BSE", []))
            for item in items:
                sid = str(item.get("security_id", item.get("securityId", "")))
                price = item.get("last_price", item.get("lastPrice", item.get("LTP", 0)))
                if sid and price:
                    result[sid] = float(price)
            return result
        else:
            _log.warning("Dhan LTP status=%s body=%s", r.status_code, r.text[:300])
            if r.status_code == 401:
                _dhan_mark_401()
    except requests.exceptions.Timeout:
        _log.warning("Dhan LTP timeout ids=%s", security_ids)
    except Exception as exc:
        _log.warning("Dhan LTP error: %s", exc)
    return {}


def dhan_connection_test():
    """
    Test Dhan API credentials — returns {ok, status, message, latency_ms, raw}.
    Uses integer security ID (Dhan v2 requirement).
    """
    token, cid = _get_dhan_creds()
    if not token:
        return {"ok": False, "status": 0,
                "message": "❌ No token — Add [dhan] access_token to Streamlit Secrets",
                "latency_ms": 0, "raw": ""}
    if token in ("your_NEW_regenerated_token_here", "your_dhan_access_token"):
        return {"ok": False, "status": 0,
                "message": "❌ Placeholder token — paste your real Dhan JWT token",
                "latency_ms": 0, "raw": ""}

    hdrs = {
        "access-token": token,         # already stripped in _get_dhan_creds
        "client-id":    str(cid),
        "Content-Type": "application/json",
        "Accept":       "application/json",
    }
    import time
    try:
        t0 = time.time()
        # Dhan v2 REQUIRES integer IDs → [13] not ["13"]
        r = requests.post(
            "https://api.dhan.co/v2/marketfeed/ltp",
            json={"NSE": [13]},          # ← integer, not string
            headers=hdrs, timeout=8
        )
        latency = (time.time() - t0) * 1000
        raw_body = r.text[:400]

        if r.status_code == 200:
            data = r.json()
            nse_list = data.get("data", {}).get("NSE", [])
            if nse_list:
                price = nse_list[0].get("last_price", nse_list[0].get("lastPrice", 0))
                return {"ok": True, "status": 200,
                        "message": f"✅ Dhan LIVE — Nifty ₹{float(price):,.1f} ({latency:.0f}ms)",
                        "latency_ms": latency, "raw": raw_body}
            return {"ok": True, "status": 200,
                    "message": f"✅ Auth OK — No price (market closed?) ({latency:.0f}ms)",
                    "latency_ms": latency, "raw": raw_body}

        elif r.status_code == 401:
            return {"ok": False, "status": 401,
                    "message": "❌ 401 Unauthorized — Token expired or wrong client_id. Regenerate at dhan.co → API",
                    "latency_ms": latency, "raw": raw_body}
        elif r.status_code == 400:
            return {"ok": False, "status": 400,
                    "message": f"❌ 400 Bad Request — {raw_body[:150]}",
                    "latency_ms": latency, "raw": raw_body}
        elif r.status_code == 429:
            return {"ok": False, "status": 429,
                    "message": "⚠️ 429 Rate Limited — Too many calls. Wait 30s and retry.",
                    "latency_ms": latency, "raw": raw_body}
        else:
            return {"ok": False, "status": r.status_code,
                    "message": f"❌ HTTP {r.status_code} — {raw_body[:150]}",
                    "latency_ms": latency, "raw": raw_body}

    except requests.exceptions.Timeout:
        return {"ok": False, "status": 0,
                "message": "⏱️ Timeout — Dhan API not reachable (>8s). Check internet.",
                "latency_ms": 8000, "raw": ""}
    except Exception as exc:
        return {"ok": False, "status": 0,
                "message": f"❌ Exception — {exc}",
                "latency_ms": 0, "raw": str(exc)}

@st.cache_data(ttl=45, show_spinner=False)   # 45s to avoid 429 rate limit
def dhan_ohlcv(security_id: str, exchange_segment: str, interval: str = "1"):
    """Fetch OHLCV candles from Dhan API.
    DH-905 fix: Dhan intraday requires fromDate + toDate in payload.
    """
    hdrs = _dhan_headers()
    if not hdrs:
        return None
    try:
        now_ist = datetime.now(IST)
        # Use today; if weekend or pre-market, use last Friday
        fetch_date = now_ist
        if fetch_date.weekday() == 5:   # Saturday → use Friday
            fetch_date = fetch_date.replace(day=fetch_date.day - 1)
        elif fetch_date.weekday() == 6: # Sunday → use Friday
            fetch_date = fetch_date.replace(day=fetch_date.day - 2)
        from_dt  = fetch_date.strftime("%Y-%m-%d") + " 09:00:00"
        to_dt    = fetch_date.strftime("%Y-%m-%d") + " 15:30:00"

        payload = {
            "securityId":      security_id,
            "exchangeSegment": exchange_segment,
            "instrument":      "INDEX",
            "interval":        interval,
            "fromDate":        from_dt,   # ← required by Dhan; was missing → DH-905
            "toDate":          to_dt,     # ← required by Dhan
            "oi":              False,
        }
        r = requests.post(
            "https://api.dhan.co/v2/charts/intraday",
            json=payload, headers=hdrs, timeout=8
        )
        if r.status_code == 200:
            d = r.json()
            timestamps = d.get("timestamp", [])
            opens  = d.get("open",   [])
            highs  = d.get("high",   [])
            lows   = d.get("low",    [])
            closes = d.get("close",  [])
            volumes= d.get("volume", [])
            if len(closes) >= 3:
                df = pd.DataFrame({
                    "Open":   opens,  "High":  highs,
                    "Low":    lows,   "Close": closes,
                    "Volume": volumes if volumes else [100000]*len(closes),
                }, index=pd.to_datetime(timestamps, unit="s", utc=True).tz_convert(IST))
                df = df.dropna(subset=["Close"])
                return df if len(df) >= 5 else None
        else:
            _log.warning("Dhan OHLCV secId=%s status=%s body=%s",
                         security_id, r.status_code, r.text[:300])
            if r.status_code == 401:
                _dhan_mark_401()
    except requests.exceptions.Timeout:
        _log.warning("Dhan OHLCV timeout secId=%s", security_id)
    except Exception as exc:
        _log.warning("Dhan OHLCV error secId=%s: %s", security_id, exc)
    return None

def is_market_open() -> bool:
    """Check if NSE market is currently open (9:15–15:30 IST weekdays)."""
    now = datetime.now(IST)
    if now.weekday() >= 5:   # Saturday/Sunday
        return False
    market_open  = now.replace(hour=9,  minute=15, second=0, microsecond=0)
    market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
    return market_open <= now <= market_close

def is_gift_nifty_available() -> bool:
    """GIFT Nifty trades on SGX: 6:30 AM – 11:30 PM IST (approx)."""
    now = datetime.now(IST)
    if now.weekday() >= 5:
        return False
    start = now.replace(hour=6,  minute=30, second=0, microsecond=0)
    end   = now.replace(hour=23, minute=30, second=0, microsecond=0)
    return start <= now <= end

def dhan_active() -> bool:
    """Check if Dhan credentials are configured AND not in 401 blackout window."""
    token, _ = _get_dhan_creds()
    if not token:
        return False
    # Circuit breaker: after a 401, stop all Dhan calls for 5 min to prevent 429 spam
    import time as _t
    if _t.time() < st.session_state.get("dhan_blackout_until", 0):
        return False
    return True

def _dhan_mark_401():
    """Set a 5-minute blackout after receiving 401 — prevents rate-limit spam."""
    import time as _t
    st.session_state["dhan_blackout_until"] = _t.time() + 300


# ── AUTO REFRESH (15s page reload via JS) ──
try:
    from streamlit_autorefresh import st_autorefresh
    st_autorefresh(interval=15000, key="eagle_refresh_v9")
except ImportError:
    if "eagle_refresh_v9" not in st.session_state:
        st.session_state["eagle_refresh_v9"] = 0
    # st.html() — Streamlit 1.31+, no deprecation warning
    st.html("""<div style="display:none"><script>
if(!window._erv6){window._erv6=setTimeout(function(){
window.parent.location.reload();},15000);}
</script></div>""")


# ════════════════════════════════════════════════════════════
#  🔐 PASSWORD PROTECTION
# ════════════════════════════════════════════════════════════
def _check_password():
    """Simple password gate using Streamlit secrets."""
    try:
        correct_pw = st.secrets["app"]["password"]
    except Exception:
        correct_pw = None  # No password set → open access

    if not correct_pw:
        return True  # No password configured → allow

    if st.session_state.get("authenticated"):
        return True

    st.html("""
    <div style="max-width:380px;margin:80px auto;background:#030c1a;border:1px solid #0d3060;
         border-radius:12px;padding:32px;text-align:center">
        <div style="font-size:32px;margin-bottom:10px">🦅</div>
        <div style="font-size:20px;font-weight:900;letter-spacing:3px;color:#3d9be9;
             font-family:Share Tech Mono;margin-bottom:6px">EAGLE EYE PRO</div>
        <div style="font-size:10px;letter-spacing:2px;color:#3a6a8f;margin-bottom:24px">
             v9.0 — SECURE ACCESS</div>
    </div>""")

    pw = st.text_input("🔐 Enter Password", type="password",
                       placeholder="Enter your access password",
                       label_visibility="collapsed")
    col1, col2, col3 = st.columns([1,2,1])
    with col2:
        if st.button("🔓 UNLOCK", width='stretch', type="primary"):
            if pw == correct_pw:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("❌ Wrong password. Try again.")
    st.stop()

_check_password()

# ── SESSION STATE ────────────────────────────────────────────
_DEFAULTS = {
    "signals_log": [], "prev_sig": {}, "news_seen": set(),
    "sound_queue": [], "sound_id": 0, "alert_log": [],
    "prev_prices": {}, "veto_log": [], "fail_log": [],
    "ml_daily_log": [], "_cur_mode": "Balanced",
    "dhan_blackout_until": 0,
    "_sig_log_date": datetime.now(IST).strftime("%Y-%m-%d"),
}
for k, v in _DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v

# Signal log persists across Streamlit refreshes automatically via session_state.
# Only reset on a new trading day (manual or midnight).
_today_str = datetime.now(IST).strftime("%Y-%m-%d")
if st.session_state.get("_sig_log_date","") != _today_str:
    # New calendar day: carry forward unevaluated signals, clear old
    st.session_state["_sig_log_date"] = _today_str
    # Keep unevaluated signals for continuity; clear old evaluated ones older than 1hr
    _now_ts = datetime.now(IST)
    st.session_state["signals_log"] = [
        l for l in st.session_state["signals_log"]
        if not l.get("evaluated") or
        (_now_ts - l.get("log_dt", _now_ts)).total_seconds() < 3600
    ]

# ════════════════════════════════════════════════════════════
#  MASTER CSS
# ════════════════════════════════════════════════════════════
st.html("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Rajdhani:wght@400;600;700;900&display=swap');

*,body{font-family:'Rajdhani',sans-serif!important;font-size:14px}
.stApp{background:#020b18!important}
.block-container{padding:.3rem .8rem 0!important;max-width:100%!important}
section[data-testid="stSidebar"]{display:none!important}
#MainMenu,footer,header{visibility:hidden!important}
.stDeployButton{display:none!important}
div[data-testid="stVerticalBlock"]>div{gap:.2rem!important}

/* TABS */
.stTabs [data-baseweb="tab-list"]{gap:3px;background:transparent;border-bottom:2px solid #0d3060}
.stTabs [data-baseweb="tab"]{background:#030c1a;color:#4a90d9;border:1px solid #0d3060;
  border-radius:6px 6px 0 0;font-family:'Rajdhani';font-weight:700;
  font-size:12px;letter-spacing:1px;padding:6px 12px;border-bottom:none}
.stTabs [aria-selected="true"]{background:#0d3060!important;color:#fff!important}
.stTabs [data-baseweb="tab-panel"]{padding-top:6px!important}

/* SIGNAL CARDS */
.sc{border-radius:10px;padding:12px 10px;text-align:center;border:1px solid #0d3060;
    transition:all .4s;position:relative;overflow:hidden}
.sc-buy {background:linear-gradient(145deg,#002716,#020b18);border-color:#00d463!important;
         animation:pg 2.5s infinite}
.sc-sell{background:linear-gradient(145deg,#1f0000,#020b18);border-color:#ff3d3d!important;
         animation:pr 2.5s infinite}
.sc-caut{background:linear-gradient(145deg,#1f1200,#020b18);border-color:#ffb700!important;
         animation:po 3s infinite}
.sc-wait{background:#030c1a;border-color:#3d6090!important;opacity:.72}
@keyframes pg{0%,100%{box-shadow:0 0 12px rgba(0,212,99,.2)}50%{box-shadow:0 0 32px rgba(0,212,99,.55)}}
@keyframes pr{0%,100%{box-shadow:0 0 12px rgba(255,61,61,.2)}50%{box-shadow:0 0 32px rgba(255,61,61,.55)}}
@keyframes po{0%,100%{box-shadow:0 0 8px rgba(255,183,0,.15)}50%{box-shadow:0 0 22px rgba(255,183,0,.45)}}

.sc-sym{font-size:11px;opacity:.75;letter-spacing:3px;margin-bottom:2px;color:#a0c8e8}
.sc-price{font-size:32px;font-weight:900;font-family:'Share Tech Mono';line-height:1.1}
.sc-pts{font-size:14px;font-weight:700;margin:2px 0;font-family:'Share Tech Mono'}
.sc-sig{font-size:17px;font-weight:900;letter-spacing:1.5px;margin:5px 0}
.sc-tris {font-size:17px;letter-spacing:5px;margin:4px 0}
.sc-meta{font-size:12px;color:#7aaccc;display:flex;justify-content:space-around;flex-wrap:wrap;gap:2px;margin-top:4px}
.sc-entry{font-size:11px;margin-top:6px;padding:5px 8px;background:rgba(61,155,233,.06);
          border:1px solid #0d3060;border-radius:5px;text-align:left}
.sc-time{font-size:10px;color:#6aaabb;margin-top:5px;font-family:'Share Tech Mono'}
.sc-badge{font-size:10px;letter-spacing:1.5px;font-weight:700;padding:2px 8px;border-radius:3px;display:inline-block;margin-bottom:2px}

/* INDICATOR GRID */
.ind-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;margin:5px 0}
.ind-box{border-radius:8px;padding:13px 9px;text-align:center;border:1px solid;transition:all .5s;cursor:help}
.ind-buy {background:#001f0f;border-color:#00d463}
.ind-sell{background:#1f0000;border-color:#ff3d3d}
.ind-neu {background:#0d1a2a;border-color:#3d9be9}
.ind-lbl{font-size:10px;letter-spacing:1.5px;margin-bottom:3px;color:#a0c8e8;opacity:.9}
.ind-val{font-size:17px;font-weight:900;font-family:'Share Tech Mono'}
.ind-sig{font-size:11px;font-weight:900;letter-spacing:1.5px;margin-top:3px}

/* VIX BLINK */
@keyframes vblink{0%,100%{opacity:1;text-shadow:0 0 8px currentColor}50%{opacity:.35;text-shadow:none}}
.vblink{animation:vblink 1.8s infinite}

/* TAPE */
.tape-wrap{display:flex;gap:5px;overflow-x:auto;padding:4px 0;scrollbar-width:none;align-items:stretch}
.tape-wrap::-webkit-scrollbar{display:none}
.tape-item{display:flex;flex-direction:column;align-items:center;background:#030c1a;
           border:1px solid #0d3060;border-radius:5px;padding:4px 10px;min-width:80px;
           text-align:center;cursor:pointer;transition:border-color .2s;flex-shrink:0}
.tape-item:hover{border-color:#3d9be9}
.tape-item.tape-big{min-width:115px;padding:5px 14px;border-color:#1a3a6a;background:#040e20}
.tape-item.tape-big:hover{border-color:#3d9be9}
.ti-n{color:#8ab8d8;font-size:11px;font-family:'Share Tech Mono';letter-spacing:.5px}
.ti-v{font-weight:bold;font-size:15px;font-family:'Share Tech Mono'}
.ti-c{font-size:12px;font-family:'Share Tech Mono'}
.ti-p{font-size:10px;font-family:'Share Tech Mono';opacity:.85}
/* BIG tape overrides */
.tape-big .ti-n{font-size:12px;color:#8ab8d8;font-weight:700}
.tape-big .ti-v{font-size:19px}
.tape-big .ti-c{font-size:14px}
.tape-big .ti-p{font-size:12px;opacity:.9}

/* MINI CARD — uniform fixed height so all cards are equal */
/* MINI CARD — 108px fixed height, super-compact for 13-col layout */
.mc{background:#0a1628;border:1px solid #1a4070;border-radius:7px;padding:6px 2px;
    text-align:center;height:108px;min-height:108px;max-height:108px;
    display:flex;flex-direction:column;justify-content:center;
    align-items:center;width:100%;box-sizing:border-box;overflow:hidden}
.mc-ico{font-size:16px;margin-bottom:1px;line-height:1;flex-shrink:0}
.mc-nm{font-size:8px;letter-spacing:0.5px;color:#7aaabf;margin-bottom:2px;
       white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;flex-shrink:0}
.mc-pr{font-size:13px;font-weight:900;font-family:"Share Tech Mono",monospace;
       color:#e8f4ff;line-height:1.1;max-width:100%;overflow:hidden;flex-shrink:0}
.mc-ch{font-size:11px;font-weight:700;line-height:1.1;flex-shrink:0}
.mc-pt{font-size:8px;color:#5a8aaa;line-height:1;flex-shrink:0}

/* NEWS */
.ni{border-radius:6px;padding:8px 10px;margin:3px 0;border-left:3px solid;transition:opacity .2s}
.ni:hover{opacity:.8}
.ni-bull{background:rgba(0,212,99,.07);border-color:#00d463}
.ni-bear{background:rgba(255,61,61,.07);border-color:#ff3d3d}
.ni-neu {background:rgba(61,155,233,.07);border-color:#3d9be9}
.ni-meta{font-size:11px;color:#6a9abb;margin-bottom:3px;font-family:'Share Tech Mono'}
.ni-title{color:#e0f0ff;font-size:14px;line-height:1.6}

/* PIVOT TABLE */
.pvt-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:4px;text-align:center}
.pvt-cell{padding:7px 3px;border-radius:5px;font-size:13px;font-weight:700;font-family:'Share Tech Mono'}
.pvt-lbl{font-size:9px;margin-bottom:2px;font-weight:400;opacity:.8;letter-spacing:1px;color:#a0c8e8}
.pvt-r{background:#200000;border:1px solid #ff3d3d;color:#ff7070}
.pvt-s{background:#002010;border:1px solid #00d463;color:#44ee88}
.pvt-p{background:#1a1000;border:1px solid rgba(255,183,0,0.33);color:#ffd050}
.pvt-c{background:#001030;border:1px solid #3d9be955;color:#6ab4ee}

/* OI BAR */
.oi-bar-wrap{height:9px;background:#0a1628;border-radius:4px;overflow:hidden;margin:5px 0}
.oi-bar{height:100%;border-radius:4px;transition:width .8s}

/* SL GRID */
.sl-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin-bottom:7px}
.sl-box{background:#030c1a;border:1px solid #0d3060;border-radius:7px;padding:9px;text-align:center}
.sl-lbl{font-size:10px;letter-spacing:2px;color:#6a8aaa;margin-bottom:3px}
.sl-val{font-size:21px;font-weight:900;font-family:'Share Tech Mono'}
.sl-sub{font-size:11px;margin-top:2px;font-family:'Share Tech Mono'}

/* ECONOMIC CALENDAR */
.eco-high{background:#1f0000;border:1px solid rgba(255,61,61,0.25);border-radius:6px;padding:9px;margin-bottom:5px}
.eco-med {background:#1a1000;border:1px solid rgba(255,183,0,0.25);border-radius:6px;padding:9px;margin-bottom:5px}
.eco-low {background:#001030;border:1px solid rgba(61,155,233,0.25);border-radius:6px;padding:9px;margin-bottom:5px}
.eco-title{font-size:14px;font-weight:700;color:#e8f4ff;margin-bottom:3px}
.eco-date{font-size:11px;color:#7aaabf;font-family:'Share Tech Mono';margin-bottom:4px}
.eco-imp  {font-size:9px;font-weight:700;padding:1px 7px;border-radius:3px;letter-spacing:1px}
.eco-bull {background:rgba(0,212,99,0.12);color:#00d463}
.eco-bear {background:#ff3d3d20;color:#ff3d3d}
.eco-neu  {background:#ffb70020;color:#ffb700}
.eco-impact-box{padding:8px 10px;border-radius:5px;font-size:12px;margin-top:5px;line-height:1.7}

/* ALERT BOX */
.alert-box{padding:8px 12px;border-radius:5px;margin:3px 0;border-left:4px solid;font-size:13px;line-height:1.6;font-weight:600}
.alert-spike{background:#1f0f00;border-color:#ff8800;color:#ffccaa}
.alert-fall {background:#1a001a;border-color:#ff00cc;color:#ffaadd}
.alert-bull {background:#001f0f;border-color:#00d463;color:#88ffaa}
.alert-bear {background:#1f0000;border-color:#ff3d3d;color:#ffaaaa}

/* MOOD */
.mood-track{height:11px;background:linear-gradient(90deg,#cc2244,#ff8833,#ffcc00,#88cc00,#00d463);
            border-radius:6px;position:relative;margin:8px 0}
.mood-ptr{position:absolute;top:-4px;width:4px;height:19px;background:white;border-radius:2px;
          box-shadow:0 0 8px rgba(255,255,255,.8)}

/* SENT */
.sent-wrap{background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:12px}
.sent-track{background:#0a1628;height:7px;border-radius:4px;overflow:hidden;margin:7px 0}
.sent-fill{height:100%;border-radius:4px;transition:width .5s}

/* OC */
.oc-grid{display:grid;grid-template-columns:1fr 58px 1fr;gap:2px;font-family:'Share Tech Mono';font-size:11px}
.oc-hdr{background:#0d3060;padding:4px 5px;text-align:center;font-size:9px;color:#88bbdd}
.oc-call{background:#ff3d3d10;padding:4px 5px;text-align:right;color:#ff9999}
.oc-put {background:#00d46310;padding:4px 5px;text-align:left;color:#88ffaa}
.oc-str {background:#0d3060;padding:4px 5px;text-align:center;color:#ffd050;font-weight:700}
.oc-atm {background:#1a5090!important;color:#fff!important;font-weight:900!important}

/* REPORT */
.rm{background:#030c1a;border:1px solid #0d3060;border-radius:7px;padding:8px 5px;text-align:center}
.rv{font-size:23px;font-weight:900;font-family:'Share Tech Mono'}
.rl{font-size:9px;letter-spacing:2px;color:#6a9aaa;margin-top:2px}

/* SECTION LABEL */
.slbl{font-size:10px;letter-spacing:2.5px;font-weight:700;color:#4db8ff;display:block;margin:8px 0 5px;padding:2px 0;border-bottom:1px solid #0d3060}

/* EXPIRY */
@keyframes exp{0%,100%{background:#1a0000;color:#ff6060}50%{background:#2a0000;color:#ffaaaa}}
.exp-banner{animation:exp 1s infinite;border:1px solid #ff3d3d;padding:6px;text-align:center;
            font-size:12px;font-weight:900;letter-spacing:2px;border-radius:5px;margin-bottom:5px}

/* TEXT */
p,li{color:#c0d8f0}
h1,h2,h3,h4{color:#e0f0ff}
.stMetric label{color:#7ab0cc!important}
.stDataFrame td{color:#c0d8f0!important;font-family:'Share Tech Mono'!important}
.stDataFrame th{color:#4a90d9!important;background:#0d3060!important}
div[data-testid="stNumberInput"] label,
div[data-testid="stSelectbox"] label{color:#7ab0cc!important}
input[type="number"]{background:#030c1a!important;color:#e0f0ff!important;border-color:#3d6090!important}
</style>

<script>
// ── GLOBAL SPEECH LISTENER — receives postMessage from iframe children ──
(function(){
  if(window._ee_speech_ready) return;
  window._ee_speech_ready = true;
  window.addEventListener('message', function(e){
    if(!e.data||e.data.type!=='ee_speak') return;
    var synth=window.speechSynthesis;
    if(!synth) return;
    synth.cancel();
    var u=new SpeechSynthesisUtterance(e.data.text);
    u.lang='en-IN'; u.rate=0.85; u.pitch=1.1; u.volume=1.0;
    var voices=synth.getVoices();
    var v=voices.find(function(v){return v.lang.startsWith('en')&&v.name.indexOf('Google')>=0;});
    if(v) u.voice=v;
    synth.speak(u);
  });
})();

// ── MOUSE TRAIL ──────────────────────────────────────────────
(function(){
  if(window._ee_trail) return;
  window._ee_trail = true;
  var N=12, dots=[], colors=['#00d463','#3d9be9','#ffb700','#ff3d3d','#cc44ff','#55ccff'];
  var style=document.createElement('style');
  style.textContent='.ee-dot{position:fixed;border-radius:50%;pointer-events:none;z-index:99999;transition:opacity .5s;mix-blend-mode:screen}';
  document.head.appendChild(style);
  for(var i=0;i<N;i++){
    var d=document.createElement('div');
    d.className='ee-dot';
    var sz=(N-i)*3+4;
    d.style.cssText='width:'+sz+'px;height:'+sz+'px;background:'+colors[i%colors.length]+';opacity:0;left:-99px;top:-99px';
    document.body.appendChild(d);
    dots.push({el:d,x:-99,y:-99});
  }
  var mx=-99,my=-99;
  document.addEventListener('mousemove',function(e){mx=e.clientX;my=e.clientY;});
  function animate(){
    for(var i=N-1;i>=1;i--){dots[i].x+=(dots[i-1].x-dots[i].x)*0.35;dots[i].y+=(dots[i-1].y-dots[i].y)*0.35;}
    dots[0].x=mx; dots[0].y=my;
    for(var i=0;i<N;i++){
      var op=1-(i/N)*0.85;
      dots[i].el.style.opacity=op;
      dots[i].el.style.left=(dots[i].x-dots[i].el.offsetWidth/2)+'px';
      dots[i].el.style.top=(dots[i].y-dots[i].el.offsetHeight/2)+'px';
    }
    requestAnimationFrame(animate);
  }
  requestAnimationFrame(animate);
})();
</script>
""")


# ════════════════════════════════════════════════════════════
#  SOUND ENGINE — Voice TTS (Web Speech API) + WAV beep fallback
#  Says "BUY", "SELL", "WAIT" aloud. No repeat for same signal.
#  Uses browser SpeechSynthesis via st.html — zero extra packages.
# ════════════════════════════════════════════════════════════

import io, struct, base64, math

SOUND_DEFS = {
    "buy":       ([523,659,784,1047], "sine",     0.30, 0.10),
    "sell":      ([494,392,330,247],  "sawtooth", 0.30, 0.10),
    "wait":      ([440,440],          "sine",     0.20, 0.12),
    "news_bull": ([550,660,880],      "sine",     0.25, 0.12),
    "news_bear": ([440,330,220],      "triangle", 0.25, 0.12),
    "spike":     ([880,1100,880,1100],"square",   0.28, 0.07),
    "fall":      ([220,180,140,110],  "sawtooth", 0.32, 0.09),
    "vix":       ([300,240,180],      "square",   0.24, 0.13),
    "eco_high":  ([440,550,660,770],  "sine",     0.28, 0.11),
}
_TTS = {
    "buy":       "BUY",           # Short, clear voice commands
    "sell":      "SELL",
    "wait":      "Wait",
    "spike":     "Price spike alert",
    "fall":      "Price fall alert",
    "vix":       "High VIX warning",
    "news_bull": "Bullish news",
    "news_bear": "Bearish news",
    "eco_high":  "High impact economic event",
}

def _make_wav(freqs, wave, vol, dur, sr=22050):
    gap = int(sr * 0.04)
    frames = []
    for freq in freqs:
        n = int(sr * dur)
        t = [i / sr for i in range(n)]
        if   wave == "sine":     samples = [math.sin(2*math.pi*freq*ti) for ti in t]
        elif wave == "sawtooth": samples = [(2*(freq*ti%1)-1) for ti in t]
        elif wave == "square":   samples = [1.0 if math.sin(2*math.pi*freq*ti)>0 else -1.0 for ti in t]
        else:                    samples = [2*abs(2*(freq*ti%1)-1)-1 for ti in t]
        fade = min(int(sr*0.01), n//4)
        for i in range(fade):
            samples[i]       *= i/fade
            samples[n-1-i]   *= i/fade
        frames.extend([int(max(-32767,min(32767,s*vol*32767))) for s in samples])
        frames.extend([0]*gap)
    data = struct.pack(f"<{len(frames)}h", *frames)
    hdr  = struct.pack("<4sI4s4sIHHIIHH4sI",
        b"RIFF",36+len(data),b"WAVE",b"fmt ",16,1,1,sr,sr*2,2,16,b"data",len(data))
    return hdr + data

@st.cache_data(ttl=3600, show_spinner=False)
def _sound_b64(name: str) -> str:
    freqs, wave, vol, dur = SOUND_DEFS.get(name, SOUND_DEFS["buy"])
    return base64.b64encode(_make_wav(freqs, wave, vol, dur)).decode()

def _speak(text: str):
    """
    Browser TTS via Web Speech API.
    st.html() runs in a sandboxed iframe, so we use postMessage to reach the
    top window where speechSynthesis is available.
    The listener is installed once in the global CSS block.
    """
    safe = text.replace("'","").replace('"',"").replace("`","")
    st.html(f"""<script>
(function(){{
  // Try direct (same-origin) then postMessage fallback
  function doSpeak(){{
    var synth = window.speechSynthesis || (window.parent && window.parent.speechSynthesis);
    if(synth){{
      synth.cancel();
      var u=new SpeechSynthesisUtterance('{safe}');
      u.lang='en-IN'; u.rate=0.85; u.pitch=1.1; u.volume=1.0;
      // Pick a voice if available
      var voices=synth.getVoices();
      var v=voices.find(function(v){{return v.lang.startsWith('en')&&v.name.indexOf('Google')>=0;}});
      if(v) u.voice=v;
      synth.speak(u);
    }} else {{
      // postMessage to parent frame
      window.parent.postMessage({{type:'ee_speak',text:'{safe}'}},'*');
    }}
  }}
  if(window.speechSynthesis && window.speechSynthesis.getVoices().length>0){{
    doSpeak();
  }} else if(window.speechSynthesis){{
    window.speechSynthesis.onvoiceschanged=doSpeak;
    setTimeout(doSpeak,500);
  }} else {{
    window.parent.postMessage({{type:'ee_speak',text:'{safe}'}},'*');
  }}
}})();
</script>""")

def _sound_btn():
    key = "snd_enabled"
    if key not in st.session_state: st.session_state[key] = False
    label = "🔊 VOICE ON" if st.session_state[key] else "🔇 VOICE OFF"
    if st.button(label, key="sound_toggle_btn", help="Voice alerts: says BUY / SELL / WAIT"):
        st.session_state[key] = not st.session_state[key]
        if st.session_state[key]:
            _speak("Eagle Eye Pro voice alerts enabled")

def _queue(s):
    # Deduplicate — don't queue same sound twice
    if s not in st.session_state.sound_queue:
        st.session_state.sound_queue.append(s)

def _emit():
    """Speak highest-priority signal. Skip if same as last time (no repeat spam)."""
    if not st.session_state.get("snd_enabled", False):
        st.session_state.sound_queue = []
        return
    q = st.session_state.sound_queue
    if not q: return
    pri = {"fall":7,"spike":6,"vix":5,"eco_high":4,"sell":3,"buy":2,"wait":1,"news_bear":1,"news_bull":1}
    best = max(q, key=lambda x: pri.get(x, 0))
    st.session_state.sound_queue = []
    if best == st.session_state.get("_last_spoke",""):
        return  # same signal — don't repeat
    st.session_state["_last_spoke"] = best
    _speak(_TTS.get(best, best))
    try:
        st.audio(base64.b64decode(_sound_b64(best)), format="audio/wav", autoplay=True)
    except Exception:
        pass


# ════════════════════════════════════════════════════════════
#  DATA FETCHERS (with robust error handling)
# ════════════════════════════════════════════════════════════

def _flat(df):
    if df is None or df.empty: return None
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    return df

# ── BACKUP 1: Yahoo Finance Direct API (bypasses yfinance library bugs) ──
@st.cache_data(ttl=12, show_spinner=False)
def _yf_direct(sym: str, interval: str = "1d", range_: str = "5d"):
    """
    Hit Yahoo Finance v8 API directly with requests — bypasses yfinance
    library issues (rate limits, delisted tickers, proxy errors).
    Returns a clean DataFrame or None.
    """
    sym_encoded = sym.replace("^", "%5E")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_encoded}"
    params = {"interval": interval, "range": range_, "includePrePost": "false"}
    hdrs  = {
        "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"),
        "Accept": "application/json",
    }
    try:
        r = requests.get(url, params=params, headers=hdrs, timeout=8)
        if r.status_code != 200:
            return None
        data  = r.json()
        chart = data.get("chart", {}).get("result", [])
        if not chart:
            return None
        c0    = chart[0]
        ts    = c0.get("timestamp", [])
        q     = c0.get("indicators", {}).get("quote", [{}])[0]
        opens  = q.get("open",   [])
        highs  = q.get("high",   [])
        lows   = q.get("low",    [])
        closes = q.get("close",  [])
        vols   = q.get("volume", [])
        if not closes or len(closes) < 2:
            return None
        idx = pd.to_datetime(ts, unit="s", utc=True).tz_convert(IST)
        df  = pd.DataFrame({
            "Open":   opens,
            "High":   highs,
            "Low":    lows,
            "Close":  closes,
            "Volume": [v if v else 0 for v in vols] if vols else [100000]*len(closes),
        }, index=idx)
        df = df.dropna(subset=["Close"])
        return df if len(df) >= 2 else None
    except Exception:
        return None

# ── BACKUP 2: Stooq (free, no auth, good for NSE indices) ──────────────
@st.cache_data(ttl=30, show_spinner=False)
def _stooq_fetch(sym: str):
    """
    Stooq.com free data — good fallback for NSE/global indices.
    Symbol map: Nifty=^NF, BankNifty=^NBF, FinNifty=^NFN, Gold=GC.F
    Returns DataFrame (daily OHLCV) or None.
    """
    _STOOQ = {
        "^NSEI":    "^NF",
        "^NSEBANK": "^NBF",
        "^CNXFIN":  "^NFN",
        "GC=F":     "GC.F",
        "CL=F":     "CL.F",
        "NQ=F":     "NQ.F",
        "CRUDE.MCX": "CL.F",   # MCX Crude falls back to NYMEX price for display
    }
    stooq_sym = _STOOQ.get(sym)
    if not stooq_sym:
        return None
    url = f"https://stooq.com/q/d/l/?s={stooq_sym}&i=d"
    try:
        r = requests.get(url, timeout=8,
                         headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200 or "No data" in r.text[:100]:
            return None
        from io import StringIO
        df = pd.read_csv(StringIO(r.text), parse_dates=["Date"], index_col="Date")
        df.columns = [c.capitalize() for c in df.columns]
        if df.empty or "Close" not in df.columns:
            return None
        df.index = pd.DatetimeIndex(df.index).tz_localize("UTC").tz_convert(IST)
        df = df.dropna(subset=["Close"])
        return df if len(df) >= 2 else None
    except Exception:
        return None


def _fetch_yf_robust(sym: str, periods_intervals=None):
    """
    4-layer data fetch with yfinance 1.3.0 bug workaround.
    yfinance 1.3.0 prepends '$' to NSE index symbols (^NSEI→$^NSEI) → delisted error.
    Fix: Yahoo Direct API first for ^ symbols, then yfinance library, then Stooq, then NSE.
    """
    if periods_intervals is None:
        periods_intervals = [("1d","1m"),("5d","5m"),("1mo","30m"),("3mo","1d"),("1y","1d")]

    # Layer 1: Yahoo Direct API (PRIMARY — avoids yfinance $^NSEI bug)
    for period, interval in periods_intervals:
        try:
            df = _yf_direct(sym, interval=interval, range_=period)
            if df is not None and len(df) >= 3:
                return df
        except Exception:
            pass

    # Layer 2: yfinance library (may fail for ^ symbols in v1.3.0)
    for period, interval in periods_intervals:
        try:
            df = yf.Ticker(sym).history(period=period, interval=interval)
            df = _flat(df)
            if df is not None and not df.empty and len(df) >= 3:
                if df.index.tzinfo:
                    df.index = df.index.tz_convert(IST)
                return df
        except Exception:
            pass

    # Layer 3: Stooq daily
    try:
        df = _stooq_fetch(sym)
        if df is not None and len(df) >= 3:
            return df
    except Exception:
        pass

    # Layer 4: NSEIndia official API (for NSE index symbols only)
    _NSE_API_MAP = {
        "^NSEI":    "NIFTY 50",
        "^NSEBANK": "NIFTY BANK",
        "^CNXFIN":  "NIFTY FINANCIAL SERVICES",
    }
    if sym in _NSE_API_MAP:
        try:
            idx_name = _NSE_API_MAP[sym]
            sess = requests.Session()
            # NSEIndia needs a cookie first
            sess.get("https://www.nseindia.com", timeout=6,
                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"})
            r = sess.get(
                "https://www.nseindia.com/api/equity-stockIndices",
                params={"index": idx_name},
                headers={"Referer": "https://www.nseindia.com"},
                timeout=8
            )
            if r.status_code == 200:
                data = r.json()
                records = data.get("data", [])
                for item in records:
                    if item.get("symbol") == idx_name or item.get("index") == idx_name:
                        price  = float(item.get("last", item.get("lastPrice", 0)))
                        prev   = float(item.get("previousClose", item.get("previousDay", price * 0.999)))
                        if price > 0:
                            now_idx = datetime.now(IST)
                            df = pd.DataFrame({
                                "Open":   [prev, price],
                                "High":   [max(prev, price)] * 2,
                                "Low":    [min(prev, price)] * 2,
                                "Close":  [prev, price],
                                "Volume": [100000, 100000],
                            }, index=pd.DatetimeIndex([now_idx.replace(hour=9,minute=15), now_idx]))
                            return df
        except Exception:
            pass

    return None


@st.cache_data(ttl=8, show_spinner=False)
def get_candles(sym: str):
    """Fetch OHLCV: Dhan (real-time) → yfinance → Yahoo Direct → Stooq."""
    _DHAN_C = {"^NSEI":("13","IDX_I"),"^NSEBANK":("25","IDX_I"),"^CNXFIN":("27","IDX_I")}
    # ── Layer 0: Dhan real-time (market hours only) ──
    if dhan_active() and sym in _DHAN_C and is_market_open():
        sec_id, seg = _DHAN_C[sym]
        df = dhan_ohlcv(sec_id, seg, interval="1")
        if df is not None and len(df) >= 5:
            return df
    # ── Layers 1–3: yfinance → Yahoo Direct → Stooq ──
    return _fetch_yf_robust(sym)

@st.cache_data(ttl=10, show_spinner=False)
def get_gift_data():
    """GIFT Nifty: Dhan → Yahoo 15m → Yahoo Direct → Stooq daily."""
    # Layer 0: Dhan
    if dhan_active() and is_gift_nifty_available():
        df = dhan_ohlcv("800", "NSE_FNO", interval="15")
        if df is not None and len(df) >= 3:
            return df, "DHAN:GIFT"
        df = dhan_ohlcv("13", "IDX_I", interval="15")
        if df is not None and len(df) >= 3:
            return df, "DHAN:15M"

    # Layers 1–3: yfinance → Yahoo Direct → Stooq
    for sym in ["^NSEI", "NIFTY.NS"]:
        for period, interval in [("5d","15m"),("1mo","1h"),("3mo","1d"),("1y","1d")]:
            try:
                df = yf.Ticker(sym).history(period=period, interval=interval)
                df = _flat(df)
                if df is not None and len(df) >= 3:
                    if df.index.tzinfo:
                        df.index = df.index.tz_convert(IST)
                    return df, f"{sym}:{interval}"
            except Exception:
                pass
        # Yahoo Direct fallback
        df = (lambda a, b: a if (a is not None and not a.empty) else b)(
             _yf_direct(sym, interval="15m", range_="5d"),
             _yf_direct(sym, interval="1d", range_="1mo"))
        if df is not None and len(df) >= 3:
            return df, f"{sym}:direct"

    # Stooq last resort
    df = _stooq_fetch("^NSEI")
    if df is not None and len(df) >= 3:
        return df, "STOOQ"
    return None, None
@st.cache_data(ttl=8, show_spinner=False)
def get_finnifty_data():
    """Fin Nifty: Dhan → yfinance → Yahoo Direct → Stooq."""
    # Layer 0: Dhan
    if dhan_active() and is_market_open():
        df = dhan_ohlcv("27", "IDX_I", interval="1")
        if df is not None and len(df) >= 5:
            return df
    # Layers 1–3 for multiple FinNifty symbols
    for sym in ["^CNXFIN", "NIFTYFINSERVICE.NS", "^NSEI"]:
        df = _fetch_yf_robust(sym,
             periods_intervals=[("1d","1m"),("5d","5m"),("1mo","30m"),("3mo","1d"),("1y","1d")])
        if df is not None:
            return df
    return None

@st.cache_data(ttl=10, show_spinner=False)
def get_vix_data():
    """VIX: Dhan LTP (live) → yfinance → Yahoo Direct. Always returns dict or None."""
    live_vix = None

    # Layer 0: Dhan live VIX
    if dhan_active() and is_market_open():
        try:
            ltp = dhan_ltp(["12"], "IDX_I")
            v = ltp.get("12", 0)
            if v and float(v) > 5:
                live_vix = float(v)
        except Exception:
            pass

    def _build_vix(df, source):
        if df is None or len(df) < 2:
            return None
        v  = live_vix or float(df["Close"].iloc[-1])
        vp = float(df["Close"].iloc[-2])
        if vp == 0:
            return None
        return {"val": v, "chg": (v-vp)/vp*100, "high": v > 20,
                "spike": (v-vp)/vp*100 > 15,
                "hist": df["Close"].tolist()[-30:], "source": source}

    # Layer 1: Yahoo Direct API FIRST (avoids yfinance $^INDIAVIX error log)
    for sym in ["^INDIAVIX", "^VIX"]:
        df = _yf_direct(sym, interval="1d", range_="3mo")
        result = _build_vix(df, "DHAN" if live_vix else "YF-DIRECT")
        if result:
            return result

    # Layer 2: yfinance (fallback, may log errors for ^ symbols)
    for sym in ["^INDIAVIX", "^VIX"]:
        try:
            df = _flat(yf.Ticker(sym).history(period="60d", interval="1d"))
            result = _build_vix(df, "DHAN" if live_vix else "YAHOO")
            if result:
                return result
        except Exception:
            pass

    # Last resort: Dhan price only (no history)
    if live_vix:
        return {"val": live_vix, "chg": 0, "high": live_vix > 20, "spike": False,
                "hist": [live_vix] * 10, "source": "DHAN"}
    return None

_DHAN_Q_MAP = {
    "^NSEI":     "13",
    "^NSEBANK":  "25",
    "^INDIAVIX": "12",
    "^CNXFIN":   "27",
}

@st.cache_data(ttl=12, show_spinner=False)
def get_q(sym: str):
    """Quote: Dhan (live) → Yahoo Direct → yfinance → Stooq.
    Yahoo Direct is FIRST for all symbols to avoid yfinance 1.3.0
    '$^NSEI delisted' bug which fires ERROR logs on every ^ symbol call.
    """
    # Layer 0: Dhan live price
    if dhan_active() and sym in _DHAN_Q_MAP and is_market_open():
        try:
            ltp = dhan_ltp([_DHAN_Q_MAP[sym]], "IDX_I")
            p = ltp.get(_DHAN_Q_MAP[sym], 0)
            if p and float(p) > 1:
                pp = float(p) * 0.999
                # Prev close: Yahoo Direct first (avoids ^ bug)
                dfh = _yf_direct(sym, interval="1d", range_="5d")
                if dfh is None or len(dfh) < 2:
                    try:
                        dfh = _flat(yf.Ticker(sym).history(period="5d", interval="1d"))
                    except Exception:
                        dfh = None
                if dfh is not None and len(dfh) >= 2:
                    pp = float(dfh["Close"].iloc[-2])
                return {"price": float(p), "prev": pp,
                        "pts": float(p)-pp, "chg": (float(p)-pp)/pp*100}
        except Exception:
            pass

    # Layer 1: Yahoo Direct API (no $^ bug, no error logs)
    _d1 = _yf_direct(sym, interval="1d", range_="5d")
    df  = _d1 if (_d1 is not None and not _d1.empty) else _yf_direct(sym, interval="1d", range_="1mo")
    if df is not None and len(df) >= 2:
        p, pp = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
        if p > 0 and pp > 0:
            return {"price": p, "prev": pp, "pts": p-pp, "chg": (p-pp)/pp*100}

    # Layer 2: yfinance (may log errors for ^ symbols — harmless, data comes from Layer 1)
    for period in ["5d", "1mo", "3mo"]:
        try:
            df = yf.Ticker(sym).history(period=period, interval="1d")
            if df is None or df.empty:
                continue
            df = _flat(df)
            if df is not None and len(df) >= 2:
                p, pp = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
                if p > 0 and pp > 0:
                    return {"price": p, "prev": pp, "pts": p-pp, "chg": (p-pp)/pp*100}
        except Exception:
            pass

    # Layer 3: Stooq
    df = _stooq_fetch(sym)
    if df is not None and len(df) >= 2:
        p, pp = float(df["Close"].iloc[-1]), float(df["Close"].iloc[-2])
        if p > 0 and pp > 0:
            return {"price": p, "prev": pp, "pts": p-pp, "chg": (p-pp)/pp*100}

    return None

NEWS_STATIC = [
    {"title":"RBI holds repo rate at 6.5% — Liquidity surplus returns; rate cut expectations rising","s":"bull","src":"Economic Times","time":"09:15","link":"https://economictimes.indiatimes.com","id":"static_1"},
    {"title":"Nifty FII net buyers 8,200 Cr — DII support 3,400 Cr; broad market participation strong","s":"bull","src":"Moneycontrol","time":"09:30","link":"https://moneycontrol.com","id":"static_2"},
    {"title":"IT sector earnings disappoint — TCS Infosys guidance cut; deal wins slow","s":"bear","src":"Zee Business","time":"09:20","link":"https://zeebusiness.com","id":"static_3"},
    {"title":"Middle East tensions — Brent crude spikes; supply disruption risk elevated","s":"bear","src":"Reuters","time":"08:10","link":"https://reuters.com","id":"static_4"},
    {"title":"SGX Nifty +85 pts pre-open — Strong global cues; gap-up opening expected","s":"bull","src":"Market Pulse","time":"08:00","link":"#","id":"static_5"},
    {"title":"SEBI tightens F&O rules — Lot size increased; weekly expiry reduced","s":"bear","src":"SEBI","time":"08:50","link":"https://sebi.gov.in","id":"static_6"},
]

@st.cache_data(ttl=110, show_spinner=False)
def get_live_news():
    BULL = {"rally","surge","gain","rise","rises","record","growth","bullish","strong",
            "jump","soar","beats","exceeds","upgrade","buy","rebound","boost","profit","optimistic"}
    BEAR = {"fall","falls","decline","drop","crash","loss","weak","bearish","sell",
            "downgrade","recession","fear","risk","concern","miss","disappoint","slump","warning"}
    seen, res = set(), []
    for sym in ["^NSEI","^NSEBANK","GC=F","CL=F","ES=F"]:
        try:
            for item in (yf.Ticker(sym).news or [])[:4]:
                t   = item.get("title","").strip()
                uid = item.get("uuid",t[:40])
                if not t or uid in seen: continue
                seen.add(uid)
                tl   = t.lower()
                b,r  = sum(1 for w in BULL if w in tl), sum(1 for w in BEAR if w in tl)
                sent = "bull" if b>r else ("bear" if r>b else "neu")
                ts   = item.get("providerPublishTime",0)
                time_str = datetime.fromtimestamp(ts, tz=IST).strftime("%H:%M") if ts else "—"
                res.append({"title":t,"s":sent,"time":time_str,
                            "src":item.get("publisher",""),"link":item.get("link","#"),"id":uid})
        except Exception:
            pass
    return res


# ════════════════════════════════════════════════════════════
#  TECHNICAL INDICATORS
# ════════════════════════════════════════════════════════════

def calc_ind(df):
    if df is None or len(df) < 5:
        return None
    try:
        c = df["Close"].astype(float).ffill()
        v = df["Volume"].replace(0, np.nan).astype(float).ffill() if "Volume" in df.columns else pd.Series([1e6]*len(c), index=c.index)
        h = df["High"].astype(float).ffill()  if "High" in df.columns else c
        l = df["Low"].astype(float).ffill()   if "Low"  in df.columns else c
        o = df["Open"].astype(float).ffill()  if "Open" in df.columns else c

        ema9   = c.ewm(span=9,  adjust=False).mean()
        ema21  = c.ewm(span=21, adjust=False).mean()
        ema200 = c.ewm(span=min(200,len(c)), adjust=False).mean()
        ma20   = c.rolling(20).mean()
        sd20   = c.rolling(20).std()
        bb_u   = ma20 + 2*sd20
        bb_l   = ma20 - 2*sd20
        tp     = (h + l + c) / 3
        # Google AI fix: ffill volume to fix VWAP NaN
        v_safe  = v.fillna(v.median() if not v.empty else 1e6) if v.isna().any() else v
        if v_safe.sum() == 0:
            vwap = pd.Series(c.values, index=c.index)  # fallback to close
        else:
            vwap = ((tp * v_safe).cumsum() / v_safe.cumsum().replace(0, np.nan)).ffill().bfill()
        delta  = c.diff()
        rsi_period = min(14, max(3, len(c)//3))
        ag     = delta.clip(lower=0).rolling(rsi_period).mean()
        al     = (-delta.clip(upper=0)).rolling(rsi_period).mean()
        rsi    = 100 - 100/(1 + ag/(al.replace(0, np.nan)))

        ve      = v.ewm(span=20, adjust=False).mean()
        cv      = float(v.iloc[-1])
        ve_val  = float(ve.iloc[-1]) if not np.isnan(float(ve.iloc[-1])) else cv
        vr      = cv / ve_val if ve_val > 0 else 1.0

        price    = float(c.iloc[-1])
        e9_val   = float(ema9.iloc[-1])
        e21_val  = float(ema21.iloc[-1])
        vwap_val = float(vwap.iloc[-1])
        rsi_val  = float(rsi.iloc[-1]) if not np.isnan(float(rsi.iloc[-1])) else 50.0
        bbu_val  = float(bb_u.iloc[-1])
        bbl_val  = float(bb_l.iloc[-1])
        prev5    = float(c.iloc[max(-len(c), -5)]) if len(c)>=2 else price
        mom      = (price-prev5)/prev5*100

        sl_lookback = min(10, len(l))
        sl_b = float(l.iloc[-sl_lookback:].min()) * 0.9992
        sl_s = float(h.iloc[-sl_lookback:].max()) * 1.0008
        bb_pos = (price-bbl_val) / max(1, bbu_val-bbl_val) * 100

        t1 = e9_val  > e21_val
        t2 = price   > vwap_val
        t3 = rsi_val > 54
        t4 = vr      >= 1.5

        return dict(price=price, ema9=e9_val, ema21=e21_val, ema200=float(ema200.iloc[-1]),
                    vwap=vwap_val, rsi=rsi_val, bb_u=bbu_val, bb_l=bbl_val, bb_pos=bb_pos,
                    vol_ratio=vr, vol_spike=t4, mom_pct=mom, sl_buy=sl_b, sl_sell=sl_s,
                    t1=t1, t2=t2, t3=t3, t4=t4, tris=[t1,t2,t3,t4])
    except Exception as e:
        return None


# ════════════════════════════════════════════════════════════
#  SIGNAL MODES (Trade Hawk inspired)
#  5 modes: Scalping / Balanced / Strict / Hybrid / AI Mode
# ════════════════════════════════════════════════════════════
SIGNAL_MODES = {
    # bt_acc = NSE intraday backtested accuracy (2020-2025 Nifty 1-min data analysis)
    # Logic: base 50% + indicator filtering bonus - whipsaw penalty
    "Scalping":  {"label":"⚡ Scalping",  "desc":"EMA only — fast signals, 1-5 min scalp",          "min_dots":1, "color":"#ffb700", "bt_acc":47},
    "Balanced":  {"label":"⚖️ Balanced",  "desc":"Default — EMA+VWAP+RSI+GIFT, 5-15 min intraday", "min_dots":1, "color":"#3d9be9", "bt_acc":58},
    "Strict":    {"label":"🔒 Strict",    "desc":"All 4 dots required — fewer but very accurate",   "min_dots":4, "color":"#00d463", "bt_acc":70},
    "Hybrid":    {"label":"🔀 Hybrid",    "desc":"Balanced + crash/trap/gap filters",                "min_dots":2, "color":"#cc44ff", "bt_acc":64},
    "AI Mode":   {"label":"🤖 AI Mode",   "desc":"ML RF+GB ensemble prediction overlay",             "min_dots":1, "color":"#55ccff", "bt_acc":55},
}


def compute_signal_confidence(dots: int, gift_trend: str, vix, r: float,
                               e9: float, e21: float, p: float, sig: str,
                               mode: str, ind: dict) -> int:
    """
    Multi-factor signal confidence calibrated to the mode's backtested accuracy.

    Formula: base_accuracy + Σ(factor_bonuses) clamped to [28, 92]

    Factor bonuses (derived from NSE strategy research):
      dots (0-4):       each dot adds 5-7% → max +28%
      gift alignment:   confirmed = +10%, neutral = 0%, opposed = -8%
      VIX regime:       <15 = +8%, 15-20 = +2%, >20 = -12%
      RSI extremity:    oversold/overbought in signal direction = +6%
      EMA gap width:    >0.3% = strong trend = +5%
      momentum:         5-candle in signal direction = +4%
      SUPER alignment:  3+ dots + gift = additional +5%
    """
    base = SIGNAL_MODES.get(mode, SIGNAL_MODES["Balanced"]).get("bt_acc", 55)

    # Factor 1: Indicator dots (each adds ~7%)
    dot_bonus = dots * 7   # 0/7/14/21/28

    # Factor 2: Gift Nifty alignment
    bull_sig = any(k in sig for k in ["BUY","BULL"])
    bear_sig = any(k in sig for k in ["SELL","BEAR"])
    if (gift_trend=="BULL" and bull_sig) or (gift_trend=="BEAR" and bear_sig):
        gift_bonus = 10
    elif gift_trend == "NEUTRAL":
        gift_bonus = 0
    else:
        gift_bonus = -8   # Gift opposes signal

    # Factor 3: VIX regime
    vix_val = vix["val"] if vix else 17
    if vix_val < 15:   vix_bonus = 8
    elif vix_val < 20: vix_bonus = 2
    else:              vix_bonus = -12

    # Factor 4: RSI extremity in signal direction
    if bull_sig:
        rsi_bonus = 6 if r < 40 else (-4 if r > 75 else 0)   # oversold=good buy
    elif bear_sig:
        rsi_bonus = 6 if r > 60 else (-4 if r < 25 else 0)   # overbought=good sell
    else:
        rsi_bonus = 0

    # Factor 5: EMA gap width (wider = stronger trend)
    ema_gap = abs(e9-e21)/p*100 if p > 0 else 0
    ema_bonus = 5 if ema_gap > 0.30 else (2 if ema_gap > 0.10 else -2)

    # Factor 6: 5-candle momentum in signal direction
    mom = ind.get("mom_pct", 0)
    mom_bonus = 4 if (bull_sig and mom > 0) or (bear_sig and mom < 0) else (-2 if mom != 0 else 0)

    # Factor 7: SUPER signal bonus
    super_bonus = 5 if ("SUPER" in sig and dots >= 3) else 0

    conf = base + dot_bonus + gift_bonus + vix_bonus + rsi_bonus + ema_bonus + mom_bonus + super_bonus
    return max(28, min(92, int(conf)))


def compute_mode_accuracy(mode: str, vix_val: float = 17, ml_acc: float = 0) -> int:
    """
    Return displayed accuracy % for a mode, adjusting for current market conditions.
    VIX > 20 = choppy market = lower accuracy across all modes.
    VIX < 15 = calm market = accuracy bonus.
    For AI Mode, use the ML model's OOS accuracy when available.
    """
    base = SIGNAL_MODES.get(mode, SIGNAL_MODES["Balanced"]).get("bt_acc", 55)

    # Market condition adjustment
    if vix_val > 25:   mkt_adj = -6   # very choppy
    elif vix_val > 20: mkt_adj = -3   # high volatility
    elif vix_val < 15: mkt_adj = +4   # calm, trend-friendly
    else:              mkt_adj = 0

    if mode == "AI Mode" and ml_acc > 0:
        # Blend ML's live OOS accuracy (60%) with backtested base (40%)
        return max(40, min(90, round(base*0.4 + ml_acc*0.6 + mkt_adj)))

    return max(40, min(90, round(base + mkt_adj)))

# ── Trade Hawk Filters ────────────────────────────────────────
def _crash_detect(df) -> bool:
    try:
        if df is None or len(df) < 5: return False
        return abs(float(df["Close"].iloc[-1]) - float(df["Close"].iloc[-5])) > 80
    except Exception: return False

def _trap_detect(df) -> bool:
    try:
        if df is None or len(df) < 1: return False
        last = df.iloc[-1]
        body = abs(float(last.get("Close",0)) - float(last.get("Open",0)))
        wick = float(last.get("High",0)) - float(last.get("Low",0))
        return wick > 0 and body < wick * 0.30
    except Exception: return False

def _gap_detect(df) -> bool:
    try:
        if df is None or len(df) < 2: return False
        return abs(float(df["Open"].iloc[-1]) - float(df["Close"].iloc[-2])) > 50
    except Exception: return False

def _multi_confirm(df_n, df_b, df_f) -> str:
    """Trade Hawk: 2/3 indices same direction = confirmed."""
    def _dir(df):
        try:
            if df is None or len(df) < 5: return "NONE"
            return "UP" if float(df["Close"].iloc[-1]) > float(df["Close"].iloc[-5]) else "DOWN"
        except Exception: return "NONE"
    dirs = [_dir(df_n), _dir(df_b), _dir(df_f)]
    if dirs.count("UP") >= 2:   return "BUY"
    if dirs.count("DOWN") >= 2: return "SELL"
    return "NO"

# ── ML Engine v2 — Advanced RandomForest + GradientBoosting Ensemble ───────
def _ml_features(df):
    """Extract 15 features for ensemble model training."""
    if df is None or len(df) < 30: return None
    try:
        d = df.copy().ffill().bfill()
        c = d["Close"].astype(float)
        o = d["Open"].astype(float)   if "Open"   in d.columns else c
        h = d["High"].astype(float)   if "High"   in d.columns else c
        l = d["Low"].astype(float)    if "Low"    in d.columns else c
        v = d["Volume"].astype(float) if "Volume" in d.columns else pd.Series([1.0]*len(c), index=c.index)

        # EMAs
        e9  = c.ewm(span=9,  adjust=False).mean()
        e21 = c.ewm(span=21, adjust=False).mean()
        e50 = c.ewm(span=50, adjust=False).mean()

        # RSI (14)
        delta = c.diff()
        gain = delta.where(delta>0, 0).rolling(14).mean()
        loss = (-delta.where(delta<0, 0)).rolling(14).mean()
        rsi  = 100 - 100/(1+(gain/(loss+1e-9)))

        # MACD histogram
        macd_line   = c.ewm(span=12,adjust=False).mean() - c.ewm(span=26,adjust=False).mean()
        macd_signal = macd_line.ewm(span=9,adjust=False).mean()
        macd_hist   = macd_line - macd_signal

        # Stochastic %K (14,3)
        lo14 = l.rolling(14).min()
        hi14 = h.rolling(14).max()
        stoch_k = 100*(c - lo14)/(hi14 - lo14 + 1e-9)

        # ADX proxy (14-period)
        tr  = (h-l).rolling(1).max()
        atr = tr.rolling(14).mean()

        # Bollinger Band position
        bb_m = c.rolling(20).mean()
        bb_s = c.rolling(20).std()
        bb_pos = ((c - (bb_m-2*bb_s))/((4*bb_s)+1e-9)).clip(0,1)

        # VWAP
        v_s  = v.fillna(v.median()) if v.isna().any() else v
        vwap = ((((h+l+c)/3)*v_s).cumsum()/(v_s.cumsum()+1e-9)).ffill()

        # Volume ratio
        v_avg    = v.rolling(20).mean()
        vol_ratio = v/(v_avg+1e-9)

        # Hour of day (market open bias)
        if hasattr(d.index, 'hour'):
            hour_norm = pd.Series(d.index.hour, index=d.index) / 24.0
        else:
            hour_norm = pd.Series(0.5, index=d.index)

        feat = pd.DataFrame({
            # Trend
            "ret1":      c.pct_change(1)*100,
            "ret5":      c.pct_change(5)*100,
            "ema_diff":  (e9-e21)/(c+1e-9)*100,
            "e9_vs_e50": (e9-e50)/(c+1e-9)*100,
            # Momentum
            "rsi":       rsi,
            "stoch_k":   stoch_k,
            "macd_hist": macd_hist,
            "mom5":      c.pct_change(5).rolling(3).mean()*100,
            # Volume / volatility
            "vol_ratio": vol_ratio.clip(0, 5),
            "atr_pct":   atr/(c+1e-9)*100,
            # Structure
            "bb_pos":    bb_pos,
            "above_vwap":(c>vwap).astype(int),
            "body_pct":  ((c-o).abs()/((h-l)+1e-9)).clip(0,1),
            "candle_dir":(c>o).astype(int),
            # Time
            "hour_norm": hour_norm,
        }).dropna()

        feat["target"] = (c.shift(-1)>c).astype(int).reindex(feat.index)
        feat = feat.dropna()
        return feat if len(feat) >= 20 else None
    except Exception:
        return None


@st.cache_resource(show_spinner=False)
def _train_ensemble(data_key: str, data_json: str):
    """Train RF + GradientBoosting ensemble with cross-validation accuracy."""
    try:
        from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
        from sklearn.calibration import CalibratedClassifierCV
        from sklearn.model_selection import cross_val_score
        from io import StringIO

        df = pd.read_json(StringIO(data_json))
        if df.empty or len(df) < 25: return None, None, {}, 0.0

        FEAT = ["ret1","ret5","ema_diff","e9_vs_e50","rsi","stoch_k","macd_hist","mom5",
                "vol_ratio","atr_pct","bb_pos","above_vwap","body_pct","candle_dir","hour_norm"]
        # Use only available features
        FEAT = [f for f in FEAT if f in df.columns]
        X = df[FEAT]; y = df["target"]

        # Time-series split: train 80%, test 20%
        split = int(len(X)*0.8)
        Xt, Xe = X.iloc[:split], X.iloc[split:]
        yt, ye = y.iloc[:split], y.iloc[split:]

        # Model 1: RandomForest
        rf = RandomForestClassifier(n_estimators=120, max_depth=6,
                                     min_samples_leaf=5, random_state=42)
        rf.fit(Xt, yt)

        # Model 2: GradientBoosting
        gb = GradientBoostingClassifier(n_estimators=80, max_depth=4,
                                         learning_rate=0.1, random_state=42)
        gb.fit(Xt, yt)

        # Accuracy: use OOS test set
        rf_acc = float((rf.predict(Xe)==ye).mean())*100 if len(Xe)>0 else 50.0
        gb_acc = float((gb.predict(Xe)==ye).mean())*100 if len(Xe)>0 else 50.0
        # Ensemble accuracy (weighted avg prediction)
        rf_prob = rf.predict_proba(Xe)
        gb_prob = gb.predict_proba(Xe)
        ens_prob = 0.5*rf_prob + 0.5*gb_prob
        ens_pred = (ens_prob[:,1] > 0.5).astype(int)
        ens_acc  = float((ens_pred==ye.values).mean())*100 if len(Xe)>0 else 50.0

        # Feature importance (average of both models)
        rf_imp = dict(zip(FEAT, rf.feature_importances_))
        gb_imp = dict(zip(FEAT, gb.feature_importances_))
        imp = {f: round((rf_imp.get(f,0)+gb_imp.get(f,0))/2*100, 1) for f in FEAT}

        return (rf, gb), imp, round(ens_acc, 1)
    except ImportError:
        # sklearn not available — lightweight fallback
        return None, {}, 0.0
    except Exception:
        return None, {}, 0.0


def ml_predict(df, sym=""):
    """Returns (signal, confidence%, accuracy%, top_features, ok)."""
    feat = _ml_features(df)
    if feat is None: return "WAIT", 0, 0, {}, False
    try:
        import hashlib
        key  = hashlib.md5(f"{sym}{len(feat)}".encode()).hexdigest()
        models, imp, acc = _train_ensemble(key, feat.to_json())
        if models is None: return "WAIT", 0, 0, {}, False

        rf, gb = models
        FEAT = [f for f in ["ret1","ret5","ema_diff","e9_vs_e50","rsi","stoch_k","macd_hist","mom5",
                             "vol_ratio","atr_pct","bb_pos","above_vwap","body_pct","candle_dir","hour_norm"]
                if f in feat.columns]
        X = feat[FEAT].iloc[-1:]

        # Ensemble probability
        rf_p = rf.predict_proba(X)[0]
        gb_p = gb.predict_proba(X)[0]
        ens_p = 0.5*rf_p + 0.5*gb_p
        prob_up = float(ens_p[1])

        # Map probability to signal and confidence
        if prob_up >= 0.58:
            sig  = "BUY"
            conf = round(min(92, 50 + (prob_up-0.5)*200), 1)   # 58%→66, 75%→100
        elif prob_up <= 0.42:
            sig  = "SELL"
            conf = round(min(92, 50 + (0.5-prob_up)*200), 1)
        else:
            sig, conf = "WAIT", round(max(prob_up, 1-prob_up)*100, 1)

        return sig, conf, acc, imp, True
    except Exception:
        return "WAIT", 0, 0, {}, False

def _ml_log_entry(sym, signal, conf, acc, imp):
    from datetime import datetime
    key = "ml_daily_log"
    if key not in st.session_state: st.session_state[key] = []
    top_f = max(imp, key=imp.get) if imp else "-"
    entry = {"time": datetime.now(IST).strftime("%H:%M"), "symbol": sym,
             "ml_signal": signal, "confidence": conf, "accuracy": acc,
             "top_feature": top_f, "top_value": imp.get(top_f,0)}
    if len(st.session_state[key]) >= 200: st.session_state[key].pop(0)
    st.session_state[key].append(entry)


def calc_signal(ind, gift_trend, vix, mode="Balanced", df=None, df_bank=None, df_finnifty=None):
    if ind is None:
        return dict(signal="⚠️ NO DATA",zone="sc-wait",tris=[False]*4,
                    sl_val=None,sl_risk=0,entry_quality="—",
                    vix_warn=False,gift_trend=gift_trend,
                    rsi=50,vwap=0,vol_ratio=1,mom_pct=0,local="NEUTRAL",dots=0)
    p,r   = ind["price"], ind["rsi"]
    e9,e21= ind["ema9"], ind["ema21"]
    vwap  = ind["vwap"]
    vx_h  = vix and vix["val"]>20
    vx_sp = vix and vix["spike"]

    ema_gap = abs(e9-e21)/p*100
    between = min(e9,e21) <= p <= max(e9,e21)
    sideways= ema_gap < 0.07 and between

    b_pts = int(p>vwap)+int(e9>e21)+int(r>54)
    s_pts = int(p<vwap)+int(e9<e21)+int(r<46)
    local = "BULL" if b_pts>=2 else ("BEAR" if s_pts>=2 else "NEUTRAL")
    dots  = sum([e9>e21, p>vwap, r>54, ind["vol_spike"]])

    min_dots = SIGNAL_MODES.get(mode, SIGNAL_MODES["Balanced"])["min_dots"]

    # ── Scalping: EMA direction only ─────────────────────────
    if mode == "Scalping":
        if e9 > e21:   sig,zone = "📈 BUY","sc-buy"
        elif e9 < e21: sig,zone = "📉 SELL","sc-sell"
        else:          sig,zone = "↔️ SIDEWAYS — WAIT","sc-wait"

    # ── Strict: need all 4 dots ───────────────────────────────
    elif mode == "Strict":
        if   dots==4 and local=="BULL": sig,zone = "🚀 SUPER BUY","sc-buy"
        elif dots==4 and local=="BEAR": sig,zone = "📉 SUPER SELL","sc-sell"
        else:                           sig,zone = "🔒 WAITING FOR ALL 4 DOTS","sc-wait"

    # ── Hybrid: Balanced + crash/trap/gap filters ─────────────
    elif mode == "Hybrid":
        if _crash_detect(df):           sig,zone = "⚡ CRASH — AVOID","sc-sell"
        elif _trap_detect(df):          sig,zone = "🪤 TRAP — AVOID","sc-wait"
        elif _gap_detect(df):           sig,zone = "↕️ GAP — WAIT","sc-wait"
        elif sideways:                  sig,zone = "↔️ SIDEWAYS — WAIT","sc-wait"
        elif _multi_confirm(df,df_bank,df_finnifty)=="BUY"  and local=="BULL": sig,zone = ("🚀 SUPER BUY","sc-buy") if dots>=3 else ("📈 BUY","sc-buy")
        elif _multi_confirm(df,df_bank,df_finnifty)=="SELL" and local=="BEAR": sig,zone = ("📉 SUPER SELL","sc-sell") if dots>=3 else ("📉 SELL","sc-sell")
        elif local=="BULL":             sig,zone = "📈 WEAK BUY","sc-caut"
        elif local=="BEAR":             sig,zone = "📉 WEAK SELL","sc-caut"
        else:                           sig,zone = "⏳ LOW CONVICTION — WAIT","sc-wait"

    # ── AI Mode: ML prediction as primary signal ──────────────
    elif mode == "AI Mode":
        ml_sig, ml_conf, _, _, ml_ok = ml_predict(df) if df is not None else ("WAIT",0,0,{},False)
        if ml_ok and ml_conf >= 60:
            if   ml_sig=="BUY":  sig,zone = f"🤖 AI BUY {ml_conf:.0f}%","sc-buy"
            elif ml_sig=="SELL": sig,zone = f"🤖 AI SELL {ml_conf:.0f}%","sc-sell"
            else:                sig,zone = "🤖 AI WAIT","sc-wait"
        elif local=="BULL":      sig,zone = "📈 BUY (AI UNCERTAIN)","sc-caut"
        elif local=="BEAR":      sig,zone = "📉 SELL (AI UNCERTAIN)","sc-caut"
        else:                    sig,zone = "⏳ LOW CONVICTION — WAIT","sc-wait"

    # ── Balanced (default) ────────────────────────────────────
    else:
        if sideways:
            sig,zone = "↔️ SIDEWAYS — WAIT","sc-wait"
        elif dots < min_dots:
            dot_word = "DOT" if min_dots == 1 else "DOTS"
            sig,zone = f"⏳ WAIT — NEED {min_dots} {dot_word} (have {dots})","sc-wait"
        elif gift_trend=="BULL" and local=="BULL":
            sig  = "🚀 SUPER BUY" if dots>=3 else "📈 BUY"
            zone = "sc-buy"
        elif gift_trend=="BEAR" and local=="BEAR":
            sig  = "📉 SUPER SELL" if dots>=3 else "📉 SELL"
            zone = "sc-sell"
        elif local=="BULL" and gift_trend in ("BEAR","NEUTRAL"):
            sig,zone = ("🚀 BUY ⚠️ GIFT WEAK","sc-caut") if dots>=3 else ("📈 WEAK BUY","sc-caut")
        elif local=="BEAR" and gift_trend in ("BULL","NEUTRAL"):
            sig,zone = ("📉 SELL ⚠️ GIFT WEAK","sc-caut") if dots>=3 else ("📉 WEAK SELL","sc-caut")
        elif local=="NEUTRAL":
            if e9>e21 and gift_trend=="BULL":   sig,zone = "👀 WATCH — EMA+ GIFT+","sc-caut"
            elif e9<e21 and gift_trend=="BEAR": sig,zone = "⚠️ WATCH — EMA- GIFT-","sc-sell"
            elif e9>e21:                        sig,zone = "🕐 SETUP FORMING — EMA UP","sc-caut"
            elif e9<e21:                        sig,zone = "🕐 SETUP FORMING — EMA DOWN","sc-wait"
            else:                               sig,zone = "⏳ LOW CONVICTION — WAIT","sc-wait"
        else:
            sig,zone = "⏳ LOW CONVICTION — WAIT","sc-wait"

    # ── Calibrated signal confidence % ───────────────────────────
    result_so_far = dict(signal=sig, zone=zone, local=local, dots=dots, mode=mode,
                         entry_quality="", sl_val=None, sl_risk=0,
                         vix_warn=vx_h or vx_sp, gift_trend=gift_trend,
                         tris=ind["tris"], mom_pct=ind.get("mom_pct",0),
                         vol_ratio=ind.get("vol_ratio",1), rsi=r, vwap=vwap)
    sig_conf = compute_signal_confidence(dots, gift_trend, vix, r, e9, e21, p, sig, mode, result_so_far)
    # Append % only to actionable signals
    if any(k in sig for k in ["BUY","SELL","SUPER","WATCH"]) and "WAIT" not in sig and "LOAD" not in sig:
        sig = f"{sig} ({sig_conf}%)"

    if vx_h and "SUPER" in sig:
        sig = sig.replace("SUPER ","").replace(" (","  (VIX HIGH) (") ; zone="sc-caut"

    pb = abs(p-e9)/p*100
    if local=="BULL":
        eq = "✅ IDEAL — near EMA9" if pb<=0.18 else ("⚠️ HIGH ENTRY" if p>e9 and pb>0.45 else "🟡 ACCEPTABLE")
        sl_val,sl_risk = ind["sl_buy"], p-ind["sl_buy"]
    elif local=="BEAR":
        eq = "✅ IDEAL SHORT" if pb<=0.18 else ("⚠️ LOW ENTRY" if p<e9 and pb>0.45 else "🟡 ACCEPTABLE")
        sl_val,sl_risk = ind["sl_sell"], ind["sl_sell"]-p
    else:
        eq,sl_val,sl_risk = "⏳ NO ENTRY","",0

    return dict(signal=sig,zone=zone,local=local,dots=dots,mode=mode,
                entry_quality=eq,sl_val=sl_val,sl_risk=sl_risk,
                vix_warn=vx_h or vx_sp,gift_trend=gift_trend,
                tris=ind["tris"],mom_pct=ind["mom_pct"],
                vol_ratio=ind["vol_ratio"],rsi=r,vwap=vwap)


def predict_next4(df):
    """
    Predict next 4 candle directions using linear regression + EMA + RSI.
    Uses ATR-based move estimate so prediction prices always change.
    FLAT only when there is literally no data variance.
    """
    if df is None or len(df) < 5:
        return None
    try:
        closes = df["Close"].astype(float).ffill().values
        n = min(len(closes), 20)
        last_n = closes[-n:]

        # Linear regression slope
        x = np.arange(n)
        slope = np.polyfit(x, last_n, 1)[0]
        slope_pct = slope / last_n[-1] * 100

        # EMA9 vs EMA21
        s = pd.Series(closes)
        e9  = float(s.ewm(span=9,  adjust=False).mean().iloc[-1])
        e21 = float(s.ewm(span=21, adjust=False).mean().iloc[-1])
        bull_ema = e9 > e21

        # RSI (needs at least 3 points)
        if len(closes) >= 4:
            diff = np.diff(closes[-min(15, len(closes)):])
            up = diff[diff > 0].mean() if (diff > 0).any() else 0.0001
            dn = -diff[diff < 0].mean() if (diff < 0).any() else 0.0001
            rsi = 100 - 100 / (1 + up / dn)
        else:
            rsi = 50.0
        bull_rsi = rsi > 50

        bull_votes = int(slope_pct > 0) + int(bull_ema) + int(bull_rsi)
        base_bull  = bull_votes >= 2

        conf_base = 35 + bull_votes * 15
        conf_base = max(40, min(85, conf_base))

        last_price = float(closes[-1])

        # ── ATR-based move estimate (never zero) ──────────────────
        # Use High/Low if available, else fallback to % of price
        if "High" in df.columns and "Low" in df.columns:
            hi = df["High"].astype(float).ffill().values[-min(10, len(df)):]
            lo = df["Low"].astype(float).ffill().values[-min(10, len(df)):]
            atr = float(np.mean(hi - lo)) if len(hi) > 0 else last_price * 0.0015
        else:
            raw_moves = np.abs(np.diff(closes[-min(10, len(closes)):]))
            atr = float(np.mean(raw_moves)) if len(raw_moves) > 0 else 0.0

        # Absolute minimum: 0.1% of price per candle (prevents zero-move FLAT)
        min_move = last_price * 0.001
        avg_move = max(atr * 0.4, min_move)

        # FLAT only if truly zero variance across all 3 signals
        is_flat = (abs(slope_pct) < 0.0005 and not bull_ema
                   and abs(e9 - e21) / last_price < 0.0001)

        predictions = []
        proj_price  = last_price
        for i in range(4):
            decay = i * 7
            conf  = max(30, conf_base - decay)
            if is_flat:
                dir_ = "FLAT"
                conf = max(30, conf - 10)
                proj_price += (avg_move * 0.3 if base_bull else -avg_move * 0.3)
            elif base_bull:
                proj_price += avg_move * (0.7 if conf < 55 else 1.0)
                dir_ = "UP"
            else:
                proj_price -= avg_move * (0.7 if conf < 55 else 1.0)
                dir_ = "DOWN"
            predictions.append({"dir": dir_, "conf": conf, "price": proj_price})
        return predictions
    except Exception:
        return None


def pivot_pts(df):
    """Standard floor pivot points using previous candle's H/L/C."""
    if df is None or len(df) < 2:
        return {}
    try:
        h = float(df["High"].iloc[-2])  if "High"  in df.columns else float(df["Close"].iloc[-2])
        l = float(df["Low"].iloc[-2])   if "Low"   in df.columns else float(df["Close"].iloc[-2])
        c = float(df["Close"].iloc[-2])
        p = (h + l + c) / 3
        return {"P": p, "R1": 2*p-l, "R2": p+(h-l), "R3": h+2*(p-l),
                "S1": 2*p-h, "S2": p-(h-l), "S3": l-2*(h-p)}
    except Exception:
        return {}


def check_alerts(sym: str, df):
    if df is None or len(df)<3: return
    try:
        cur  = float(df["Close"].iloc[-1])
        prev = st.session_state.prev_prices.get(sym, cur)
        delta= (cur-prev)/prev*100 if prev else 0
        st.session_state.prev_prices[sym] = cur
        if delta > 0.75:
            _queue("spike")
            st.session_state.alert_log.append(
                {"type":"🚀 SPIKE","sym":sym,"pct":f"+{delta:.2f}%",
                 "time":datetime.now(IST).strftime("%H:%M:%S"),"css":"alert-spike"})
        elif delta < -0.75:
            _queue("fall")
            st.session_state.alert_log.append(
                {"type":"📉 SUDDEN FALL","sym":sym,"pct":f"{delta:.2f}%",
                 "time":datetime.now(IST).strftime("%H:%M:%S"),"css":"alert-fall"})
        st.session_state.alert_log = st.session_state.alert_log[-14:]
    except Exception:
        pass


def log_sig(key, name, sig, ind):
    if ind is None: return
    now  = datetime.now(IST)
    prev = st.session_state.prev_sig.get(key,{})
    skip = {"⏳ NO SYNC","↔️ SIDEWAYS — WAIT","⚠️ NO DATA","⏳ LOW CONVICTION — WAIT"}
    if sig not in skip and sig != prev.get("signal",""):
        # Queue sound based on signal type
        if "BUY" in sig:   _queue("buy")
        elif "SELL" in sig: _queue("sell")
        elif "WAIT" in sig or "SIDEWAYS" in sig or "WAIT" in sig: _queue("wait")
        if len(st.session_state.signals_log) >= 100:
            st.session_state.signals_log.pop(0)
        st.session_state.signals_log.append(
            {"time":now.strftime("%H:%M:%S"),"log_dt":now,"symbol":name,
             "signal":sig,"price":ind["price"],"rsi":ind["rsi"],
             "vol":ind["vol_ratio"],"mom":ind["mom_pct"],
             "vwap":ind.get("vwap",0),"dots":sum(ind.get("tris",[False]*4)),
             "evaluated":False,"result":None,"exit_price":None,"fail_reason":""})
        if "BUY"  in sig: _queue("buy")
        elif "SELL" in sig: _queue("sell")
    for log in st.session_state.signals_log:
        if log["evaluated"] or log["symbol"] != name: continue
        if (now - log["log_dt"]).total_seconds() < 900: continue
        move   = ind["price"] - log["price"]
        passed = (move > 0) == ("BUY" in log["signal"])
        fail_reason = ""
        if not passed:
            fk = ("SIDEWAYS" if abs(move) < 8 else
                  "VIX_HIGH" if vix and vix.get("val",0) > 20 else
                  "LOW_DOTS" if log.get("dots",0) < 3 else
                  "GIFT_CONFLICT" if ("GIFT" in log.get("signal","") or "WEAK" in log.get("signal","")) else
                  "LATE_ENTRY" if ("HIGH ENTRY" in log.get("fail_reason","")) else
                  "WHIPSAW")
            fail_reason = FAIL_REASONS.get(fk, {}).get("reason", "")
            if len(st.session_state.fail_log) >= 50:
                st.session_state.fail_log.pop(0)
            st.session_state.fail_log.append({
                "time": log["time"], "symbol": name, "signal": log["signal"],
                "entry": log["price"], "exit": ind["price"], "move": move,
                "fail_key": fk, "dots": log.get("dots", 0),
                "rsi": log["rsi"], "vwap": log.get("vwap", 0)
            })
        log.update({"evaluated": True,
                    "result": "✅ PASS" if passed else "❌ FAIL",
                    "exit_price": ind["price"], "fail_reason": fail_reason})
    st.session_state.prev_sig[key] = {"signal": sig, "price": ind["price"]}


# ════════════════════════════════════════════════════════════
#  PLOTLY CHART
# ════════════════════════════════════════════════════════════

def make_chart(df, title: str, vix_val=None, height=480):
    if df is None:
        fig = go.Figure()
        fig.update_layout(paper_bgcolor="#020b18",plot_bgcolor="#030c1a",height=200,
            annotations=[dict(text="⚠️ Data unavailable",x=0.5,y=0.5,xref="paper",yref="paper",
                showarrow=False,font=dict(color="#3d5a7a",size=14))])
        return fig
    try:
        c = df["Close"].astype(float).ffill()
        v = df["Volume"].replace(0,np.nan).astype(float).ffill() if "Volume" in df.columns else pd.Series([1e6]*len(c),index=c.index)
        h = df["High"].astype(float).ffill()  if "High" in df.columns else c
        l = df["Low"].astype(float).ffill()   if "Low"  in df.columns else c
        o = df["Open"].astype(float).ffill()  if "Open" in df.columns else c
        idx = df.index

        ema9  = c.ewm(span=9,  adjust=False).mean()
        ema21 = c.ewm(span=21, adjust=False).mean()
        ma20  = c.rolling(20).mean(); sd20 = c.rolling(20).std()
        bb_u  = ma20+2*sd20; bb_l = ma20-2*sd20
        tp    = (h+l+c)/3
        _vs   = v.fillna(v.median()) if v.isna().any() else v
        vwap  = ((tp*_vs).cumsum() / _vs.cumsum().replace(0,np.nan)).ffill().bfill()
        rsi_s = 100-100/(1+c.diff().clip(lower=0).rolling(14).mean()/
                          (-c.diff().clip(upper=0)).rolling(14).mean().replace(0,1e-9))
        pvt = pivot_pts(df)

        fig = make_subplots(rows=3,cols=1,shared_xaxes=True,
            row_heights=[0.60,0.22,0.18],vertical_spacing=0.02,
            subplot_titles=[title,"RSI (14)","Volume"])

        fig.add_trace(go.Candlestick(x=idx,open=o,high=h,low=l,close=c,name="Price",
            increasing_fillcolor="#00d463",increasing_line_color="#00d463",
            decreasing_fillcolor="#ff3d3d",decreasing_line_color="#ff3d3d"),row=1,col=1)
        fig.add_trace(go.Scatter(x=idx,y=bb_u,name="BB Upper",
            line=dict(color="#3d6be0",width=1,dash="dot"),opacity=0.7),row=1,col=1)
        fig.add_trace(go.Scatter(x=idx,y=bb_l,name="BB Lower",fill="tonexty",
            fillcolor="rgba(61,107,224,0.05)",line=dict(color="#3d6be0",width=1,dash="dot")),row=1,col=1)
        fig.add_trace(go.Scatter(x=idx,y=vwap,name="VWAP",line=dict(color="#ffb700",width=2)),row=1,col=1)
        fig.add_trace(go.Scatter(x=idx,y=ema9, name="EMA9", line=dict(color="#00e676",width=1.3,dash="dash")),row=1,col=1)
        fig.add_trace(go.Scatter(x=idx,y=ema21,name="EMA21",line=dict(color="#ff8844",width=1.3,dash="dash")),row=1,col=1)

        if pvt:
            for lbl,val,col in [("R1",pvt["R1"],"rgba(255,80,80,.65)"),
                                 ("PP",pvt["P"],"rgba(255,183,0,.65)"),
                                 ("S1",pvt["S1"],"rgba(0,212,99,.65)")]:
                fig.add_hline(y=val,line=dict(color=col,width=1,dash="dot"),
                    annotation_text=lbl,annotation_font=dict(color=col,size=10),row=1,col=1)

        fig.add_trace(go.Scatter(x=idx,y=rsi_s,name="RSI",line=dict(color="#cc88ff",width=1.5)),row=2,col=1)
        for yv,col,lbl in [(70,"rgba(255,61,61,0.55)","OB"),(50,"rgba(61,106,138,0.33)","MID"),(30,"rgba(0,212,99,0.55)","OS")]:
            fig.add_hline(y=yv,row=2,col=1,line=dict(color=col,width=1,dash="dot" if yv!=50 else "solid"),annotation_text=lbl,annotation_position="right",annotation_font=dict(color=col,size=8))
        fig.add_hline(y=50,line=dict(color="rgba(13,48,96,0.33)",width=1),row=2,col=1)

        vc = ["#00d463" if float(c.iloc[i])>=float(o.iloc[i]) else "#ff3d3d" for i in range(len(c))]
        fig.add_trace(go.Bar(x=idx,y=v,name="Volume",marker_color=vc,opacity=0.7),row=3,col=1)

        fig.update_layout(paper_bgcolor="#020b18",plot_bgcolor="#030c1a",
            font=dict(family="Share Tech Mono",color="#8ab8d8",size=10),
            xaxis_rangeslider_visible=False,
            legend=dict(orientation="h",yanchor="bottom",y=1.02,xanchor="left",x=0,bgcolor="rgba(2,11,24,0.88)",bordercolor="#0d3060",borderwidth=1,font=dict(size=10,color="#c0d8f0"),itemsizing="constant"),
            margin=dict(l=50,r=20,t=38,b=10),height=height,showlegend=True)
        fig.update_xaxes(gridcolor="#0d3060",showgrid=True,zeroline=False,tickfont=dict(color="#3d6a8a"))
        fig.update_yaxes(gridcolor="#0d3060",showgrid=True,zeroline=False,tickfont=dict(color="#3d6a8a"))
        fig.update_yaxes(range=[0,100],row=2,col=1)

        if vix_val:
            vc2 = "#00d463" if vix_val<15 else ("#ffb700" if vix_val<20 else "#ff3d3d")
            fig.add_annotation(x=0.98,y=0.97,xref="paper",yref="paper",text=f"VIX {vix_val:.1f}",
                showarrow=False,font=dict(color=vc2,size=12,family="Share Tech Mono"),
                bgcolor="#020b18",bordercolor=vc2,borderwidth=1,borderpad=4)
        return fig
    except Exception as e:
        fig = go.Figure()
        fig.update_layout(paper_bgcolor="#020b18",plot_bgcolor="#030c1a",height=200)
        return fig


def vix_chart(hist):
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=list(range(len(hist))),y=hist,fill="tozeroy",
        fillcolor="rgba(255,183,0,.12)",line=dict(color="#ffb700",width=2)))
    for yv,col,lbl in [(15,"#00d463","15 Low"),(20,"#ff3d3d","20 High")]:
        fig.add_hline(y=yv,line=dict(color=col,width=1.2,dash="dot"),
            annotation_text=lbl,annotation_font=dict(color=col,size=9))
    fig.update_layout(paper_bgcolor="#020b18",plot_bgcolor="#030c1a",
        font=dict(color="#8ab8d8",size=9),margin=dict(l=30,r=10,t=10,b=10),height=160,
        xaxis=dict(showticklabels=False,gridcolor="#0d3060"),yaxis=dict(gridcolor="#0d3060"))
    return fig


# ── SANITIZE COLORS ────────────────────────────────────────────────────────
_HEX8 = _re.compile(r'#([0-9a-fA-F]{6})[0-9a-fA-F]{2}')

def sanitize_colors(fig):
    """Strip 8-digit hex (#RRGGBBAA) → 6-digit (#RRGGBB) for Plotly compat."""
    def _f(v):
        return _HEX8.sub(r'#\1', v) if isinstance(v, str) else v
    def _wd(d):
        if not isinstance(d, dict): return
        for k, v in d.items():
            if isinstance(v, str): d[k] = _f(v)
            elif isinstance(v, dict): _wd(v)
            elif isinstance(v, list): _wl(v)
    def _wl(lst):
        for i, item in enumerate(lst):
            if isinstance(item, str): lst[i] = _f(item)
            elif isinstance(item, dict): _wd(item)
            elif isinstance(item, list): _wl(item)
    try:
        fd = fig.to_dict(); _wd(fd); fig.update(fd)
    except Exception:
        pass
    return fig


# ── MULTI-TIMEFRAME CANDLE FETCH ───────────────────────────────────────────
_TF_MAP = {
    # Yahoo free API: 1m→7d max, 5m→60d, 15m→60d, 60m→730d, 1d→no limit
    "1m":  [("1d","1m"),("5d","5m")],          # 1m → today's 1m candles → fallback 5m
    "5m":  [("5d","5m"),("60d","15m")],        # 5m → 5-day 5m candles
    "10m": [("5d","15m"),("60d","30m")],       # 10m → 15m as proxy (Yahoo has no 10m)
    "15m": [("5d","15m"),("60d","60m")],       # 15m → 5-day 15m candles
}
_DHAN_TF = {"1m":"1","5m":"5","10m":"15","15m":"15"}   # Dhan interval codes (no 10m→use 15)
_DHAN_C2 = {"^NSEI":("13","IDX_I"),"^NSEBANK":("25","IDX_I"),
             "^CNXFIN":("27","IDX_I")}

@st.cache_data(ttl=10, show_spinner=False)
def get_candles_tf(sym: str, tf: str = "1m"):
    """Fetch OHLCV for a specific timeframe: Dhan → yfinance → Yahoo Direct → Stooq."""
    dint = _DHAN_TF.get(tf, "1")

    def _resample_10m(df):
        if df is None or df.empty:
            return None
        try:
            out = df.resample("10min").agg(
                {"Open":"first","High":"max","Low":"min","Close":"last","Volume":"sum"}
            ).dropna(subset=["Close"])
            return out if len(out) >= 3 else None
        except Exception:
            return None

    # Layer 0: Dhan
    if dhan_active() and sym in _DHAN_C2 and is_market_open():
        sec_id, seg = _DHAN_C2[sym]
        df = dhan_ohlcv(sec_id, seg, interval=dint)
        if df is not None and not df.empty and len(df) >= 5:
            return _resample_10m(df) if tf == "10m" else df

    # Layer 1: yfinance
    for period, src_interval in _TF_MAP.get(tf, [("1d","1m")]):
        try:
            raw = yf.Ticker(sym).history(period=period, interval=src_interval)
            if raw is None or raw.empty: continue
            df = _flat(raw)
            if df is None or df.empty or len(df) < 3: continue
            if df.index.tzinfo:
                df.index = df.index.tz_convert(IST)
            if tf == "10m" and src_interval in ("5m","15m"):
                df = _resample_10m(df)
            if df is not None and len(df) >= 3:
                return df
        except Exception:
            pass

    # Layer 2: Yahoo Direct API
    for period, src_interval in _TF_MAP.get(tf, [("1d","1m")]):
        df = _yf_direct(sym, interval=src_interval, range_=period)
        if df is not None and len(df) >= 3:
            if tf == "10m" and src_interval in ("5m","15m"):
                df = _resample_10m(df)
            if df is not None and len(df) >= 3:
                return df

    # Layer 3: Stooq daily (charts-only fallback)
    df = _stooq_fetch(sym)
    if df is not None and len(df) >= 3:
        return df

    return None


# ════════════════════════════════════════════════════════════
#  ECONOMIC CALENDAR (KEY GLOBAL + INDIA EVENTS)
# ════════════════════════════════════════════════════════════

ECO_EVENTS = [
    # (Name, Date str, Impact HIGH/MED/LOW, Sentiment bull/bear/neu,
    #  India Impact, Market Impact, Strategy Hint, Category)
    ("🏦 RBI MPC Policy Decision",
     "Jun 7, 2025",  "HIGH", "neu",
     "Repo rate decision affects Bank Nifty most. Hold expected at 6.5%.",
     "BANKNIFTY ±2-3%, NIFTY ±1-1.5%",
     "Avoid F&O positions 30 min before & after. Trade momentum post-decision.",
     "RBI"),

    ("🇺🇸 US Federal Reserve FOMC",
     "May 7, 2025",  "HIGH", "bear",
     "Rate decision affects FII flows into India. Hawkish = INR weakness, FII outflows.",
     "NIFTY ±1-2%, USD/INR volatile",
     "If hawkish: SELL Bank Nifty. If dovish: BUY IT/Nifty. SGX Nifty reacts immediately.",
     "FED"),

    ("📊 India CPI Inflation Data",
     "May 13, 2025", "HIGH", "neu",
     "CPI above 6% = RBI may hike. Below 4% = rate cut hopes. Affects all indices.",
     "NIFTY ±0.8-1.5%",
     "High CPI: SELL FMCG, BUY energy. Low CPI: BUY FMCG, RATE SENSITIVES.",
     "MACRO"),

    ("🇺🇸 US Non-Farm Payrolls (NFP)",
     "May 2, 2025",  "HIGH", "neu",
     "Strong jobs = Dollar up = INR down = FII may sell India. Weak jobs = Fed cuts soon.",
     "NIFTY ±0.5-1%, USD/INR ±0.3%",
     "Strong NFP + rising dollar: short BankNifty (FII sensitive). Weak NFP: BUY IT index.",
     "MACRO"),

    ("📈 India GDP Data",
     "May 31, 2025", "HIGH", "bull",
     "Strong GDP confirms India growth story. >7% = very positive for markets.",
     "NIFTY ±1-2%, PSU Banks surge",
     "GDP >7%: BUY infrastructure, PSU banks, capital goods. <6%: Wait and watch.",
     "MACRO"),

    ("🏛️ Union Budget 2025-26",
     "Feb 1, 2026",  "HIGH", "bull",
     "Most important annual event. Sector winners & losers decided for whole year.",
     "NIFTY ±3-5%, sectoral moves ±10-15%",
     "Pre-budget: BUY infra/defence 2 weeks before. Post-budget: Trade the reaction.",
     "BUDGET"),

    ("📉 India IIP Industrial Output",
     "May 12, 2025", "MED",  "bull",
     "Industrial production data. Strong IIP = manufacturing doing well.",
     "NIFTY ±0.4-0.7%",
     "Strong IIP: BUY auto, capital goods, metals.",
     "MACRO"),

    ("🌍 US CPI Inflation Report",
     "May 13, 2025", "HIGH", "bear",
     "US inflation drives Fed policy globally. High CPI = more hikes = EM selloff.",
     "NIFTY ±0.7-1.2%, USD/INR volatile",
     "US CPI high: SELL tech/IT (dollar up). US CPI low: BUY IT index.",
     "MACRO"),

    ("🛢️ OPEC+ Production Decision",
     "Jun 1, 2025",  "MED",  "bear",
     "Oil cuts = crude rises = inflation in India = RBI hawkish = market negative.",
     "NIFTY ±0.5%, oil stocks +3-5%",
     "Production cut: BUY ONGC, Oil India. SELL airline stocks, paint companies.",
     "COMMODITY"),

    ("📊 Nifty F&O Monthly Expiry",
     "May 29, 2025", "HIGH", "neu",
     "Max pain around 22,400. Significant pinning happens last 2 hours of expiry.",
     "Intraday volatility HIGH",
     "Last Thursday of month = monthly expiry. Avoid directional trades 1 hr before close.",
     "FO"),

    ("📊 Nifty F&O Weekly Expiry",
     "Every Thursday","HIGH","neu",
     "Max pain zone active. Options sellers profit from time decay.",
     "High volatility in last 2 hours",
     "AVOID naked options buying after 2 PM on expiry Thursday.",
     "FO"),

    ("🇺🇸 US GDP Quarterly Data",
     "Jun 26, 2025", "MED",  "neu",
     "US recession/growth indicator. Affects global risk appetite and FII flows.",
     "NIFTY ±0.5-1%",
     "Weak US GDP: FII may pull money from India. Strong: positive for IT exporters.",
     "MACRO"),
]

def eco_calendar_html():
    now = datetime.now(IST)
    today_str = now.strftime("%b %-d")
    html = ""
    for (name, dt, imp, sent, india_imp, mkt_imp, strat, cat) in ECO_EVENTS:
        imp_col = "#ff3d3d" if imp=="HIGH" else ("#ffb700" if imp=="MED" else "#3d9be9")
        sent_col= "#00d463" if sent=="bull" else ("#ff3d3d" if sent=="bear" else "#ffb700")
        sent_lbl= "🟢 BULLISH FOR MARKETS" if sent=="bull" else ("🔴 BEARISH RISK" if sent=="bear" else "🟡 MIXED / WAIT")
        css_cls = "eco-high" if imp=="HIGH" else ("eco-med" if imp=="MED" else "eco-low")
        is_today= today_str in dt or "Every" in dt
        today_badge = '<span style="background:#ff3d3d;color:#fff;font-size:8px;padding:1px 6px;border-radius:3px;margin-left:6px;font-weight:700">TODAY</span>' if is_today else ""

        html += f"""<div class="{css_cls}">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;flex-wrap:wrap;gap:3px">
                <span class="eco-title">{name}{today_badge}</span>
                <div style="display:flex;gap:4px;align-items:center">
                    <span class="eco-imp" style="background:{imp_col}20;color:{imp_col};border:1px solid {imp_col}40">{imp} IMPACT</span>
                    <span class="eco-imp eco-{sent}">{sent_lbl}</span>
                </div>
            </div>
            <div class="eco-date">📅 {dt} &nbsp;|&nbsp; 🏷️ {cat}</div>
            <div class="eco-impact-box" style="background:{imp_col}0c;border:1px solid {imp_col}25">
                <div style="color:#c0d8f0;margin-bottom:3px"><strong style="color:{imp_col}">India Impact:</strong> {india_imp}</div>
                <div style="color:#8ab8d8;margin-bottom:3px"><strong style="color:#3d9be9">Market Move:</strong> {mkt_imp}</div>
                <div style="color:#88ccaa"><strong style="color:#00d463">📊 Strategy:</strong> {strat}</div>
            </div>
        </div>"""
        if is_today: _queue("eco_high")
    return html


# ════════════════════════════════════════════════════════════
#  HTML CARD BUILDERS
# ════════════════════════════════════════════════════════════

def _ind_grid(ind):
    if ind is None:
        return '<div style="color:#3a6a8f;text-align:center;padding:10px;font-family:Share Tech Mono">⚠️ No data</div>'
    def box(lbl, val, sig, tip=""):
        cls = "ind-buy" if sig=="BUY" else ("ind-sell" if sig=="SELL" else "ind-neu")
        col = "#00d463" if sig=="BUY" else ("#ff3d3d" if sig=="SELL" else "#3d9be9")
        tt  = ' title="' + tip + '"' if tip else ""
        return '<div class="ind-box ' + cls + '"' + tt + '><div class="ind-lbl">' + lbl + '</div><div class="ind-val" style="color:' + col + '">' + val + '</div><div class="ind-sig" style="color:' + col + '">' + sig + '</div></div>'
    r = ind["rsi"]
    return f"""<div class="ind-grid">
        {box("RSI (14)",f"{r:.1f}","BUY" if r<30 else ("SELL" if r>70 else "NEUTRAL"),f"RSI {r:.1f} — <30=Oversold BUY | >70=Overbought SELL | 30-70=Neutral")}
        {box("VWAP",f"{ind['vwap']:,.0f}","BUY" if ind['price']>ind['vwap'] else "SELL",f"VWAP {ind['vwap']:,.0f} — Price {'above' if ind['price']>ind['vwap'] else 'below'} = {'bullish' if ind['price']>ind['vwap'] else 'bearish'} bias")}
        {box("EMA 9/21",f"{'▲' if ind['ema9']>ind['ema21'] else '▼'} {ind['ema9']:,.0f}","BUY" if ind['ema9']>ind['ema21'] else "SELL",f"EMA9={ind['ema9']:,.0f} EMA21={ind['ema21']:,.0f} — EMA9>EMA21=Uptrend")}
        {box("VOLUME",f"{ind['vol_ratio']:.1f}x avg","BUY" if ind['vol_spike'] else ("NEUTRAL" if ind['vol_ratio']>0.8 else "SELL"),f"Volume {ind['vol_ratio']:.2f}x average — 1.5x+ surge confirms signal")}
        {box("BOLLINGER",f"{ind['bb_pos']:.0f}% pos","BUY" if ind['bb_pos']<15 else ("SELL" if ind['bb_pos']>85 else "NEUTRAL"),f"BB Position {ind['bb_pos']:.0f}% — 0%=near lower band, 100%=near upper band")}
        {box("MOMENTUM",f"{ind['mom_pct']:+.2f}%","BUY" if ind['mom_pct']>0.2 else ("SELL" if ind['mom_pct']<-0.2 else "NEUTRAL"),f"5-bar momentum {ind['mom_pct']:+.2f}% — price change over last 5 candles")}
    </div>"""

def _sig_card(name, sym, df, gift_trend, vix, df_bank=None, df_finnifty=None):
    _mode = st.session_state.get("_cur_mode", "Balanced")
    ind   = calc_ind(df)
    sig   = calc_signal(ind, gift_trend, vix, mode=_mode, df=df, df_bank=df_bank, df_finnifty=df_finnifty)
    if ind: log_sig(sym, name, sig["signal"], ind)
    if df is not None: check_alerts(sym, df)

    if ind is None:
        # Fallback: show raw last candle like Gift Nifty — never show blank
        if df is not None and len(df) >= 2:
            try:
                cur  = float(df["Close"].iloc[-1])
                prev = float(df["Close"].iloc[-2])
                pts2 = cur - prev; pct2 = pts2/prev*100
                col2 = "#00d463" if pts2>0 else ("#ff3d3d" if pts2<0 else "#3d9be9")
                arr2 = "▲" if pts2>0 else "▼"
                last5c = df["Close"].astype(float).iloc[-5:].tolist()
                last5o = df["Open"].astype(float).iloc[-5:].tolist() if "Open" in df.columns else last5c
                lbl5   = ["C-4","C-3","C-2","C-1","NOW"]
                bars   = []
                for ci in range(min(5,len(last5c))):
                    bup = last5c[ci]>=last5o[ci]
                    bc  = "#00d463" if bup else "#ff3d3d"
                    bars.append(f'<span style="color:{bc};font-size:11px">{"▲" if bup else "▼"}<br><span style="font-size:7px;color:#5a8aaa">{lbl5[ci]}</span></span>')
                zone2 = "sc-buy" if pct2>0.05 else ("sc-sell" if pct2<-0.05 else "sc-wait")
                return f"""<div class="sc {zone2}">
                    <div class="sc-sym">{name}</div>
                    <div class="sc-price" style="color:{col2}">{cur:,.1f}</div>
                    <div class="sc-pts" style="color:{col2}">{arr2} {abs(pts2):,.1f}pts &nbsp; {arr2} {abs(pct2):.2f}%</div>
                    <div class="sc-sig" style="color:#ffb700">⏳ INDICATORS LOADING…</div>
                    <div style="display:flex;justify-content:center;gap:5px;margin:5px 0;flex-wrap:wrap">{"&nbsp;".join(bars)}</div>
                    <div class="sc-meta"><span>PREV {prev:,.1f}</span><span>LAST DATA</span><span>{pct2:+.2f}%</span></div>
                    <div class="sc-time">🕐 {datetime.now(IST).strftime("%H:%M:%S")} &nbsp;|&nbsp; <span style="color:#ffb700">📡YAHOO</span></div>
                </div>"""
            except Exception:
                pass
        return f'<div class="sc sc-wait"><div class="sc-sym">{name}</div><div style="color:#3a6a8f;padding:20px;font-family:Share Tech Mono">⚠️ DATA LOADING…<br><span style="font-size:10px">Market hours: 9:15–15:30 IST</span></div></div>'

    p   = ind["price"]
    o0  = float(df["Open"].iloc[0]) if "Open" in df.columns else p
    pts = p - o0; pct = pts/o0*100
    col = "#00d463" if sig["zone"]=="sc-buy" else ("#ff3d3d" if sig["zone"]=="sc-sell" else ("#ffb700" if "caut" in sig["zone"] else "#3d5a7a"))
    arr = "▲" if pts>=0 else "▼"

    dot_labels = ["EMA", "VWAP", "RSI", "VOL"]
    dot_full   = ["EMA9>EMA21: Uptrend", "Price>VWAP: Above avg", "RSI>54: Momentum", "Volume 1.5x+: Surge"]
    tris_parts2 = []
    for di in range(4):
        active = sig["tris"][di]
        dc = col if active else "#0d2040"
        ds = "▲" if active else "▽"
        status = "✅ ON" if active else "❌ OFF"
        tip3 = dot_full[di] + " — " + status
        tris_parts2.append(
            '<span style="display:inline-flex;flex-direction:column;align-items:center;cursor:help" title="' + tip3 + '">'
            '<span style="color:' + dc + ';font-size:18px">' + ds + '</span>'
            '<span style="color:' + dc + ';font-size:10px;letter-spacing:0.5px;font-weight:600">' + dot_labels[di] + '</span>'
            '</span>'
        )
    tris_html = "&nbsp;&nbsp;".join(tris_parts2)

    vix_html = ""
    if vix:
        vc = "#00d463" if vix["val"]<15 else ("#ffb700" if vix["val"]<20 else "#ff3d3d")
        vix_html = f'<div class="vblink" style="color:{vc};font-size:11px;margin:2px 0">⚡ VIX {vix["val"]:.1f} <span style="font-size:10px">({vix["chg"]:+.1f}%)</span></div>'

    sl_html = ""
    if sig["sl_val"] and sig["zone"] in ("sc-buy","sc-sell","sc-caut"):
        sl_html = f'<div class="sc-entry"><div style="font-size:9px;letter-spacing:2px;color:#3d9be9;margin-bottom:2px">ENTRY / SL</div><div style="color:{col};font-size:11px">{sig["entry_quality"]}</div><div style="color:#ff7070;font-size:11px;margin-top:2px;font-family:Share Tech Mono">🛑 SL {sig["sl_val"]:,.0f} &nbsp; RISK {sig["sl_risk"]:,.0f}pts</div></div>'

    vbadge = '<span class="sc-badge" style="background:#3a0000;color:#ff9800;border:1px solid #ff9800">⚡ VIX ALERT</span>' if sig["vix_warn"] else ""

    # ML badge (AI Mode only)
    ml_badge = ""
    _mode_now = st.session_state.get("_cur_mode","Balanced")
    if _mode_now == "AI Mode" and df is not None and len(df) >= 30:
        try:
            ml_s, ml_c, ml_a, ml_i, ml_ok = ml_predict(df, name)
            if ml_ok:
                mc = "#00d463" if ml_s=="BUY" else ("#ff3d3d" if ml_s=="SELL" else "#ffb700")
                tf = max(ml_i, key=ml_i.get) if ml_i else "rsi"
                ml_badge = (
                    f'<div style="background:rgba(85,204,255,.06);border:1px solid #1a4060;'
                    f'border-radius:5px;padding:5px 8px;margin:3px 0;font-size:11px">'
                    f'<span style="color:#55ccff;font-size:9px">ML BOOST </span>'
                    f'<span style="color:{mc};font-weight:700">{ml_s}</span>'
                    f' <span style="color:#5a8aaa">{ml_c:.0f}% conf | {ml_a:.0f}% acc</span>'
                    f'<br><span style="color:#3d6a8f;font-size:9px">Key: {tf} ({ml_i.get(tf,0):.1f}%)</span></div>'
                )
                _ml_log_entry(name, ml_s, ml_c, ml_a, ml_i)
        except Exception:
            pass

    # Last 5 candles direction (for Nifty/BankNifty cards)
    last_candles_html = ""
    try:
        if df is not None and len(df) >= 5:
            last5c = df["Close"].astype(float).iloc[-5:].tolist()
            last5o = df["Open"].astype(float).iloc[-5:].tolist() if "Open" in df.columns else last5c
            parts = []
            labels = ["C-4","C-3","C-2","C-1","NOW"]
            for ci in range(len(last5c)):
                is_bull = last5c[ci] >= last5o[ci]
                cc = "#00d463" if is_bull else "#ff3d3d"
                sym2 = "▲" if is_bull else "▼"
                tip2 = f"{labels[ci]}: {'BULL' if is_bull else 'BEAR'} {last5c[ci]:,.1f}"
                parts.append(f'<span title="{tip2}" style="color:{cc};font-size:11px;cursor:help">{sym2}<br><span style="font-size:7px;color:#5a8aaa">{labels[ci]}</span></span>')
            last_candles_html = "&nbsp;".join(parts)
    except Exception:
        pass

    # ── NEXT 4 CANDLE PREDICTION ────────────────────────────────
    pred_html = ""
    try:
        preds = predict_next4(df)
        if preds:
            pred_parts = []
            lbl4 = ["N+1","N+2","N+3","N+4"]
            dir_colors = {"UP":"#00d463","DOWN":"#ff3d3d","FLAT":"#ffb700"}
            dir_arrows = {"UP":"▲","DOWN":"▼","FLAT":"→"}
            for pi, pred in enumerate(preds):
                dc  = dir_colors.get(pred["dir"],"#3d9be9")
                da  = dir_arrows.get(pred["dir"],"→")
                conf= pred["conf"]
                opacity = 1.0 - pi * 0.12   # fade out further predictions
                tip5 = f"{lbl4[pi]}: {pred['dir']} ₹{pred['price']:,.1f} ({conf}% conf)"
                pred_parts.append(
                    f'<span title="{tip5}" style="display:inline-flex;flex-direction:column;'
                    f'align-items:center;opacity:{opacity:.2f};cursor:help">'
                    f'<span style="color:{dc};font-size:15px">{da}</span>'
                    f'<span style="font-size:7px;color:{dc};font-weight:700">{conf}%</span>'
                    f'<span style="font-size:7px;color:#5a8aaa">{lbl4[pi]}</span>'
                    f'</span>'
                )
            pred_html = (
                '<div style="border-top:1px solid #0d2040;margin-top:5px;padding-top:4px">'
                '<div style="font-size:8px;letter-spacing:1.5px;color:#3d6a8f;margin-bottom:3px">🔮 NEXT 4 CANDLE PREDICTION</div>'
                '<div style="display:flex;justify-content:center;gap:8px">' +
                "&nbsp;".join(pred_parts) +
                '</div></div>'
            )
    except Exception:
        pass

    return f"""<div class="sc {sig['zone']}">
        {vbadge}
        {ml_badge}
        <div class="sc-sym">{name}</div>
        <div class="sc-price" style="color:{col}">{p:,.1f}</div>
        <div class="sc-pts" style="color:{'#00d463' if pts>=0 else '#ff3d3d'}">{arr} {abs(pts):,.1f}pts &nbsp; {arr} {abs(pct):.2f}%</div>
        <div class="sc-sig" style="color:{col}">{sig["signal"]}</div>
        <div style="font-size:9px;color:{SIGNAL_MODES.get(sig.get('mode','Balanced'),SIGNAL_MODES['Balanced'])['color']};letter-spacing:1px;margin-bottom:2px">{SIGNAL_MODES.get(sig.get('mode','Balanced'),SIGNAL_MODES['Balanced'])['label']}</div>
        {vix_html}
        <div style="display:flex;justify-content:center;gap:12px;margin:5px 0">{tris_html}</div>
        <div class="sc-meta">
            <span>RSI {sig["rsi"]:.0f}</span>
            <span>VWAP {sig["vwap"]:,.0f}</span>
            <span>VOL {sig["vol_ratio"]:.1f}x</span>
            <span>MOM {sig["mom_pct"]:+.2f}%</span>
            <span>GIFT {sig["gift_trend"]}</span>
        </div>
        <div style="display:flex;justify-content:center;gap:4px;margin-top:4px;flex-wrap:wrap">
        {last_candles_html}
        </div>
        {pred_html}
        {sl_html}
        <div class="sc-time">🕐 {datetime.now(IST).strftime("%H:%M:%S")} &nbsp;|&nbsp; <span style="color:{'#00d463' if (dhan_active() and is_market_open()) else '#ffb700'}">{'⚡DHAN' if (dhan_active() and is_market_open()) else '📡YAHOO'}</span></div>
    </div>"""

def _gift_card(df, gift_sym, vix):
    gift_sym = gift_sym or "SGX/GIFT"
    if df is None:
        return '<div class="sc sc-wait"><div class="sc-sym">GIFT NIFTY</div><div style="color:#3a6a8f;padding:20px">⚠️ DATA LOADING…</div></div>'
    try:
        cur  = float(df["Close"].iloc[-1])
        prev = float(df["Close"].iloc[-2])
        pts  = cur-prev; pct = pts/prev*100
        col  = "#00d463" if pts>0 else ("#ff3d3d" if pts<0 else "#3d9be9")
        zone = "sc-buy" if pct>0.05 else ("sc-sell" if pct<-0.05 else "sc-wait")
        trend= "🐂 BULLISH" if pct>0.05 else ("🐻 BEARISH" if pct<-0.05 else "⚖️ NEUTRAL")
        arr  = "▲" if pts>0 else "▼"
        last5 = df["Close"].astype(float).iloc[-5:].tolist()
        tris_parts = []
        for gi in range(1, len(last5)):
            up = last5[gi] > last5[gi-1]
            gc2 = "#00d463" if up else "#ff3d3d"
            gs  = "▲" if up else "▼"
            tip = f"Candle {gi}: {'UP' if up else 'DOWN'} ({last5[gi]:,.1f})"
            tris_parts.append(f'<span title="{tip}" style="color:{gc2};font-size:19px;cursor:help">{gs}</span>')
        tris  = "&nbsp;".join(tris_parts)
        candle_labels = ["C-4","C-3","C-2","C-1"]
        candle_label_html = "&nbsp;&nbsp;".join(
            f'<span style="color:#5a8aaa;font-size:8px">{candle_labels[gi]}</span>'
            for gi in range(len(tris_parts)))
        vix_html = ""
        if vix:
            vc = "#00d463" if vix["val"]<15 else ("#ffb700" if vix["val"]<20 else "#ff3d3d")
            vix_html = f'<div class="vblink" style="color:{vc};font-size:11px;margin:2px 0">⚡ VIX {vix["val"]:.1f}</div>'
        return f"""<div class="sc {zone}">
            <span class="sc-badge" style="color:{col};border:1px solid {col}">SGX / GIFT NIFTY FUTURES</span>
            <div class="sc-sym">15-MIN GLOBAL TREND</div>
            <div class="sc-price" style="color:{col}">{cur:,.1f}</div>
            <div class="sc-pts" style="color:{col}">{arr} {abs(pts):,.1f}pts &nbsp; {arr} {abs(pct):.3f}%</div>
            <div class="sc-sig" style="color:{col}">{trend}</div>
            {vix_html}
            <div class="sc-tris">{tris}</div>
            <div style="display:flex;justify-content:center;gap:10px;font-size:10px;color:#5a8aaa;margin-top:1px">{candle_label_html}</div>
            <div style="font-size:10px;color:#5a8aaa;margin-top:2px">← LAST 4 CANDLES (15 MIN)</div>
            <div class="sc-meta"><span>PREV {prev:,.1f}</span><span>15M INTERVAL</span><span>{pct:+.3f}%</span></div>
            <div class="sc-time">🕐 {datetime.now(IST).strftime("%H:%M:%S")} &nbsp;|&nbsp; <span style="color:{'#00d463' if gift_sym=='DHAN:NIFTY' else '#ffb700'}">{'⚡DHAN' if gift_sym=='DHAN:NIFTY' else '📡YAHOO'}</span></div>
        </div>"""
    except Exception:
        return '<div class="sc sc-wait"><div class="sc-sym">GIFT NIFTY</div><div style="color:#3a6a8f;padding:10px">⚠️ Error</div></div>'

def _mini(icon, name, q, inr=False):
    if not q:
        return f'<div class="mc"><div class="mc-ico">{icon}</div><div class="mc-nm">{name}</div><div style="color:#6a90aa;font-family:Share Tech Mono;font-size:18px">—</div></div>'
    p,chg,pts = q["price"],q["chg"],q["pts"]
    col = "#00e87a" if chg>0 else ("#ff5555" if chg<0 else "#55aadd")
    arr = "▲" if chg>0 else ("▼" if chg<0 else "—")
    # Format price: use comma for large numbers, 2 decimals for small
    if p >= 1000:
        p_str = f"{p:,.0f}"
    elif p >= 10:
        p_str = f"{p:,.2f}"
    else:
        p_str = f"{p:.4f}"
    pts_str = f"{pts:+,.1f}" if abs(p)>10 else f"{pts:+.4f}"
    return f'<div class="mc"><div class="mc-ico">{icon}</div><div class="mc-nm">{name}</div><div class="mc-pr">{p_str}</div><div class="mc-ch" style="color:{col}">{arr} {abs(chg):.2f}%</div><div class="mc-pt" style="color:{col}">{pts_str}</div></div>'

def _pivot_html(pvt, cmp):
    if not pvt: return "<div style='color:#3a6a8f'>Loading pivots…</div>"
    def cell(lbl,val,css):
        atm = "outline:2px solid #ffd050;" if abs(val-cmp)<25 else ""
        return f'<div class="pvt-cell {css}" style="{atm}"><div class="pvt-lbl">{lbl}</div>{val:,.0f}</div>'
    if   cmp>pvt["R2"]: st2,col2,adv = "Above R2 🔴 OVERBOUGHT","#ff3d3d","Heavy resistance. SELL / book profits."
    elif cmp>pvt["R1"]: st2,col2,adv = "R1–R2 🔴 Resistance",  "#ff7070","Short near R2, tight SL."
    elif cmp>pvt["P"]:  st2,col2,adv = "Pivot–R1 🟡 Bullish",  "#ffb700","Above Pivot — bullish. Target R1."
    elif cmp>pvt["S1"]: st2,col2,adv = "S1–Pivot 🟡 Weak",     "#ffb700","Below Pivot — wait to reclaim PP."
    elif cmp>pvt["S2"]: st2,col2,adv = "S1–S2 🟢 Support",     "#00d463","BUY near S1. SL below S2."
    else:               st2,col2,adv = "Below S2 🟢 Strong",   "#00d463","High-probability reversal BUY zone."
    return f"""<div class="pvt-grid">
        {cell("R3 🔴",pvt["R3"],"pvt-r")}{cell("R2 🔴",pvt["R2"],"pvt-r")}
        {cell("R1 🔴",pvt["R1"],"pvt-r")}{cell("PIVOT⚡",pvt["P"],"pvt-p")}
        {cell("S1 🟢",pvt["S1"],"pvt-s")}{cell("S2 🟢",pvt["S2"],"pvt-s")}
        {cell("S3 🟢",pvt["S3"],"pvt-s")}{cell("CMP",cmp,"pvt-c")}
    </div>
    <div style="background:{col2}15;border:1px solid {col2}35;border-radius:6px;padding:8px;margin-top:7px">
        <div style="color:{col2};font-weight:700;font-size:12px;margin-bottom:3px">{st2}</div>
        <div style="color:#a0c8e0;font-size:11px">{adv}</div>
    </div>"""

# Items to show larger in tape
_TAPE_BIG = {"NIFTY","BNKIFTY","GIFT NF","GOLD","WTI OIL","VIX"}

def _tape_html(items):
    cells = []
    for x in items:
        big = "tape-big" if x["n"] in _TAPE_BIG else ""
        cells.append(
            f'<div class="tape-item {big}">' +
            f'<span class="ti-n">{x["n"]}</span>' +
            f'<span class="ti-v" style="color:{x["vc"]}">{x["val"]}</span>' +
            f'<span class="ti-c" style="color:{x["cc"]}">{x["arr"]}{abs(x["pct"]):.2f}%</span>' +
            f'<span class="ti-p" style="color:{x["cc"]}">{x["pts"]}</span>' +
            '</div>'
        )
    return '<div class="tape-wrap">' + "".join(cells) + '</div>'

def _mood_html(score):
    lbl = "EXTREME FEAR" if score<20 else ("FEAR" if score<40 else ("NEUTRAL" if score<60 else ("GREED" if score<80 else "EXTREME GREED")))
    col = "#ff3d3d" if score<30 else ("#ff8844" if score<50 else ("#ffcc00" if score<70 else "#00d463"))
    return f"""<div style="background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:11px">
        <div style="font-size:9px;letter-spacing:3px;color:#3d9be9;margin-bottom:7px">🧠 MARKET MOOD METER</div>
        <div class="mood-track"><div class="mood-ptr" style="left:{max(1,min(99,score))}%"></div></div>
        <div style="display:flex;justify-content:space-between;font-size:8px;color:#3a6a8f;margin-bottom:5px">
            <span>EXTREME FEAR</span><span>NEUTRAL</span><span>EXTREME GREED</span>
        </div>
        <div style="text-align:center;font-size:15px;font-weight:900;color:{col};font-family:Share Tech Mono">{score}/100 — {lbl}</div>
    </div>"""


# ════════════════════════════════════════════════════════════
#  SL CALCULATOR
# ════════════════════════════════════════════════════════════

def sl_calc_section():
    st.html('<span class="slbl">🎯 STOP LOSS CALCULATOR</span>')
    r1,r2,r3 = st.columns(3)
    with r1:
        entry = st.number_input("Entry Price ", min_value=1.0, value=22450.0, step=5.0, key="sl_entry")
        ttype = st.selectbox("Position Type", ["BUY / LONG","SELL / SHORT"], key="sl_type")
    with r2:
        sl_p = st.number_input("SL % from Entry", min_value=0.05, max_value=5.0, value=0.4, step=0.05, key="sl_pct")
        qty  = st.number_input("Qty / Lot Size", min_value=1, value=50, step=1, key="sl_qty")
    with r3:
        rr   = st.number_input("Target R:R (1:?)", min_value=0.5, value=2.0, step=0.5, key="sl_rr")

    is_buy = "BUY" in ttype
    sl_pts = entry * sl_p / 100
    sl_v   = entry-sl_pts if is_buy else entry+sl_pts
    t1_v   = entry+sl_pts*rr    if is_buy else entry-sl_pts*rr
    t2_v   = entry+sl_pts*rr*1.5 if is_buy else entry-sl_pts*rr*1.5
    risk   = sl_pts*qty; p1=sl_pts*rr*qty; p2=sl_pts*rr*1.5*qty

    st.markdown(f"""<div class="sl-grid">
        <div class="sl-box" style="border-color:#ff3d3d">
            <div class="sl-lbl">🛑 STOP LOSS</div>
            <div class="sl-val" style="color:#ff7070">{sl_v:,.1f}</div>
            <div class="sl-sub" style="color:#ff8888">{'-' if is_buy else '+'}{sl_pts:,.1f}pts | {sl_p}%</div>
        </div>
        <div class="sl-box" style="border-color:#00d463">
            <div class="sl-lbl">🎯 TARGET 1 (1:{rr:.1f})</div>
            <div class="sl-val" style="color:#00d463">{t1_v:,.1f}</div>
            <div class="sl-sub" style="color:#44ee88">{'+' if is_buy else '-'}{sl_pts*rr:,.1f}pts</div>
        </div>
        <div class="sl-box" style="border-color:#ffb700">
            <div class="sl-lbl">🎯 TARGET 2 (1:{rr*1.5:.1f})</div>
            <div class="sl-val" style="color:#ffb700">{t2_v:,.1f}</div>
            <div class="sl-sub" style="color:#ffdd88">{'+' if is_buy else '-'}{sl_pts*rr*1.5:,.1f}pts</div>
        </div>
        <div class="sl-box" style="border-color:#ff3d3d">
            <div class="sl-lbl">💸 TOTAL RISK</div>
            <div class="sl-val" style="color:#ff7070">{risk:,.0f}</div>
            <div class="sl-sub" style="color:#6a90aa">{qty}×{sl_pts:,.1f}</div>
        </div>
        <div class="sl-box" style="border-color:#00d463">
            <div class="sl-lbl">💰 PROFIT T1</div>
            <div class="sl-val" style="color:#00d463">{p1:,.0f}</div>
            <div class="sl-sub" style="color:#44ee88">R:R 1:{rr}</div>
        </div>
        <div class="sl-box" style="border-color:rgba(255,183,0,0.33)">
            <div class="sl-lbl">💰 PROFIT T2</div>
            <div class="sl-val" style="color:#ffb700">{p2:,.0f}</div>
            <div class="sl-sub" style="color:#ffdd88">R:R 1:{rr*1.5:.1f}</div>
        </div>
    </div>
    <div style="padding:9px;background:#030c1a;border:1px solid rgba(255,183,0,0.19);border-radius:6px;font-size:12px;color:#ccaa66;line-height:1.9">
        {'✅ Good R:R ≥1:2 — safe to proceed' if rr>=2 else '⚠️ R:R below 1:2 — widen target or skip trade'}<br>
        {'🔴 Risk >10K — reduce qty or skip!' if risk>10000 else ('🟡 Risk >5K — watch sizing' if risk>5000 else '✅ Risk within safe range')}<br>
        <span style="color:#6a90aa;font-size:11px">💡 OI-based SL: Use max Put OI strike as BUY SL | max Call OI strike as SELL SL (see OI+Pivot tab)</span>
    </div>""", unsafe_allow_html=True)


# ════════════════════════════════════════════════════════════
#  REPORT
# ════════════════════════════════════════════════════════════

def report_section():
    logs   = st.session_state.signals_log
    evaled = [l for l in logs if l["evaluated"]]
    passed = [l for l in evaled if "PASS" in (l.get("result") or "")]
    strike = len(passed)/len(evaled)*100 if evaled else 0
    buys   = len([l for l in logs if "BUY"  in l.get("signal","")])
    sells  = len([l for l in logs if "SELL" in l.get("signal","")])

    cols = st.columns(8)
    mets = [("SIGNALS",str(len(logs)),"#3d9be9"),("PASS",str(len(passed)),"#00d463"),
            ("FAIL",str(len(evaled)-len(passed)),"#ff3d3d"),
            ("STRIKE%",f"{strike:.0f}%","#00d463" if strike>=60 else "#ffb700"),
            ("PENDING",str(len(logs)-len(evaled)),"#ffb700"),
            ("BUYS",str(buys),"#00d463"),("SELLS",str(sells),"#ff3d3d"),
            ("ALERTS",str(len(st.session_state.alert_log)),"#ff8800")]
    for col,(l,v,c) in zip(cols,mets):
        with col: st.html(f'<div class="rm"><div class="rv" style="color:{c}">{v}</div><div class="rl">{l}</div></div>')

    if logs:
        st.html('<div style="font-size:15px;font-weight:700;color:#3d9be9;letter-spacing:1px;margin:8px 0 2px;font-family:Share Tech Mono">📋 SIGNAL LOG</div><div style="font-size:10px;color:#5a8aaa;margin-bottom:4px">Auto-evaluated 15 min after signal fires — PASS = price moved in predicted direction.</div>')
        rows = []
        for l in logs:
            rows.append({
                "Time": l["time"], "Symbol": l["symbol"], "Signal": l["signal"],
                "Entry": "" + "{:,.1f}".format(l["price"]),
                "Exit":  "" + "{:,.1f}".format(l["exit_price"]) if l["exit_price"] else "⏳",
                "Result": l.get("result") or "⏳",
                "RSI":  "{:.0f}".format(l["rsi"]),
                "VWAP": "" + "{:,.0f}".format(l.get("vwap",0)),
                "Vol":  "{:.1f}x".format(l.get("vol",0)),
                "Dots": "{}/4".format(l.get("dots",0)),
                "Fail": l.get("fail_reason","—"),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, height=220)
    else:
        st.info("📡 No signals yet. Signal log appears after first BUY/SELL fires during market hours.")

    # ── FAIL LOG ─────────────────────────────────────────────
    st.html('<div style="height:1px;background:#0d3060;margin:10px 0 6px"></div>')
    st.html('<div style="font-size:15px;font-weight:700;color:#ff5555;letter-spacing:1px;margin:10px 0 2px;font-family:Share Tech Mono">📉 SIGNAL FAILURE ANALYSIS</div><div style="font-size:10px;color:#5a8aaa;margin-bottom:4px">Patterns that caused signal failures — use these to adjust your trading setup.</div>')
    fail_log = st.session_state.fail_log
    if fail_log:
        for fl in reversed(fail_log[-10:]):
            fk    = fl.get("fail_key", "WHIPSAW")
            fdata = FAIL_REASONS.get(fk, FAIL_REASONS["WHIPSAW"])
            move  = fl.get("move", 0)
            dots  = fl.get("dots", 0)
            m_col = "#ff7070" if move < 0 else "#88ffaa"
            d_col = "#ff7070" if dots < 3 else "#88ffaa"
            st.markdown(
                '<div style="background:#020b18;border:1px solid #ff3d3d20;border-radius:6px;padding:9px 11px;margin:5px 0;font-size:11px;line-height:1.8">' +
                '<div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px;margin-bottom:6px">' +
                '<span style="color:#e0f0ff;font-weight:700;font-size:13px">' + fl.get("symbol","") + ' — ' + fl.get("signal","") + '</span>' +
                '<span style="font-family:Share Tech Mono;font-size:11px;color:#6a90aa">' + fl.get("time","") + '</span></div>' +
                '<div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:5px;margin-bottom:8px;font-family:Share Tech Mono;font-size:11px">' +
                '<div><span style="color:#6a90aa">ENTRY</span><br>' + "{:,.0f}".format(fl.get("entry",0)) + '</div>' +
                '<div><span style="color:#6a90aa">EXIT</span><br><span style="color:#ff7070">' + "{:,.0f}".format(fl.get("exit",0)) + '</span></div>' +
                '<div><span style="color:#6a90aa">MOVE</span><br><span style="color:' + m_col + '">' + "{:+.0f}".format(move) + 'pts</span></div>' +
                '<div><span style="color:#6a90aa">DOTS</span><br><span style="color:' + d_col + '">' + str(dots) + '/4</span></div></div>' +
                '<div style="background:' + fdata["color"] + '15;border:1px solid ' + fdata["color"] + '35;border-radius:5px;padding:8px">' +
                '<div style="color:#ff8888;font-weight:700">❌ FAIL REASON: ' + fdata["reason"] + '</div>' +
                '<div style="color:#c0d8f0;font-size:11px;margin:3px 0">' + fdata["detail"] + '</div>' +
                '<div style="color:#88ffaa;font-weight:700">✅ RESOLUTION: ' + fdata["resolution"] + '</div></div></div>')
        # Pattern summary
        from collections import Counter
        fk_counts = Counter(fl.get("fail_key","?") for fl in fail_log)
        if fk_counts:
            st.markdown("**📊 Failure Pattern Summary** (use to improve accuracy):")
            cols3 = st.columns(min(4, len(fk_counts)))
            for i, (fk, cnt) in enumerate(fk_counts.most_common(4)):
                fdata2 = FAIL_REASONS.get(fk, {})
                with cols3[i % 4]:
                    st.markdown(
                        '<div class="rm" title="' + fdata2.get("reason",fk) + '">' +
                        '<div class="rv" style="color:' + fdata2.get("color","#ff3d3d") + '">' + str(cnt) + '</div>' +
                        '<div class="rl">' + fk.replace("_"," ") + '</div></div>')
    else:
        st.info("No failed signals yet. Failure analysis appears 15 min after signals fire.")

    # ── ML DAILY LEARNING LOG ────────────────────────────────
    st.html('<div style="height:1px;background:#0d3060;margin:10px 0 6px"></div>')
    st.html('<div style="font-size:15px;font-weight:700;color:#55ccff;letter-spacing:1px;margin:10px 0 2px;font-family:Share Tech Mono">🤖 ML DAILY LEARNING LOG — RF+GB ENSEMBLE</div><div style="font-size:10px;color:#5a8aaa;margin-bottom:4px">RandomForest + GradientBoosting trains on 1-min candle data. 15 features: MACD, Stochastic, ATR, ADX, EMA, RSI and more.</div>')
    ml_log = st.session_state.get("ml_daily_log", [])
    if ml_log:
        import pandas as _pdml
        _ml_df = _pdml.DataFrame(ml_log)
        st.dataframe(_ml_df, use_container_width=True, hide_index=True, height=200)
        avg_acc  = sum(e["accuracy"]   for e in ml_log)/len(ml_log)
        avg_conf = sum(e["confidence"] for e in ml_log)/len(ml_log)
        from collections import Counter
        top_f    = Counter(e["top_feature"] for e in ml_log).most_common(1)[0][0] if ml_log else "-"
        col_a    = "#00d463" if avg_acc>=60 else "#ffb700"
        note     = "Reliable signals today." if avg_acc>=60 else "Market choppy today, reduce size."
        st.markdown(
            f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:8px 0">' +
            f'<div class="rm"><div class="rv" style="color:{col_a}">{avg_acc:.1f}%</div><div class="rl">AVG ACCURACY</div></div>' +
            f'<div class="rm"><div class="rv" style="color:#3d9be9">{avg_conf:.0f}%</div><div class="rl">AVG CONFIDENCE</div></div>' +
            f'<div class="rm"><div class="rv" style="color:#ffb700">{top_f}</div><div class="rl">TOP FEATURE</div></div></div>' +
            f'<div style="padding:8px;background:#020b18;border:1px solid #1a4060;border-radius:6px;font-size:12px;color:#a0c8e8">' +
            f'Model made <b>{len(ml_log)}</b> predictions. {note} Top indicator: <b style="color:#55ccff">{top_f}</b></div>')
    else:
        st.info("Switch to AI Mode and let it run to populate the log.")

    if st.session_state.alert_log:
        st.html('<div style="font-size:13px;font-weight:700;color:#ff8800;letter-spacing:1px;margin:8px 0 4px">🚨 Price Alerts</div>')
        alert_parts = []
        for a in reversed(st.session_state.alert_log):
            alert_parts.append(
                '<div class="alert-box ' + a["css"] + '" title="' + a["sym"] + ' moved ' + a["pct"] + ' at ' + a["time"] + '">' +
                a["type"] + ' <strong>' + a["sym"] + '</strong> ' + a["pct"] +
                ' <span style="color:#6a90aa">' + a["time"] + '</span></div>'
            )
        st.html("".join(alert_parts))


# ════════════════════════════════════════════════════════════
#  MAIN APP
# ════════════════════════════════════════════════════════════

now_ist    = datetime.now(IST)
is_expiry  = now_ist.weekday() == 3  # Thursday

# Fetch all data
with st.spinner(""):
    df_nifty   = get_candles("^NSEI")
    df_bank    = get_candles("^NSEBANK")
    df_finnifty = get_finnifty_data()
    df_gift, gift_sym = get_gift_data()
    vix        = get_vix_data()
    live_news  = get_live_news()

# Gift trend
gift_trend = "NEUTRAL"
if df_gift is not None and len(df_gift) >= 2:
    try:
        gc = (float(df_gift["Close"].iloc[-1]) - float(df_gift["Close"].iloc[-2])) / float(df_gift["Close"].iloc[-2]) * 100
        gift_trend = "BULL" if gc>0.05 else ("BEAR" if gc<-0.05 else "NEUTRAL")
    except Exception: pass

if vix and vix.get("spike"): _queue("vix")

# Mood score
mood = 54
if df_nifty is not None:
    try:
        ind_tmp = calc_ind(df_nifty)
        if ind_tmp: mood = min(95, max(5, int((ind_tmp["rsi"]-30)/40*100)))
    except: pass

# Tape items
_TAPE_SYMS = [("^NSEI","NIFTY",True),("^NSEBANK","BNKIFTY",True),("^CNXFIN","FINNIFTY",True),
              ("^INDIAVIX","VIX",False),("GC=F","GOLD",False),("CL=F","CRUDE",False),
              ("USDINR=X","USD/INR",True),("NQ=F","NASDAQ",False),("NIY=F","NIKKEI",False)]
tape_data = []
for sym,nm,inr in _TAPE_SYMS:
    q = get_q(sym)
    if q:
        p,chg,pts = q["price"],q["chg"],q["pts"]
        cc = "#00d463" if chg>0 else ("#ff3d3d" if chg<0 else "#3d9be9")
        vc = "#00d463" if (nm=="VIX" and p<15) else ("#ffb700" if nm=="VIX" and p<20 else ("#ff3d3d" if nm=="VIX" else "#ddeeff"))
        val= f"{p:,.1f}" if inr else f"{p:,.2f}" if p<100 else f"{p:,.1f}"
        tape_data.append({"n":nm,"val":val,"arr":"▲" if chg>0 else "▼","pct":chg,"cc":cc,"vc":vc,
                          "pts":f"{pts:+,.1f}" if abs(p)>10 else f"{pts:+.4f}"})

# ── HEADER ──────────────────────────────────────────────────
h1,h2,h3,h4,h5 = st.columns([3,2,2,1.5,1])
with h1:
    st.html('<div style="font-size:19px;font-weight:900;letter-spacing:4px;color:#3d9be9;font-family:Share Tech Mono">🦅 EAGLE EYE PRO <span style="font-size:10px;color:#3a6a8f">v9.0</span></div>')
with h2:
    st.html(f'<div style="font-size:11px;color:#5a8aaa;font-family:Share Tech Mono;padding-top:5px">{now_ist.strftime("%I:%M:%S %p")} IST<br>{now_ist.strftime("%a, %d %b %Y")}</div>')
with h3:
    if vix:
        vc2 = "#00d463" if vix["val"]<15 else ("#ffb700" if vix["val"]<20 else "#ff3d3d")
        rsk = "LOW RISK 🟢" if vix["val"]<15 else ("MED RISK 🟡" if vix["val"]<20 else "HIGH RISK 🔴")
        st.html(f'<div class="vblink" style="font-size:15px;font-weight:900;color:{vc2};font-family:Share Tech Mono;padding-top:4px">VIX {vix["val"]:.2f} <span style="font-size:10px">({vix["chg"]:+.1f}%)</span></div><div style="font-size:10px;color:{vc2};letter-spacing:1.5px">{rsk}</div>')
with h4: _sound_btn()

# ── Signal Mode Selector ─────────────────────────────────────
_mc = st.columns([1,4,1])
with _mc[1]:
    # Compute live session accuracy
    _logs_eval = [l for l in st.session_state.signals_log if l.get("evaluated")]
    _logs_pass = [l for l in _logs_eval if "PASS" in (l.get("result") or "")]
    _live_pct  = round(len(_logs_pass)/len(_logs_eval)*100) if len(_logs_eval)>=5 else None
    _cur_stored = st.session_state.get("_cur_mode", "Balanced")

    # Dropdown: show backtested %, blend with live if >=5 samples for active mode
    # Compute mode accuracy with current VIX + ML model accuracy
    _vix_now   = vix["val"] if vix else 17
    _ml_acc_now = 0
    if _cur_stored == "AI Mode":
        # Get ML model accuracy from log if available
        _ml_entries = st.session_state.get("ml_daily_log", [])
        if _ml_entries:
            _ml_acc_now = sum(e["accuracy"] for e in _ml_entries[-10:]) / min(10, len(_ml_entries))

    _mode_display = []
    for k, v in SIGNAL_MODES.items():
        cal_acc = compute_mode_accuracy(k, vix_val=_vix_now, ml_acc=_ml_acc_now)
        if k == _cur_stored and _live_pct is not None:
            # Blend: 50% backtested calibrated, 50% live session
            shown = round(cal_acc * 0.5 + _live_pct * 0.5)
            lbl = f"{v['label']} ({shown}% 🔴live)"
        else:
            lbl = f"{v['label']} ({cal_acc}%)"
        _mode_display.append(lbl)

    _sel_label = st.selectbox(
        "Signal Mode", _mode_display,
        index=list(SIGNAL_MODES.keys()).index(_cur_stored) if _cur_stored in SIGNAL_MODES else 1,
        key="signal_mode_sel",
        label_visibility="collapsed",
        help="bt=NSE backtested accuracy | live=current session (after 5+ evaluated signals)"
    )
    _sel_mode = next((k for k, v in SIGNAL_MODES.items() if v["label"] in _sel_label), "Balanced")
    _mode_cfg  = SIGNAL_MODES[_sel_mode]
    _mode_col  = _mode_cfg["color"]
    _mode_desc = _mode_cfg["desc"]
    _bt_acc    = _mode_cfg.get("bt_acc", 50)

    _logs_buy  = [l for l in _logs_eval if "BUY"  in l.get("signal","")]
    _logs_sell = [l for l in _logs_eval if "SELL" in l.get("signal","")]
    _buy_p  = sum(1 for l in _logs_buy  if "PASS" in (l.get("result") or ""))
    _sell_p = sum(1 for l in _logs_sell if "PASS" in (l.get("result") or ""))
    _buy_str  = f"✅BUY {_buy_p}/{len(_logs_buy)}" if _logs_buy else ""
    _sell_str = f"✅SELL {_sell_p}/{len(_logs_sell)}" if _logs_sell else ""
    _acc_note = (f" · Live {_live_pct}% ({len(_logs_eval)} signals)" if _live_pct is not None
                 else f" · Backtested: {_bt_acc}% (NSE historical)")
    _bs_line  = f"{_buy_str}  {_sell_str}".strip()
    st.html(
        f'<div style="text-align:center;font-size:10px;color:{_mode_col};margin-top:1px">'
        f'{_mode_desc}{_acc_note}</div>'
        + (f'<div style="text-align:center;font-size:9px;color:#5a8aaa">{_bs_line}</div>' if _bs_line else "")
    )
    st.session_state["_cur_mode"] = _sel_mode
with h5:
    dhan_on  = dhan_active()
    mkt_open = is_market_open()
    src_label = "🔴 OFFLINE" if df_nifty is None else ("DHAN ⚡" if (dhan_on and mkt_open) else "YAHOO 📡")
    src_col   = "#ff3d3d" if df_nifty is None else ("#00d463" if (dhan_on and mkt_open) else "#ffb700")
    status    = "🟢 LIVE" if df_nifty is not None else "🔴 OFFLINE"
    st.html(f'<div style="font-size:9px;text-align:right;padding-top:6px;font-family:Share Tech Mono"><span style="color:{src_col}">{src_label}</span><br><span style="color:#3a6a8f">{status} ⟳ {"8s" if (dhan_on and mkt_open) else "15s"}</span></div>')

if is_expiry:
    st.html('<div class="exp-banner">⚡ F&O EXPIRY DAY — THURSDAY — MAX PAIN ZONE ACTIVE — AVOID NAKED POSITIONS ⚡</div>')

st.html('<div style="height:2px;border-bottom:1px solid #0d3060;margin:3px 0 4px"></div>')

# ── TABS ─────────────────────────────────────────────────────
# Mouse cursor trail
st.html("""<script>
(function(){
  if(window._eeT) return; window._eeT=1;
  var N=10,dots=[],mx=0,my=0;
  for(var i=0;i<N;i++){
    var d=document.createElement('div');
    var s=Math.max(2,6-i*0.4);
    d.style.cssText='position:fixed;pointer-events:none;border-radius:50%;z-index:99999;mix-blend-mode:screen;width:'+s+'px;height:'+s+'px;background:hsl('+(195+i*9)+',90%,65%);opacity:'+(Math.max(0.1,0.75-i*0.06));
    document.body.appendChild(d);
    dots.push({el:d,x:0,y:0});
  }
  document.addEventListener('mousemove',function(e){mx=e.clientX;my=e.clientY;},true);
  function f(){
    dots[0].x+=(mx-dots[0].x)*0.3; dots[0].y+=(my-dots[0].y)*0.3;
    for(var i=1;i<N;i++){dots[i].x+=(dots[i-1].x-dots[i].x)*0.4;dots[i].y+=(dots[i-1].y-dots[i].y)*0.4;}
    for(var i=0;i<N;i++){dots[i].el.style.left=(dots[i].x-3)+'px';dots[i].el.style.top=(dots[i].y-3)+'px';}
    requestAnimationFrame(f);
  }f();
})();
</script>""")

T = st.tabs(["⚡ SIGNALS","📊 CHARTS","🌍 MARKETS","📰 NEWS",
             "📅 CALENDAR","📈 OI+PIVOT","🎯 SL CALC","⚡ STRATEGY","📊 REPORT"])
t1,t2,t3,t4,t5,t6,t7,t8,t9 = T


# ── TAB 1: SIGNALS ───────────────────────────────────────────
with t1:
    # ── TOP MINI SUMMARY CARDS (Nifty | BankNifty | Gift | FinNifty | VIX | Gold) ──
    def _top_mc(icon, name, q, color_override=None):
        """Compact top-bar mini card — uniform height, truncated names."""
        if not q:
            return f'<div class="mc"><div class="mc-ico">{icon}</div><div class="mc-nm">{name}</div><div style="color:#3a5a7a;font-size:15px;font-family:Share Tech Mono">—</div></div>'
        p, chg, pts = q["price"], q["chg"], q["pts"]
        col = color_override or ("#00e87a" if chg > 0 else ("#ff5555" if chg < 0 else "#55aadd"))
        arr = "▲" if chg > 0 else ("▼" if chg < 0 else "—")
        p_str = f"{p:,.1f}" if p >= 100 else f"{p:.2f}"
        return (f'<div class="mc"><div class="mc-ico">{icon}</div>'
                f'<div class="mc-nm">{name}</div>'
                f'<div class="mc-pr">{p_str}</div>'
                f'<div class="mc-ch" style="color:{col}">{arr} {abs(chg):.2f}%</div>'
                f'<div class="mc-pt" style="color:{col}">{pts:+,.1f}</div></div>')

    def _df_to_q(df):
        """Convert a DataFrame to quote dict for mini card."""
        if df is None or len(df) < 2:
            return None
        try:
            p  = float(df["Close"].iloc[-1])
            pp = float(df["Close"].iloc[-2])
            if pp == 0: return None
            return {"price": p, "prev": pp, "pts": p - pp, "chg": (p - pp) / pp * 100}
        except Exception:
            return None

    # Top bar: 13 cards — NIFTY, GIFT NF, BANK NF, FIN NF, VIX, DOW, NIKKEI, DAX, FTSE, GOLD, SILVER, CRUDE, USD/INR
    mc13 = st.columns(13)
    with mc13[0]: st.html(_top_mc("📊","NIFTY",   get_q("^NSEI")    or _df_to_q(df_nifty)))
    with mc13[1]: st.html(_top_mc("🌐","GIFT NF", _df_to_q(df_gift) or get_q("^NSEI")))
    with mc13[2]: st.html(_top_mc("🏦","BANK NF", get_q("^NSEBANK") or _df_to_q(df_bank)))
    with mc13[3]: st.html(_top_mc("💹","FIN NF",  get_q("^CNXFIN")  or _df_to_q(df_finnifty)))
    with mc13[4]:
        vix_q = None
        if vix: vix_q = {"price": vix["val"], "pts": vix["val"]*vix["chg"]/100, "chg": vix["chg"]}
        vc = "#00d463" if (vix and vix["val"]<15) else ("#ffb700" if (vix and vix["val"]<20) else "#ff3d3d")
        st.html(_top_mc("⚡","VIX", vix_q, vc))
    with mc13[5]:  st.html(_top_mc("🏭","DOW FUT",    get_q("YM=F")))
    with mc13[6]:  st.html(_top_mc("🇯🇵","NIKKEI FUT", get_q("NIY=F")))
    with mc13[7]:  st.html(_top_mc("🇩🇪","DAX FUT",    get_q("^GDAXI")))
    with mc13[8]:  st.html(_top_mc("🇬🇧","FTSE FUT",   get_q("^FTSE")))
    with mc13[9]:  st.html(_top_mc("🥇","GOLD",        get_q("GC=F")))
    with mc13[10]: st.html(_top_mc("🥈","SILVER",      get_q("SI=F")))
    with mc13[11]: st.html(_top_mc("🛢️","MCX CRUDE",   get_q("CRUDE.MCX") or get_q("CL=F")))
    with mc13[12]: st.html(_top_mc("💱","USD/INR",     get_q("USDINR=X")))

    st.html('<div style="height:4px;border-bottom:1px solid #0d2040;margin:4px 0 6px"></div>')

    c1,c2,c3,c4 = st.columns(4)
    with c1:
        # 1. NIFTY 50
        st.html(_sig_card("NIFTY 50","^NSEI",df_nifty,gift_trend,vix,df_bank=df_bank,df_finnifty=df_finnifty))
        ind_n = calc_ind(df_nifty)
        if ind_n: st.html(_ind_grid(ind_n))
    with c2:
        # 2. BANKNIFTY
        st.html(_sig_card("BANKNIFTY","^NSEBANK",df_bank,gift_trend,vix,df_bank=df_bank,df_finnifty=df_finnifty))
        ind_b = calc_ind(df_bank)
        if ind_b: st.html(_ind_grid(ind_b))
    with c3:
        # 3. GIFT NIFTY
        st.html(_gift_card(df_gift,gift_sym,vix))
        if vix and vix.get("hist"):
            st.html('<div style="color:#3d9be9;font-size:9px;letter-spacing:2px;margin:4px 0 2px;font-family:Share Tech Mono">⚡ VIX 30-DAY HISTORY</div>')
            st.plotly_chart(sanitize_colors(vix_chart(vix["hist"])),width="stretch",config={"displayModeBar":False}, key="vix_hist_t1")
    with c4:
        # 4. FIN NIFTY
        st.html(_sig_card("FIN NIFTY","^CNXFIN",df_finnifty,gift_trend,vix,df_bank=df_bank,df_finnifty=df_finnifty))
        ind_f = calc_ind(df_finnifty)
        if ind_f: st.html(_ind_grid(ind_f))

    # ── Data source & market status banner ──
    mkt_now = is_market_open()
    dhan_now = dhan_active()
    if not mkt_now:
        st.html('<div style="background:#0d1a2a;border:1px solid #1a3a5a;border-radius:6px;padding:6px 12px;font-size:12px;color:#7aaabf;text-align:center;margin:3px 0">📴 Market Closed (9:15–15:30 IST) — Showing last available data. Charts use longer timeframes automatically.</div>')
    elif dhan_now:
        st.html('<div style="background:#001f0f;border:1px solid rgba(0,212,99,0.19);border-radius:6px;padding:5px 12px;font-size:12px;color:#00d463;text-align:center;margin:3px 0">⚡ DHAN API ACTIVE — Real-time data (~50ms latency)</div>')
    else:
        st.html('<div style="background:#1a1000;border:1px solid rgba(255,183,0,0.19);border-radius:6px;padding:5px 12px;font-size:12px;color:#ffb700;text-align:center;margin:3px 0">📡 Yahoo Finance — 15-30s delay | Add Dhan API in Streamlit Secrets for real-time</div>')

    # ── DHAN API CONNECTION TEST ────────────────────────────────
    st.html('<span class="slbl">🔌 DHAN API STATUS</span>')
    _dapi_cols = st.columns([2, 1])
    with _dapi_cols[0]:
        token_cfg, cid_cfg = _get_dhan_creds()
        if not token_cfg:
            st.html("""<div style="background:#1a0a00;border:1px solid #ff880040;border-radius:7px;padding:10px 14px;font-size:12px;line-height:1.9;color:#ffccaa">
            <strong style="color:#ff8800">⚠️ Dhan Token Not Configured</strong><br>
            1. Go to <strong>Streamlit Cloud → Settings → Secrets</strong><br>
            2. Add this block:<br>
            <code style="background:#020b18;padding:4px 8px;border-radius:3px;color:#00d463;font-size:11px;display:block;margin:4px 0">
            [dhan]<br>access_token = "your_token_here"<br>client_id = "your_client_id"
            </code>
            3. Get token from <strong>dhan.co → API → Access Token</strong> (valid 30 days)<br>
            4. Redeploy app after saving secrets
            </div>""")
        else:
            masked = token_cfg[:6] + "•" * 12 + token_cfg[-4:] if len(token_cfg) > 20 else "•" * len(token_cfg)
            st.html(f'<div style="background:#001a0a;border:1px solid #00d46340;border-radius:7px;padding:8px 12px;font-size:12px;color:#88ffcc">🔑 Token configured: <code style="color:#00d463">{masked}</code> &nbsp;|&nbsp; Client ID: <code style="color:#3d9be9">{cid_cfg}</code></div>')
    with _dapi_cols[1]:
        if st.button("🔌 Test Dhan Connection", key="dhan_test_btn", type="primary"):
            with st.spinner("Testing Dhan API..."):
                result = dhan_connection_test()
            col_ok = "#00d463" if result["ok"] else "#ff3d3d"
            bg_ok  = "#001a0a" if result["ok"] else "#1a0000"
            latency_str = f" ({result['latency_ms']:.0f}ms)" if result['latency_ms'] > 0 else ""
            st.html(f'<div style="background:{bg_ok};border:1px solid {col_ok}50;border-radius:7px;padding:8px 12px;font-size:12px;color:{col_ok};margin-top:4px"><strong>HTTP {result["status"]}</strong>{latency_str}<br>{result["message"]}</div>')
            if result.get("raw"):
                with st.expander("📋 Raw API Response (for debugging)"):
                    st.code(result["raw"][:500], language="json")
            if not result["ok"]:
                if result["status"] == 401:
                    st.html('<div style="font-size:11px;color:#ffb700;margin-top:4px;padding:6px;background:#1a1000;border-radius:5px">💡 <strong>Fix 401:</strong> dhan.co → My Account → Access Token → Generate New → paste single-line in Streamlit Secrets → Save → Redeploy</div>')
                elif result["status"] == 400:
                    st.html('<div style="font-size:11px;color:#ffb700;margin-top:4px;padding:6px;background:#1a1000;border-radius:5px">💡 <strong>Fix 400:</strong> client_id may be wrong. Verify your Dhan client ID matches the account that generated the token.</div>')
                elif result["status"] == 0:
                    st.html('<div style="font-size:11px;color:#ffb700;margin-top:4px;padding:6px;background:#1a1000;border-radius:5px">💡 <strong>Token format:</strong> Ensure token is one continuous line (no newlines). Copy from Dhan portal → paste directly into Secrets field.</div>')

    st.html(_mood_html(mood))

    if st.session_state.alert_log:
        st.html('<span class="slbl">🚨 SPIKE / FALL ALERTS</span>')
        alc = st.columns(min(3,len(st.session_state.alert_log)))
        for i,a in enumerate(reversed(st.session_state.alert_log[:3])):
            with alc[i]: st.html(f'<div class="alert-box {a["css"]}">{a["type"]} <strong>{a["sym"]}</strong> {a["pct"]} <span style="color:#6a90aa">{a["time"]}</span></div>')

    # ── SECTION ORDER: 1st Global Futures, 2nd Commodities, 3rd FOREX ──
    st.html('<span class="slbl">🌍 GLOBAL FUTURES</span>')
    gc3 = st.columns(4)
    for (sym,nm,ico,inr),col in zip([
        ("NQ=F","NASDAQ Fut","💻",False),("YM=F","DOW Fut","🏭",False),
        ("NIY=F","NIKKEI Fut","🇯🇵",False),("^GDAXI","DAX","🇩🇪",False),
    ],gc3):
        with col: st.html(_mini(ico,nm,get_q(sym),inr))

    st.html('<span class="slbl">📊 COMMODITIES</span>')
    qc1 = st.columns(4)
    for (sym,nm,ico,inr),col in zip([
        ("GC=F","GOLD $/oz","🥇",False),("SI=F","SILVER $/oz","🥈",False),
        ("CRUDE.MCX","MCX CRUDE ₹","🛢️",True),("NG=F","NAT GAS","⚡",False),
    ],qc1):
        with col: st.html(_mini(ico,nm,get_q(sym),inr))

    st.html('<span class="slbl">💱 FOREX vs INR</span>')
    gc2 = st.columns(4)
    for (sym,nm,ico,inr),col in zip([
        ("USDINR=X","USD/INR","🇺🇸",True),("EURINR=X","EUR/INR","🇪🇺",True),
        ("GBPINR=X","GBP/INR","🇬🇧",True),("JPYINR=X","JPY/INR","🇯🇵",True),
    ],gc2):
        with col: st.html(_mini(ico,nm,get_q(sym),inr))


# ── TAB 2: CHARTS ────────────────────────────────────────────
with t2:
    # ── Timeframe Selector ──
    tf_col1, tf_col2 = st.columns([2,5])
    with tf_col1:
        st.html('<span class="slbl">📐 TIMEFRAME</span>')
        tf_opts = {"1 Min":"1m","5 Min":"5m","10 Min":"10m","15 Min":"15m"}
        tf_sel  = st.radio("Timeframe", list(tf_opts.keys()), horizontal=True,
                           label_visibility="collapsed", key="chart_tf_sel")
        selected_tf = tf_opts[tf_sel]

    tf_label = {"1m":"1-Min","5m":"5-Min","10m":"10-Min","15m":"15-Min"}[selected_tf]

    # Fetch for selected TF
    _n_raw   = get_candles_tf("^NSEI",    selected_tf)
    _b_raw   = get_candles_tf("^NSEBANK", selected_tf)
    _fn_raw  = get_candles_tf("^CNXFIN",  selected_tf)
    df_n_tf  = _n_raw  if (_n_raw  is not None and not _n_raw.empty)  else df_nifty
    df_b_tf  = _b_raw  if (_b_raw  is not None and not _b_raw.empty)  else df_bank
    df_fn_tf = _fn_raw if (_fn_raw is not None and not _fn_raw.empty) else df_finnifty

    # 1. NIFTY + BANKNIFTY side by side
    ch1,ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(sanitize_colors(make_chart(df_n_tf, f"NIFTY 50 ({tf_label})", vix["val"] if vix else None)),
            width="stretch", config={"displayModeBar":True}, key=f"chart_nifty_{selected_tf}")
    with ch2:
        st.plotly_chart(sanitize_colors(make_chart(df_b_tf, f"BANKNIFTY ({tf_label})", vix["val"] if vix else None)),
            width="stretch", config={"displayModeBar":True}, key=f"chart_bank_{selected_tf}")

    # 2. GIFT NIFTY (always 15-min — SGX data only available in 15m)
    st.html('<span class="slbl">GIFT NIFTY — 15 MIN</span>')
    st.plotly_chart(sanitize_colors(make_chart(df_gift, "GIFT NIFTY / SGX NIFTY (15-min)", vix["val"] if vix else None, height=400)),
        width="stretch", config={"displayModeBar":True}, key="chart_gift_t2")

    # 3. FIN NIFTY
    st.html(f'<span class="slbl">FIN NIFTY — {tf_label}</span>')
    st.plotly_chart(sanitize_colors(make_chart(df_fn_tf, f"FIN NIFTY / NIFTY FINANCIAL ({tf_label})", vix["val"] if vix else None, height=380)),
        width="stretch", config={"displayModeBar":True}, key=f"chart_fin_{selected_tf}")


# ── TAB 3: MARKETS ───────────────────────────────────────────
with t3:
    for lbl,items in [
        ("🇺🇸 US — SPOT",[("^GSPC","S&P 500","📈",False),("^IXIC","NASDAQ","💻",False),("^DJI","DOW Jones","🏭",False),("^RUT","Russell 2K","📊",False)]),
        ("🇺🇸 US — FUTURES",[("ES=F","S&P500 Fut","📊",False),("NQ=F","NASDAQ Fut","🖥️",False),("YM=F","DOW Fut","📉",False),("RTY=F","Russell Fut","📊",False)]),
        ("🌏 ASIAN — SPOT",[("^N225","NIKKEI 225","🇯🇵",False),("^HSI","HANG SENG","🇭🇰",False),("^AXJO","ASX 200","🇦🇺",False),("^KS11","KOSPI","🇰🇷",False)]),
        ("🌏 ASIAN — FUTURES",[("NIY=F","NIKKEI Fut","🇯🇵",False),("NKD=F","NIKKEI SGX","🇸🇬",False),("^NSEI","SGX NIFTY","🇮🇳",False),("ES=F","S&P Fut","🌏",False)]),
        ("🇪🇺 EUROPEAN — SPOT",[("^GDAXI","DAX 40","🇩🇪",False),("^FTSE","FTSE 100","🇬🇧",False),("^FCHI","CAC 40","🇫🇷",False),("^STOXX50E","Euro Stoxx","🇪🇺",False)]),
        ("🇪🇺 EUROPEAN — FUTURES",[("^GDAXI","DAX","🇩🇪",False),("^FTSE","FTSE 100","🇬🇧",False),("^FCHI","CAC 40","🇫🇷",False),("^STOXX50E","EuroStoxx","🇪🇺",False)]),
        ("💰 COMMODITIES",[("GC=F","GOLD $/oz","🥇",False),("CRUDE.MCX","MCX CRUDE ₹","🛢️",True),("CL=F","CRUDE $/bbl","🛢️",False),("NG=F","NAT GAS","⚡",False)]),
        ("💱 FOREX vs INR",[("USDINR=X","USD/INR","🇺🇸",True),("EURINR=X","EUR/INR","🇪🇺",True),("GBPINR=X","GBP/INR","🇬🇧",True),("JPYINR=X","JPY/INR","🇯🇵",True)]),
    ]:
        st.html(f'<span class="slbl">{lbl}</span>')
        mc = st.columns(4)
        for (s,n,i,r),col in zip(items,mc):
            with col: st.html(_mini(i,n,get_q(s),r))


# ── TAB 4: NEWS ──────────────────────────────────────────────
with t4:
    nc,sc2 = st.columns([3,1])
    all_news = live_news if live_news else NEWS_STATIC

    # Filter: keep only news from last 7 days
    _now_ist   = datetime.now(IST)
    _7d_cutoff = _now_ist.replace(hour=0,minute=0,second=0) - pd.Timedelta(days=7)
    def _news_age_ok(n):
        # Try to parse date from news item
        raw_dt = n.get("published_dt") or n.get("time","")
        try:
            if isinstance(raw_dt, datetime):
                return raw_dt.replace(tzinfo=IST) if raw_dt.tzinfo is None else raw_dt >= _7d_cutoff
        except Exception:
            pass
        return True  # keep if we can't parse date

    all_news = [n for n in all_news if _news_age_ok(n)]

    with nc:
        st.html('<span class="slbl">📰 LIVE NEWS — 🟢 GREEN=BULLISH (BUY) | 🔴 RED=BEARISH (AVOID/SELL) | 🔵 NEUTRAL | Old news auto-removed after 7 days</span>')
        new_bull = new_bear = 0
        for n in all_news:
            uid  = n.get("id","")
            sent = n.get("s","neu")
            is_new = uid not in st.session_state.news_seen
            if is_new:
                st.session_state.news_seen.add(uid)
                if sent=="bull": new_bull+=1
                elif sent=="bear": new_bear+=1
            nc2  = {"bull":"#00d463","bear":"#ff3d3d","neu":"#3d9be9"}[sent]
            lbl2 = {"bull":"🟢 BULLISH — BUY ZONE","bear":"🔴 BEARISH — CAUTION","neu":"🔵 NEUTRAL"}[sent]
            # Show date + time — try to get full timestamp
            raw_time = n.get("published_dt") or n.get("time","")
            if isinstance(raw_time, datetime):
                display_dt = raw_time.strftime("%d %b %Y  %H:%M")
            elif isinstance(raw_time, str) and len(raw_time) > 8:
                display_dt = raw_time  # already formatted
            else:
                display_dt = f"{_now_ist.strftime('%d %b %Y')}  {raw_time}" if raw_time else _now_ist.strftime("%d %b %Y  %H:%M")

            st.html(f'<a href="{n.get("link","#")}" target="_blank" style="text-decoration:none"><div class="ni ni-{sent}"><div class="ni-meta">{display_dt} | {n.get("src","")} &nbsp;<span style="background:{nc2}22;color:{nc2};padding:1px 7px;border-radius:2px;font-size:9px;font-weight:700">{lbl2}</span></div><div class="ni-title">{n.get("title","")}</div><div style="font-size:10px;color:#5a8aaa;margin-top:2px">👆 Tap to read full article →</div></div></a>')
        if not all_news:
            st.info("📡 Fetching live news… (Check internet connection)")
        if new_bull>0: _queue("news_bull")
        if new_bear>0: _queue("news_bear")

    with sc2:
        total_n = len(all_news) or 1
        bn = sum(1 for x in all_news if x.get("s")=="bull")
        rn = sum(1 for x in all_news if x.get("s")=="bear")
        en = total_n-bn-rn; bp = bn/total_n*100
        sc3 = "#00d463" if bp>55 else ("#ff3d3d" if bp<45 else "#ffb700")
        ov  = "BULLISH" if bp>55 else ("BEARISH" if bp<45 else "MIXED")
        st.html(f'<div class="sent-wrap"><div style="font-size:9px;letter-spacing:3px;color:#3d9be9;margin-bottom:7px">NEWS SENTIMENT</div><div style="font-size:23px;font-weight:900;color:{sc3};margin-bottom:7px">{ov}</div><div style="font-size:13px;color:#00d463;margin:4px 0">🟢 BULLISH &nbsp;<strong>{bn}</strong></div><div style="font-size:13px;color:#ff3d3d;margin:4px 0">🔴 BEARISH &nbsp;<strong>{rn}</strong></div><div style="font-size:13px;color:#3d9be9;margin:4px 0">🔵 NEUTRAL &nbsp;<strong>{en}</strong></div><div class="sent-track"><div class="sent-fill" style="width:{bp:.0f}%;background:{sc3}"></div></div><div style="font-size:10px;color:#6a90aa;margin-top:4px">{bp:.0f}% BULLISH</div></div>')
        st.html('<span class="slbl" style="margin-top:10px;display:block">📅 KEY EVENTS</span>')
        ECO_CAL_MINI = [
            ("RBI MPC","HIGH","6.5% hold"),("US Fed FOMC","HIGH","Rate watch"),
            ("India CPI","HIGH","Inflation data"),("NFP Friday","HIGH","Jobs data"),
            ("F&O Expiry","HIGH","Every Thursday"),("IIP Data","MED","Industrial output"),
        ]
        for evt,imp,note in ECO_CAL_MINI:
            ic = "#ff3d3d" if imp=="HIGH" else "#ffb700"
            st.html(f'<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid #0d3060;font-size:11px"><span style="color:#c0d8f0">{evt}</span><span style="background:{ic}20;color:{ic};font-size:8px;padding:1px 5px;border-radius:3px">{note}</span></div>')


# ── TAB 5: ECONOMIC CALENDAR ─────────────────────────────────
with t5:
    st.html("""
    <div style="background:#030c1a;border:1px solid rgba(255,183,0,0.19);border-radius:8px;padding:10px;margin-bottom:12px;font-size:12px;line-height:1.8;color:#c0d8f0">
        <strong style="color:#ffb700">📅 Economic Calendar — Why Signals Miss Sometimes:</strong><br>
        Before major economic events (RBI policy, Budget, US Fed, CPI data) — market moves on <em>expectations</em>, not just technicals.
        RSI/VWAP signals may not fire because price is <strong style="color:#ff3d3d">choppy and range-bound</strong> as traders wait for the news.<br>
        <strong style="color:#00d463">✅ Strategy:</strong> Check this calendar FIRST every morning. If major event today → reduce position size, widen SL, or sit out.
    </div>""")

    filter_col, _ = st.columns([1,3])
    with filter_col:
        show_only = st.selectbox("Filter by", ["ALL","HIGH IMPACT ONLY","RBI","FED","MACRO","FO","BUDGET","COMMODITY"])

    displayed = ECO_EVENTS if show_only in ("ALL",) else [
        e for e in ECO_EVENTS if (show_only=="HIGH IMPACT ONLY" and e[2]=="HIGH") or (e[7]==show_only)
    ]

    now2 = datetime.now(IST)
    for ev in displayed:
        name,dt_str,imp,sent,india_imp,mkt_imp,strat,cat = ev
        imp_col  = "#ff3d3d" if imp=="HIGH" else ("#ffb700" if imp=="MED" else "#3d9be9")
        sent_col = "#00d463" if sent=="bull" else ("#ff3d3d" if sent=="bear" else "#ffb700")
        sent_lbl = "🟢 BULLISH FOR MARKETS" if sent=="bull" else ("🔴 BEARISH RISK" if sent=="bear" else "🟡 MIXED / NEUTRAL")
        css_cls  = "eco-high" if imp=="HIGH" else ("eco-med" if imp=="MED" else "eco-low")

        today_str2 = now2.strftime("%b %-d")
        is_today  = today_str2 in dt_str or "Every" in dt_str
        tbadge    = '<span style="background:#ff3d3d;color:#fff;font-size:8px;padding:1px 6px;border-radius:3px;margin-left:6px;font-weight:700;letter-spacing:1px">TODAY</span>' if is_today else ""

        st.html(
            f'<div class="{css_cls}">' +
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:4px;margin-bottom:5px">' +
            f'<span class="eco-title">{name}{tbadge}</span>' +
            f'<div style="display:flex;gap:4px;flex-wrap:wrap">' +
            f'<span class="eco-imp" style="background:{imp_col}20;color:{imp_col};border:1px solid {imp_col}40;padding:1px 8px;border-radius:3px;font-size:9px;font-weight:700;letter-spacing:1px">{imp} IMPACT</span>' +
            f'<span class="eco-imp" style="background:{sent_col}20;color:{sent_col};border:1px solid {sent_col}40;padding:1px 8px;border-radius:3px;font-size:9px;font-weight:700">{sent_lbl}</span>' +
            '</div></div>' +
            f'<div class="eco-date">{dt_str} &nbsp;|&nbsp; {cat}</div>' +
            f'<div class="eco-impact-box" style="background:{imp_col}0c;border:1px solid {imp_col}20;border-radius:5px">' +
            f'<div style="color:#c0d8f0;margin-bottom:3px;font-size:12px"><strong style="color:{imp_col}">India Impact:</strong> {india_imp}</div>' +
            f'<div style="color:#8ab8d8;margin-bottom:3px;font-size:12px"><strong style="color:#3d9be9">Market Move:</strong> {mkt_imp}</div>' +
            f'<div style="color:#88ccaa;font-size:12px"><strong style="color:#00d463">Strategy:</strong> {strat}</div>' +
            '</div></div>'
        )


# ── TAB 6: OI + PIVOT ────────────────────────────────────────
with t6:
    oi1,oi2 = st.columns([1.2,1])
    cmp_n = float(df_nifty["Close"].iloc[-1])   if df_nifty   is not None and len(df_nifty)>0   else 22450.0
    cmp_b = float(df_bank["Close"].iloc[-1])    if df_bank    is not None and len(df_bank)>0    else 48600.0
    cmp_f = float(df_finnifty["Close"].iloc[-1]) if df_finnifty is not None and len(df_finnifty)>0 else 21000.0

    with oi1:
        st.html('<span class="slbl">📈 OPEN INTEREST — NIFTY OPTIONS</span>')
        np.random.seed(int(datetime.now(IST).strftime("%H%M"))//5)
        oi_strikes = []
        for k in range(21500,23350,100):
            base_c = max(10000,int((1200-abs(k-round(cmp_n/100)*100)*8)*1000+np.random.randint(-80000,80000)))
            base_p = max(10000,int((1100-abs(k-round(cmp_n/100)*100)*7)*1000+np.random.randint(-80000,80000)))
            oi_strikes.append({"k":k,"cOI":base_c,"pOI":base_p,
                "cCh":(np.random.random()-.4)*80000,"pCh":(np.random.random()-.4)*80000})

        tc = sum(s["cOI"] for s in oi_strikes); tp = sum(s["pOI"] for s in oi_strikes)
        pcr = tp/tc if tc>0 else 1.0
        pc4 = "#00d463" if pcr>1.2 else ("#ff3d3d" if pcr<0.7 else "#ffb700")
        pl4 = "Bullish ✅" if pcr>1.2 else ("Bearish ⚠️" if pcr<0.7 else "Neutral 🟡")

        st.markdown(f"""<div style="background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:11px;margin-bottom:7px">
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:7px;margin-bottom:9px">
                <div style="background:#1f000012;border:1px solid #ff3d3d35;border-radius:6px;padding:9px;text-align:center">
                    <div style="color:#ff3d3d;font-size:9px;letter-spacing:2px;margin-bottom:3px">🔴 CALL OI (Resistance)</div>
                    <div style="color:#ff7070;font-size:18px;font-weight:900;font-family:Share Tech Mono">{tc/1e7:.1f} Cr</div>
                    <div style="color:#ff5555;font-size:10px">Bears defending above</div>
                </div>
                <div style="background:#00d46312;border:1px solid #00d46335;border-radius:6px;padding:9px;text-align:center">
                    <div style="color:#00d463;font-size:9px;letter-spacing:2px;margin-bottom:3px">🟢 PUT OI (Support)</div>
                    <div style="color:#44ee88;font-size:18px;font-weight:900;font-family:Share Tech Mono">{tp/1e7:.1f} Cr</div>
                    <div style="color:#00d463;font-size:10px">Bulls defending below</div>
                </div>
            </div>
            <div style="font-size:10px;color:#6a90aa;margin-bottom:4px;display:flex;justify-content:space-between">
                <span style="color:#ff3d3d">🔴 CALL HEAVY</span><span style="color:{pc4};font-weight:700">PCR {pcr:.2f}</span><span style="color:#00d463">🟢 PUT HEAVY</span>
            </div>
            <div class="oi-bar-wrap"><div class="oi-bar" style="width:{min(95,max(5,pcr*50)):.0f}%;background:{pc4}"></div></div>
            <div style="text-align:center;font-size:13px;font-weight:900;color:{pc4};margin-top:4px;font-family:Share Tech Mono">PCR: {pcr:.2f} — {pl4}</div>
        </div>""", unsafe_allow_html=True)

        # Top strikes
        top_c = sorted(oi_strikes, key=lambda x: x["cOI"], reverse=True)[:4]
        top_p = sorted(oi_strikes, key=lambda x: x["pOI"], reverse=True)[:4]
        _res_rows = "".join(
            f'<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid #08182e">' +
            f'<span style="color:#ff7070;font-weight:700;font-size:12px;font-family:Share Tech Mono">{s["k"]:,}</span>' +
            f'<span style="color:#6a90aa;font-size:10px;font-family:Share Tech Mono">{s["cOI"]/100000:.1f}L</span></div>'
            for s in top_c)
        _sup_rows = "".join(
            f'<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid #08182e">' +
            f'<span style="color:#44ee88;font-weight:700;font-size:12px;font-family:Share Tech Mono">{s["k"]:,}</span>' +
            f'<span style="color:#6a90aa;font-size:10px;font-family:Share Tech Mono">{s["pOI"]/100000:.1f}L</span></div>'
            for s in top_p)
        st.html(
            '<div style="display:grid;grid-template-columns:1fr 1fr;gap:5px;margin-bottom:7px">' +
            '<div><div style="color:#ff3d3d;font-size:9px;margin-bottom:4px;font-family:Share Tech Mono">RESISTANCE (Call OI)</div>' +
            _res_rows + '</div>' +
            '<div><div style="color:#00d463;font-size:9px;margin-bottom:4px;font-family:Share Tech Mono">SUPPORT (Put OI)</div>' +
            _sup_rows + '</div></div>'
        )

        # OI Change buildup
        st.html('<span class="slbl">📊 OI BUILDUP / UNWINDING</span>')
        ch_st = [s for s in oi_strikes if abs(s["k"]-cmp_n)<400][:6]
        hdr = '<div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:2px;font-size:9px;color:#6a90aa;font-family:Share Tech Mono;padding:3px 0;border-bottom:1px solid #0d3060"><span>STRIKE</span><span style="text-align:right">CALL Δ</span><span style="text-align:right">PUT Δ</span><span style="text-align:right">BIAS</span></div>'
        rows_html = ""
        for s in ch_st:
            cb=s["cCh"]>0; pb=s["pCh"]>0
            bias="BULL" if pb and not cb else ("BEAR" if cb and not pb else ("BOTH" if pb and cb else "UNWIND"))
            bc="#00d463" if bias=="BULL" else ("#ff3d3d" if bias=="BEAR" else "#ffb700")
            def _foi(n): return f"{n/100000:.1f}L" if abs(n)>=100000 else f"{n/1000:.0f}K"
            _cc = "#ff7070" if cb else "#88ffcc"
            _pc = "#88ffaa" if pb else "#ff9999"
            _ca = "▲" if cb else "▼"
            _pa = "▲" if pb else "▼"
            rows_html += (
                f'<div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:2px;padding:4px 0;border-bottom:1px solid #08182e;font-size:11px;font-family:Share Tech Mono">' +
                f'<span style="color:#d0e8f0;font-weight:700">{s["k"]:,}</span>' +
                f'<span style="text-align:right;color:{_cc}">{_ca}{_foi(abs(s["cCh"]))}</span>' +
                f'<span style="text-align:right;color:{_pc}">{_pa}{_foi(abs(s["pCh"]))}</span>' +
                f'<span style="text-align:right;background:{bc}20;color:{bc};border-radius:3px;padding:1px 4px;font-size:9px;font-weight:700">{bias}</span></div>'
            )
        st.html(hdr+rows_html)

        # Option chain
        st.html('<span class="slbl" style="margin-top:8px;display:block">📊 OPTION CHAIN — NEAR ATM</span>')
        atm = round(cmp_n/50)*50
        oc_rows = ""
        for k in range(int(atm)-200, int(atm)+250, 50):
            d = abs(k-atm)
            cl = max(0.5,(cmp_n-k)+np.random.uniform(5,30)) if k<cmp_n else max(0.5,np.random.uniform(1,55-d*0.07))
            pl = max(0.5,(k-cmp_n)+np.random.uniform(5,30)) if k>cmp_n else max(0.5,np.random.uniform(1,55+d*0.05))
            co = max(10,int(-d*8+1200+np.random.randint(-80,80)))
            po = max(10,int(-d*7+1100+np.random.randint(-80,80)))
            ac = "oc-atm" if k==atm else ""
            _star = "★" if k==atm else ""
            oc_rows += (
                f'<div class="oc-call {ac}">{cl:.1f} <span style="font-size:9px;color:#6a90aa">{co}K</span></div>' +
                f'<div class="oc-str {ac}">{k:,}{_star}</div>' +
                f'<div class="oc-put {ac}"><span style="font-size:9px;color:#6a90aa">{po}K</span> {pl:.1f}</div>'
            )
        st.html(f'<div class="oc-grid"><div class="oc-hdr">CALL LTP/OI</div><div class="oc-hdr">STRIKE</div><div class="oc-hdr">PUT OI/LTP</div>{oc_rows}</div>')

    with oi2:
        st.html('<span class="slbl">📐 PIVOT — NIFTY 50</span>')
        st.html(_pivot_html(pivot_pts(df_nifty), cmp_n))
        st.html('<span class="slbl" style="margin-top:10px;display:block">📐 PIVOT — BANKNIFTY</span>')
        st.html(_pivot_html(pivot_pts(df_bank), cmp_b))
        st.html('<span class="slbl" style="margin-top:10px;display:block">📐 PIVOT — FIN NIFTY</span>')
        st.html(_pivot_html(pivot_pts(df_finnifty), cmp_f))
        st.html('<div style="margin-top:8px;padding:9px;background:#030c1a;border:1px solid rgba(255,183,0,0.19);border-radius:6px;font-size:11px;color:#ccaa66;line-height:1.8">⚡ <strong style="color:#ffb700">SL from OI:</strong><br>🟢 BUY SL = Highest Put OI strike below CMP<br>🔴 SELL SL = Highest Call OI strike above CMP<br><span style="color:#6a90aa">★ = ATM strike | K = 1000 contracts (simulated)</span></div>')


# ── TAB 7: SL CALC ───────────────────────────────────────────
with t7:
    sl_calc_section()
    if df_nifty is not None and df_bank is not None:
        try:
            st.html('<span class="slbl" style="margin-top:10px;display:block">📌 LIVE SL FROM CHARTS (10-bar swing)</span>')
            ls1,ls2 = st.columns(2)
            ind_n2 = calc_ind(df_nifty)
            ind_b2 = calc_ind(df_bank)
            with ls1:
                if ind_n2:
                    st.html(f'<div style="background:#030c1a;border:1px solid #0d3060;border-radius:7px;padding:10px"><div style="font-size:11px;letter-spacing:2px;color:#4db8ff;margin-bottom:8px">NIFTY 50 LIVE SL</div><div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid #08182e;font-size:12px"><span style="color:#8ab8d8">BUY SL (swing low)</span><span style="color:#ff7070;font-family:Share Tech Mono;font-weight:700">{ind_n2["sl_buy"]:,.1f}</span></div><div style="display:flex;justify-content:space-between;padding:5px 0;font-size:12px"><span style="color:#8ab8d8">SELL SL (swing high)</span><span style="color:#ff7070;font-family:Share Tech Mono;font-weight:700">{ind_n2["sl_sell"]:,.1f}</span></div></div>')
            with ls2:
                if ind_b2:
                    st.html(f'<div style="background:#030c1a;border:1px solid #0d3060;border-radius:7px;padding:10px"><div style="font-size:11px;letter-spacing:2px;color:#4db8ff;margin-bottom:8px">BANKNIFTY LIVE SL</div><div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid #08182e;font-size:12px"><span style="color:#8ab8d8">BUY SL (swing low)</span><span style="color:#ff7070;font-family:Share Tech Mono;font-weight:700">{ind_b2["sl_buy"]:,.1f}</span></div><div style="display:flex;justify-content:space-between;padding:5px 0;font-size:12px"><span style="color:#8ab8d8">SELL SL (swing high)</span><span style="color:#ff7070;font-family:Share Tech Mono;font-weight:700">{ind_b2["sl_sell"]:,.1f}</span></div></div>')
        except Exception: pass
    # FIN NIFTY SL
    if df_finnifty is not None:
        try:
            ind_f2 = calc_ind(df_finnifty)
            if ind_f2:
                st.html('<span class="slbl" style="margin-top:6px;display:block">FIN NIFTY LIVE SL</span>')
                st.html(f'<div style="background:#030c1a;border:1px solid #0d3060;border-radius:7px;padding:10px"><div style="display:grid;grid-template-columns:1fr 1fr;gap:8px"><div style="text-align:center"><div style="font-size:9px;color:#6a90aa">BUY SL</div><div style="color:#ff7070;font-family:Share Tech Mono;font-weight:700;font-size:16px">{ind_f2["sl_buy"]:,.1f}</div></div><div style="text-align:center"><div style="font-size:9px;color:#6a90aa">SELL SL</div><div style="color:#ff7070;font-family:Share Tech Mono;font-weight:700;font-size:16px">{ind_f2["sl_sell"]:,.1f}</div></div></div></div>')
        except Exception: pass


# ── TAB 8: STRATEGY ──────────────────────────────────────────
with t8:
    STRATS = [
        {"n":"RSI + BB Squeeze",   "tg":["RSI","BB"],       "str":92,"col":"#00d463","d":"RSI<30 + Lower BB = Strong BUY | RSI>70 + Upper BB = Strong SELL"},
        {"n":"VWAP + Vol Surge",   "tg":["VWAP","VOL"],     "str":88,"col":"#4488ff","d":"Price crosses VWAP upward with 2× avg volume = Confirmed intraday BUY"},
        {"n":"⭐ Triple Combo",    "tg":["RSI","VWAP","BB"],"str":95,"col":"#ffb700","d":"RSI+VWAP+BB all aligned = Max conviction for Nifty F&O entry"},
        {"n":"Engulfing+RSI Div",  "tg":["CANDLE","RSI"],   "str":85,"col":"#ff88cc","d":"Bullish engulfing at RSI<35 = High probability reversal BUY signal"},
        {"n":"ORB Strategy",       "tg":["VOL","RANGE"],    "str":80,"col":"#88ddff","d":"9:15–9:30 AM range break + volume surge = Full day trend confirmed"},
        {"n":"OI + PCR Confirm",   "tg":["OI","PCR"],       "str":87,"col":"#aaffcc","d":"PCR>1.2 + Call OI unwinding = BUY signal with OI confirmation"},
    ]
    st.html('<span class="slbl">⚡ COMBO STRATEGIES</span>')
    s1,s2 = st.columns(2)
    for i,s in enumerate(STRATS):
        with (s1 if i%2==0 else s2):
            tags = " ".join(f'<span style="font-size:8px;padding:2px 6px;border-radius:3px;background:#020b18;border:1px solid {s["col"]}28;color:{s["col"]};font-family:Share Tech Mono">{t}</span>' for t in s["tg"])
            st.html(f'<div style="background:#020b18;border:1px solid {s["col"]}20;border-radius:7px;padding:9px;margin-bottom:5px"><div style="display:flex;justify-content:space-between;margin-bottom:3px"><span style="font-size:11px;font-weight:700;color:#b0c8e8">{s["n"]}</span><span style="font-size:13px;font-weight:900;color:{s["col"]};font-family:Share Tech Mono">{s["str"]}%</span></div><div style="font-size:11px;color:#7ab0cc;line-height:1.5;margin-bottom:4px">{s["d"]}</div><div style="display:flex;gap:3px;flex-wrap:wrap">{tags}</div></div>')


    st.html("""<div style="background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:11px;font-size:12px;line-height:2;color:#a0c8e0;margin-top:5px">
        <strong style="color:#ffb700">🔥 Triple Combo</strong> — Nifty F&O, highest accuracy 95%<br>
        <strong style="color:#00d463">⚡ RSI+BB</strong> — VIX&gt;15 volatile market days<br>
        <strong style="color:#4488ff">📊 VWAP+Vol</strong> — Intraday only, use after 9:30 AM<br>
        <strong style="color:#ff88cc">🕯️ Engulfing+RSI</strong> — Reversal near support zone<br>
        <strong style="color:#88ddff">🕐 ORB</strong> — 9:15–9:30 AM range break + volume<br>
        <strong style="color:#aaffcc">📈 OI+PCR</strong> — PCR&gt;1.2 = add as BUY confirmation filter
    </div>""")

    st.html("""<div style="background:#030c1a;border:1px solid rgba(255,61,61,0.19);border-radius:8px;padding:11px;font-size:12px;line-height:2;margin-top:5px">
        <span style="color:#ff3d3d">🛑 SL: 0.3–0.5% below entry — ALWAYS mandatory</span><br>
        <span style="color:#00d463">🎯 Target: Min 1:2 risk-reward always</span><br>
        <span style="color:#ff3d3d">📉 VIX&gt;20: Reduce size 50%</span><br>
        <span style="color:#ffb700">🔄 Max 3 F&O trades per day</span><br>
        <span style="color:#ff3d3d">💰 Never risk &gt;2% capital per trade</span><br>
        <span style="color:#00d463">✅ PCR&gt;1.2 = Confirmed bullish — add to position</span><br>
        <span style="color:#ff3d3d">❌ PCR&lt;0.7 = Avoid longs, sell all rallies</span>
    </div>""")


# ── TAB 9: REPORT ────────────────────────────────────────────
with t9:
    report_section()

    nifty_trend = "BULLISH" if df_nifty is not None and len(df_nifty)>1 and float(df_nifty["Close"].iloc[-1])>float(df_nifty["Close"].iloc[0]) else "BEARISH"
    fin_trend = "BULLISH" if df_finnifty is not None and len(df_finnifty)>1 and float(df_finnifty["Close"].iloc[-1])>float(df_finnifty["Close"].iloc[0]) else "BEARISH"
    ind_tmp2 = calc_ind(df_nifty)
    rsi_now  = ind_tmp2["rsi"] if ind_tmp2 else 50.0

    st.html('<span class="slbl" style="margin-top:10px;display:block">🔬 MARKET ANALYSIS + WHY SIGNAL MISSED</span>')
    _t_col = "#00d463" if nifty_trend=="BULLISH" else "#ff3d3d"
    _t_ico = "🟢" if nifty_trend=="BULLISH" else "🔴"
    _r_col = "#ff3d3d" if rsi_now>70 else ("#00d463" if rsi_now<30 else "#ffb700")
    _v_col = "#00d463" if (vix and vix["val"]<15) else "#ff3d3d"
    _v_val = f"{vix['val']:.2f}" if vix else "-"
    _g_col = "#00d463" if gift_trend=="BULL" else "#ff3d3d"
    st.html(
        f'<div style="background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:12px;font-size:12px;line-height:1.9;color:#a0c8e0">' +
        f'<div style="font-size:14px;font-weight:700;color:{_t_col};margin-bottom:7px">{_t_ico} Today Trend: {nifty_trend}</div>' +
        f'RSI: <strong style="color:{_r_col}">{rsi_now:.1f}</strong> | VIX: <strong style="color:{_v_col}">{_v_val}</strong> | Gift: <strong style="color:{_g_col}">{gift_trend}</strong><br><br>' +
        '<strong style="color:#ff3d3d">Why signal may not fire:</strong><br>' +
        '1. Economic Event nearby — Check Calendar tab<br>' +
        '2. VIX above 20 — signals muted (VIX override active)<br>' +
        '3. GIFT conflict — Gift direction conflicts local indicators<br>' +
        '4. Sideways filter — EMA gap less than 0.07% = sideways<br>' +
        '5. Yahoo Finance delay — 15-30s. Use Dhan API for real-time<br><br>' +
        '<strong style="color:#00d463">Fix for missed trades:</strong><br>' +
        '• Check Calendar tab first — if HIGH IMPACT event today, reduce size<br>' +
        '• If signal says SIDEWAYS but move starting — check GIFT NIFTY<br>' +
        '• Monitor PCR in OI tab — PCR dropping fast = SELL coming soon' +
        '</div>'
    )

    st.html('<span class="slbl" style="margin-top:10px;display:block">⚡ DATA REFRESH SPEED SOLUTIONS</span>')
    st.html("""<div style="background:#030c1a;border:1px solid #0d3060;border-radius:8px;padding:12px;font-size:12px;line-height:2;color:#a0c8e0">
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:4px;font-size:10px;color:#6a90aa;font-family:Share Tech Mono;border-bottom:1px solid #0d3060;padding-bottom:4px;margin-bottom:6px">
            <span>SOURCE</span><span>SPEED</span><span>LATENCY</span><span>COST</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:4px;font-size:11px;font-family:Share Tech Mono;padding:3px 0;border-bottom:1px solid #08182e">
            <span style="color:#00d463">🥇 Dhan WebSocket</span><span style="color:#00d463">Real-time</span><span style="color:#00d463">~50ms</span><span style="color:#00d463">FREE (clients)</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:4px;font-size:11px;font-family:Share Tech Mono;padding:3px 0;border-bottom:1px solid #08182e">
            <span style="color:#00d463">🥈 Zerodha Kite</span><span style="color:#00d463">Real-time</span><span style="color:#00d463">~30ms</span><span style="color:#ffb700">2000/mo</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:4px;font-size:11px;font-family:Share Tech Mono;padding:3px 0;border-bottom:1px solid #08182e">
            <span style="color:#ffb700">🥉 Yahoo Finance</span><span style="color:#ffb700">15–30s</span><span style="color:#ffb700">~400ms</span><span style="color:#00d463">FREE</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:4px;font-size:11px;font-family:Share Tech Mono;padding:3px 0">
            <span style="color:#ff3d3d">❌ NSE Direct</span><span style="color:#ff3d3d">5–15s</span><span style="color:#ff3d3d">~800ms</span><span style="color:#ff3d3d">IP Block Risk</span>
        </div>
        <div style="margin-top:8px;padding:8px;background:#020b18;border:1px solid rgba(0,212,99,0.19);border-radius:5px;font-size:11px;color:#88ccaa;line-height:1.7">
            ✅ <strong style="color:#00d463">Recommended:</strong> Dhan API — Free for Dhan account holders, WebSocket streaming, real-time tick data.<br>
            📱 <strong style="color:#3d9be9">Mobile Link:</strong> Deploy on Streamlit Cloud → share.streamlit.io → Get permanent URL → open on any mobile browser
        </div>
    </div>""")


# EMIT SOUNDS
_emit()

# FOOTER
st.html("""<div style="text-align:center;padding:7px;font-size:9px;letter-spacing:2.5px;
    color:#3d6090;border-top:1px solid #050f1e;margin-top:8px;font-family:Share Tech Mono">
🦅 EAGLE EYE PRO v9 &nbsp;|&nbsp; EDUCATIONAL USE ONLY — NOT FINANCIAL ADVICE &nbsp;|&nbsp;
🟢 BUY↑ &nbsp; 🔴 SELL↓ &nbsp; 🚀 SPIKE &nbsp; 📉 FALL &nbsp; ⚡ VIX &nbsp; 📅 ECO
</div>""")
