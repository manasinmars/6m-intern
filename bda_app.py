"""
bda_app.py — Battle Damage Assessment Streamlit UI  v2
Priority-based fusion  |  150m × 150m grid system
Area-based DB: area → grid → targets

FIX LOG:
  - Tables now rendered via st.components.v1.html() so HTML is never
    sanitised / printed as raw text by Streamlit.
  - table-layout:fixed + explicit nth-child widths → consistent columns.

Run:  streamlit run bda_app.py
"""

import html as _html
from datetime import date, datetime, time, timedelta

import streamlit as st
import streamlit.components.v1 as _components   # ← key: isolated iframe renderer

from bda_core import (
    SOURCES, PRIORITY, TARGET_LIST, DAMAGE_KEYWORD_OPTIONS, DB_FILE,
    lat_lon_to_grid, get_area_name,
    extract_damage_value, damage_label, damage_color,
    compute_fused_damage, format_dtg_display,
    extract_text_from_pdf,
    parse_report_sections,
    load_db, save_db, update_target_report,
    process_pdf_report, process_multiple_pdfs,
    query_by_area, get_all_areas, get_area_summary,
)

# ═══════════════════════════════════════════════════════════════════════════
# PAGE CONFIG
# ═══════════════════════════════════════════════════════════════════════════
st.set_page_config(
    page_title="BDA INTEL SYSTEM v2",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ═══════════════════════════════════════════════════════════════════════════
# GLOBAL CSS  — injected via st.markdown (layout + chrome only, no tables)
# ═══════════════════════════════════════════════════════════════════════════
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Rajdhani:wght@400;500;600;700&family=Orbitron:wght@400;700;900&display=swap');

:root {
  --bg:      #080c10;
  --surface: #0d1520;
  --card:    #111d2e;
  --border:  #1e3a5a;
  --accent:  #00d4ff;
  --accent2: #ff6b35;
  --text:    #c8dff0;
  --dim:     #6a8aaa;
  --gold:    #f5a623;
  --p1:      #ffd700;
  --p2:      #00d4ff;
  --p3:      #8899aa;
}
html, body, .stApp { background: var(--bg) !important; color: var(--text) !important; }
.stApp { font-family: 'Rajdhani', sans-serif; font-size: 1rem; }

.bda-header {
  background: linear-gradient(135deg,#060e1a 0%,#0d1f35 50%,#060e1a 100%);
  border-bottom: 2px solid var(--accent);
  padding: 18px 32px 14px;
  display: flex; align-items: center; gap: 20px;
  box-shadow: 0 4px 30px rgba(0,212,255,0.15);
  margin-bottom: 8px;
}
.bda-header h1 {
  font-family: 'Orbitron', monospace; color: var(--accent);
  font-size: 1.6rem; letter-spacing: 4px; margin: 0;
  text-shadow: 0 0 20px rgba(0,212,255,0.6);
}
.bda-header .sub { font-family:'Share Tech Mono',monospace; color:var(--dim); font-size:0.72rem; letter-spacing:2px; }

.stTabs [data-baseweb="tab-list"] { background:var(--surface)!important; border-bottom:1px solid var(--border)!important; gap:0!important; }
.stTabs [data-baseweb="tab"] {
  font-family:'Orbitron',monospace!important; font-size:0.7rem!important; letter-spacing:3px!important;
  color:var(--dim)!important; padding:12px 28px!important; border-bottom:3px solid transparent!important; background:transparent!important;
}
.stTabs [aria-selected="true"] { color:var(--accent)!important; border-bottom-color:var(--accent)!important; background:rgba(0,212,255,0.04)!important; }

.stTextInput>div>div>input,.stTextArea textarea,.stNumberInput>div>div>input {
  background:var(--card)!important; border:1px solid var(--border)!important;
  color:var(--text)!important; font-family:'Share Tech Mono',monospace!important;
  border-radius:4px!important; font-size:0.9rem!important;
}
.stTextInput>div>div>input:focus,.stTextArea textarea:focus {
  border-color:var(--accent)!important; box-shadow:0 0 0 2px rgba(0,212,255,0.15)!important;
}
.stSelectbox>div>div { background:var(--card)!important; border:1px solid var(--border)!important; }
.stFileUploader>div { background:var(--card)!important; border:2px dashed var(--border)!important; border-radius:8px!important; }
.stFileUploader:hover>div { border-color:var(--accent)!important; }
.stButton>button {
  font-family:'Orbitron',monospace!important; font-size:0.7rem!important; letter-spacing:2px!important;
  background:transparent!important; border:1px solid var(--accent)!important; color:var(--accent)!important;
  padding:10px 24px!important; border-radius:4px!important; transition:all .2s!important;
}
.stButton>button:hover { background:rgba(0,212,255,0.12)!important; box-shadow:0 0 16px rgba(0,212,255,0.3)!important; }

.area-header {
  font-family:'Orbitron',monospace; font-size:1.05rem; letter-spacing:3px;
  color:var(--gold); border-left:4px solid var(--gold);
  padding:12px 0 12px 20px; margin:28px 0 8px;
  background:linear-gradient(90deg,rgba(245,166,35,0.10) 0%,transparent 100%);
  display:flex; align-items:center; justify-content:space-between;
}
.area-badge {
  font-family:'Share Tech Mono',monospace; font-size:0.72rem; color:var(--dim);
  background:rgba(245,166,35,0.10); border:1px solid rgba(245,166,35,0.3);
  padding:3px 10px; border-radius:3px; letter-spacing:1px;
}
.grid-sub-header {
  font-family:'Share Tech Mono',monospace; font-size:0.82rem; color:var(--accent);
  padding:6px 0 4px 22px; margin:10px 0 2px;
  border-left:2px solid var(--border);
  display:flex; align-items:center; justify-content:space-between;
}
.grid-sub-badge { font-family:'Share Tech Mono',monospace; font-size:0.68rem; color:var(--dim); padding:2px 8px; }

.query-meta { font-family:'Share Tech Mono',monospace; font-size:0.78rem; color:var(--dim); padding:8px 0 14px; letter-spacing:1px; }
.empty-db-msg { font-family:'Share Tech Mono',monospace; color:var(--dim); text-align:center; padding:60px 20px; border:1px dashed var(--border); border-radius:8px; margin-top:20px; }
.empty-db-msg .icon { font-size:2.5rem; margin-bottom:12px; }
.empty-db-msg .title { color:var(--accent); font-family:'Orbitron',monospace; letter-spacing:3px; font-size:0.9rem; margin-bottom:8px; }
label,.stSelectbox label { color:var(--dim)!important; font-family:'Rajdhani',sans-serif!important; letter-spacing:1px; }
div[data-testid="stAlert"] { background:var(--card)!important; border:1px solid var(--border)!important; }
.scanlines { position:fixed; top:0; left:0; width:100%; height:100%; pointer-events:none; z-index:9999;
  background:repeating-linear-gradient(0deg,transparent,transparent 2px,rgba(0,0,0,0.03) 2px,rgba(0,0,0,0.03) 4px); }
.eng-header { font-family:'Orbitron',monospace; font-size:0.9rem; color:#ff6b35; letter-spacing:3px;
  border-left:4px solid #ff6b35; padding:10px 0 10px 18px; margin:16px 0 8px;
  background:linear-gradient(90deg,rgba(255,107,53,0.08) 0%,transparent 100%); }
.unit-damage-label { font-family:'Orbitron',monospace; font-size:0.65rem; color:var(--accent); letter-spacing:2px; margin-bottom:4px; }
</style>
<div class="scanlines"></div>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# TABLE  — CSS lives inside the iframe so Streamlit cannot strip it
# ═══════════════════════════════════════════════════════════════════════════

_TABLE_INNER_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Orbitron:wght@400;700&display=swap');

* { box-sizing: border-box; margin: 0; padding: 0; }
body { background: transparent; padding: 2px 0; }

/* ── Core table ── */
.dmg-table {
  width: 100%;
  table-layout: fixed;          /* fixed layout — columns honour explicit widths */
  border-collapse: collapse;
  font-family: 'Share Tech Mono', monospace;
  font-size: 0.76rem;
}

/* ── Header ── */
.dmg-table thead th {
  background: #0d1520;
  color: #00d4ff;
  font-family: 'Orbitron', monospace;
  font-size: 0.57rem;
  letter-spacing: 1.4px;
  padding: 9px 8px 9px 10px;
  text-align: left;
  border-bottom: 2px solid #1e3a5a;
  border-top: 1px solid #1e3a5a;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ── Cells ── */
.dmg-table tbody td {
  padding: 8px 8px 8px 10px;
  border-bottom: 1px solid rgba(30,58,90,0.55);
  color: #c8dff0;
  vertical-align: top;
  overflow: hidden;
  word-break: break-word;
  line-height: 1.45;
}
.dmg-table tbody tr:hover td { background: rgba(0,212,255,0.04); }

/* ── Fixed column widths (must match header count) ──
   1:TARGET  2:STR  3:UPDATED  4:HUMINT  5:IMINT  6:SITREP  7:FUSED  8:STATUS  9:ASSESS */
.dmg-table th:nth-child(1), .dmg-table td:nth-child(1) { width: 175px; max-width: 175px; }
.dmg-table th:nth-child(2), .dmg-table td:nth-child(2) { width:  42px; max-width:  42px; text-align: center; }
.dmg-table th:nth-child(3), .dmg-table td:nth-child(3) { width:  94px; max-width:  94px; }
.dmg-table th:nth-child(4), .dmg-table td:nth-child(4) { width: 155px; max-width: 155px; }
.dmg-table th:nth-child(5), .dmg-table td:nth-child(5) { width: 155px; max-width: 155px; }
.dmg-table th:nth-child(6), .dmg-table td:nth-child(6) { width: 155px; max-width: 155px; }
.dmg-table th:nth-child(7), .dmg-table td:nth-child(7) { width: 148px; max-width: 148px; }
.dmg-table th:nth-child(8), .dmg-table td:nth-child(8) { width:  86px; max-width:  86px; }
.dmg-table th:nth-child(9), .dmg-table td:nth-child(9) { width: 215px; max-width: 215px; }

/* ── Asset name ── */
.asset-name {
  color: #e0f4ff;
  font-weight: 600;
  letter-spacing: 0.4px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ── Source cells ── */
.src-val { display: block; font-weight: 700; margin-bottom: 2px; white-space: nowrap; }
.src-txt {
  display: block; color: #6a8aaa; font-size: 0.67rem; margin-bottom: 1px;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.src-ts  { display: block; color: #4a6280; font-size: 0.60rem; white-space: nowrap; }
.winner-cell { background: rgba(255,215,0,0.04) !important; border-left: 2px solid #f5a623 !important; }

/* ── Fused bar ── */
.bar-wrap  { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
.bar-bg    { flex: 1; height: 5px; background: rgba(255,255,255,0.07); border-radius: 3px; overflow: hidden; min-width: 40px; }
.bar-fill  { height: 100%; border-radius: 3px; }
.bar-pct   { font-size: 0.80rem; font-weight: 700; min-width: 32px; text-align: right; white-space: nowrap; }

/* ── Damage chip ── */
.dmg-chip {
  display: inline-block; padding: 2px 6px; border-radius: 3px;
  font-size: 0.65rem; font-weight: 700; letter-spacing: 0.7px; white-space: nowrap;
}

/* ── Priority badge ── */
.pb {
  display: inline-block; padding: 1px 4px; border-radius: 2px;
  font-size: 0.55rem; font-weight: 700; letter-spacing: 0.7px; margin-left: 3px;
  vertical-align: middle;
}
.pb1 { background: rgba(255,215,0,0.15); color: #ffd700; border: 1px solid rgba(255,215,0,0.35); }
.pb2 { background: rgba(0,212,255,0.15); color: #00d4ff; border: 1px solid rgba(0,212,255,0.35); }
.pb3 { background: rgba(136,153,170,0.15); color: #8899aa; border: 1px solid rgba(136,153,170,0.35); }

/* ── Per-unit row ── */
.pu-wrap { margin-top: 5px; display: flex; flex-wrap: wrap; gap: 2px; }
.pu-item {
  display: inline-block; padding: 1px 5px; border-radius: 2px;
  font-size: 0.57rem; background: rgba(255,255,255,0.04);
  border: 1px solid rgba(255,255,255,0.08); white-space: nowrap;
}

/* ── Assessment / summary (clamp to 3 lines) ── */
.summ {
  color: #6a8aaa; font-size: 0.70rem; line-height: 1.4;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
}
</style>
"""


def _src_cell(rec: dict, src: str) -> tuple[str, str]:
    """(inner_html, extra_class) for a source column."""
    sd = rec.get(src)
    if not sd or not isinstance(sd, dict):
        return '<span style="color:#4a5a70">—</span>', ""
    val    = sd.get("value", 0)
    txt    = _html.escape(str(sd.get("text", ""))[:38].replace("\n", " "))
    ts     = _html.escape(format_dtg_display(sd.get("timestamp", "")))
    col    = damage_color(val)
    fs     = rec.get("fused_source") or ""
    winner = src in fs.split("+")
    star   = ' <span style="color:#f5a623">★</span>' if winner else ""
    cls    = "winner-cell" if winner else ""
    inner  = (
        f'<span class="src-val" style="color:{col}">{val}%{star}</span>'
        f'<span class="src-txt">{txt}</span>'
        f'<span class="src-ts">{ts}</span>'
    )
    return inner, cls


def _build_table_html(targets_dict: dict, show_summary: bool = True) -> str:
    """Complete self-contained HTML string (CSS + table)."""
    if not targets_dict:
        return _TABLE_INNER_CSS + "<p style='color:#4a5a70;font-family:monospace;padding:10px'>— NO TARGETS —</p>"

    summ_th = '<th>ASSESSMENT</th>' if show_summary else ""
    rows    = ""

    for asset, rec in targets_dict.items():
        fv      = rec.get("fused_damage", 0)
        fs      = rec.get("fused_source") or ""
        col     = damage_color(fv)
        lbl     = damage_label(fv)
        str_    = rec.get("strength", "?")
        last_up = _html.escape(format_dtg_display(str(rec.get("last_updated", "—"))))
        ae      = _html.escape(str(asset))

        h_html, h_cls = _src_cell(rec, "HUMINT")
        i_html, i_cls = _src_cell(rec, "IMINT")
        s_html, s_cls = _src_cell(rec, "SITREP")

        # Fused source badge
        fs_badge = ""
        if fs:
            p    = PRIORITY.get(fs.split("+")[0], 3)
            fse  = _html.escape(fs)
            fs_badge = f'<span class="pb pb{p}">P{p}&nbsp;{fse}</span>'

        # Per-unit breakdown
        per_unit = rec.get("per_unit", [])
        pu_html  = ""
        if per_unit and len(per_unit) > 1:
            items = "".join(
                f'<span class="pu-item" style="color:{damage_color(u.get("damage_value",0))}">'
                f'U{i+1}:{u.get("damage_value",0)}%</span>'
                for i, u in enumerate(per_unit)
            )
            pu_html = f'<div class="pu-wrap">{items}</div>'

        # Summary
        summ_td = ""
        if show_summary:
            summ    = _html.escape(str(rec.get("summary", ""))[:200].replace("\n", " "))
            summ_td = f'<td><div class="summ">{summ}</div></td>'

        rows += f"""
        <tr>
          <td class="asset-name" title="{ae}">{ae}</td>
          <td style="color:#00d4ff;font-weight:600;text-align:center">{str_}</td>
          <td style="color:#6a8aaa;font-size:0.70rem">{last_up}</td>
          <td class="{h_cls}">{h_html}</td>
          <td class="{i_cls}">{i_html}</td>
          <td class="{s_cls}">{s_html}</td>
          <td>
            <div class="bar-wrap">
              <div class="bar-bg"><div class="bar-fill" style="width:{fv}%;background:{col}"></div></div>
              <span class="bar-pct" style="color:{col}">{fv}%</span>
            </div>
            {fs_badge}
            {pu_html}
          </td>
          <td><span class="dmg-chip" style="background:{col}22;color:{col};border:1px solid {col}55">{lbl}</span></td>
          {summ_td}
        </tr>"""

    return f"""
    {_TABLE_INNER_CSS}
    <table class="dmg-table">
      <thead>
        <tr>
          <th>TARGET</th>
          <th>STR</th>
          <th>UPDATED</th>
          <th>HUMINT <span class="pb pb1">P1</span></th>
          <th>IMINT <span class="pb pb2">P2</span></th>
          <th>SITREP <span class="pb pb3">P3</span></th>
          <th>FUSED DMG</th>
          <th>STATUS</th>
          {summ_th}
        </tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>"""


def render_table(targets_dict: dict, show_summary: bool = True):
    """
    Render damage table inside an isolated iframe via st.components.v1.html.
    This bypasses Streamlit's HTML sanitiser entirely.
    Height is calculated from row count so the iframe never clips content.
    """
    n        = max(len(targets_dict), 1)
    row_h    = 82    # px per data row (allows for 3-line cells)
    thead_h  = 46    # header row
    padding  = 16    # bottom buffer
    height   = thead_h + n * row_h + padding
    _components.html(_build_table_html(targets_dict, show_summary), height=height, scrolling=False)


# ═══════════════════════════════════════════════════════════════════════════
# HEADER
# ═══════════════════════════════════════════════════════════════════════════
st.markdown("""
<div class="bda-header">
  <div>
    <div class="sub">CLASSIFIED // PRIORITY-BASED INTEL FUSION</div>
    <h1>⬡ BDA INTEL SYSTEM v2</h1>
    <div class="sub">BATTLE DAMAGE ASSESSMENT · AREA → GRID TRACKING · HUMINT P1 · IMINT P2 · SITREP P3</div>
  </div>
</div>
""", unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# SESSION STATE
# ═══════════════════════════════════════════════════════════════════════════
if "db" not in st.session_state:
    st.session_state.db = load_db()
db = st.session_state.db

if "flash_msgs" not in st.session_state:
    st.session_state.flash_msgs = []


def _flash(msg: str, level: str = "success"):
    st.session_state.flash_msgs.append((msg, level))


def _show_flash():
    if st.session_state.flash_msgs:
        for msg, level in st.session_state.flash_msgs:
            getattr(st, level if level in ("success", "error", "info", "warning") else "info")(msg)
        st.session_state.flash_msgs = []


def _safe_rerun():
    try:
        st.rerun()
    except AttributeError:
        pass


# ═══════════════════════════════════════════════════════════════════════════
# TABS
# ═══════════════════════════════════════════════════════════════════════════
tab_ingest, tab_query, tab_db, tab_eng = st.tabs([
    "  ⬡ INGEST REPORT  ",
    "  ◈ QUERY BDA  ",
    "  ▣ DATABASE  ",
    "  ⚙ ENGINEERING MODE  ",
])


# ───────────────────────────────────────────────────────────────────────────
# TAB 1 — INGEST
# ───────────────────────────────────────────────────────────────────────────
with tab_ingest:
    st.markdown("<br>", unsafe_allow_html=True)
    _show_flash()

    st.markdown("##### 📄 UPLOAD PDF REPORTS (Max 3)")
    uploaded_files = st.file_uploader(
        "Drop up to 3 PDF report files (SITREP, HUMINT, IENT)",
        type=["pdf"],
        accept_multiple_files=True,
        label_visibility="collapsed",
    )

    if uploaded_files:
        if len(uploaded_files) > 3:
            st.warning("⚠️ Maximum 3 PDFs allowed. Only the first 3 will be processed.")
            uploaded_files = uploaded_files[:3]

        st.markdown(f"**📎 {len(uploaded_files)} file(s) selected:**")
        for uf in uploaded_files:
            st.markdown(f"- `{uf.name}`")

        if st.button("⬡  PROCESS ALL PDFs", key="process_pdfs", use_container_width=True):
            pdf_list = [(uf.name, uf.read()) for uf in uploaded_files]
            with st.spinner(f"Extracting & parsing {len(pdf_list)} PDF(s)…"):
                msgs, updated = process_multiple_pdfs(pdf_list, db)

            for m in msgs:
                ms = m.strip()
                if not ms:
                    continue
                lvl = "error" if (ms.startswith("❌") or ms.startswith("⚠")) else \
                      "success" if ms.startswith("✅") else "info"
                _flash(m, lvl)

            if updated:
                save_db(db)
                st.session_state.db = db
                _flash(f"📊 {len(updated)} target(s) updated in database.", "success")

            _safe_rerun()


# ───────────────────────────────────────────────────────────────────────────
# TAB 2 — QUERY BDA
# ───────────────────────────────────────────────────────────────────────────
with tab_query:
    st.markdown("<br>", unsafe_allow_html=True)

    if not db:
        st.markdown("""
        <div class="empty-db-msg">
          <div class="icon">📭</div>
          <div class="title">DATABASE EMPTY</div>
          <div>No reports ingested yet. Go to
          <b style="color:var(--accent)">INGEST REPORT</b> tab first.</div>
        </div>""", unsafe_allow_html=True)
    else:
        qc1, qc2 = st.columns([2, 1], gap="large")
        with qc1:
            st.markdown("##### 🔍 SEARCH")
            all_areas   = get_all_areas(db)
            placeholder = f"e.g. {all_areas[0]}" if all_areas else "e.g. Karachi, G_18415_43226, S-400"
            q_input = st.text_input(
                "Search by area name, grid ID, or target",
                placeholder=placeholder,
                label_visibility="collapsed",
                key="q_input",
            )
        with qc2:
            st.markdown("##### 📅 DATE RANGE")
            q_days = st.number_input(
                "Last N days", min_value=1, max_value=3650, value=30,
                label_visibility="collapsed", key="q_days",
            )

        if all_areas:
            st.markdown(
                '<div style="font-family:\'Share Tech Mono\',monospace;font-size:0.72rem;'
                'color:var(--dim);letter-spacing:1px;margin-bottom:4px">▸ AREAS: '
                + " · ".join(
                    f'<b style="color:var(--accent)">{_html.escape(a)}</b>' for a in all_areas
                )
                + "</div>",
                unsafe_allow_html=True,
            )

        if st.button("◈  RUN QUERY", use_container_width=True, key="run_query") and q_input.strip():
            results = query_by_area(db, q_input.strip(), days=int(q_days))
            if not results:
                st.error(f"❌ No results matching **'{q_input}'** in the last {q_days} days.")
                st.markdown("**Available areas:** " + " · ".join(f"`{a}`" for a in all_areas if a))
            else:
                unique_areas = {r["area_name"] for r in results}
                st.markdown(f"""
                <div class='query-meta'>
                  ▸ QUERY: <b style='color:var(--accent)'>{_html.escape(q_input)}</b>
                  &nbsp;·&nbsp; AREAS: {len(unique_areas)}
                  &nbsp;·&nbsp; GRIDS: {len(results)}
                  &nbsp;·&nbsp; RANGE: last {q_days} day(s)
                  &nbsp;·&nbsp; RUN: {datetime.now().strftime('%Y-%m-%d %H:%M')}
                </div>""", unsafe_allow_html=True)

                area_results: dict[str, list] = {}
                for r in results:
                    area_results.setdefault(r["area_name"], []).append(r)

                for area_name, area_grids in area_results.items():
                    total_tgts = sum(len(r["filtered_targets"]) for r in area_grids)
                    st.markdown(f"""
                    <div class="area-header">
                      <span>🌍 {_html.escape(area_name)}</span>
                      <span class="area-badge">{len(area_grids)} GRID(S) · {total_tgts} TARGET(S)</span>
                    </div>""", unsafe_allow_html=True)

                    for r in area_grids:
                        gid   = r["grid_id"]
                        gdata = r["grid_data"]
                        clat  = gdata.get("center_lat", 0)
                        clon  = gdata.get("center_lon", 0)
                        st.markdown(f"""
                        <div class="grid-sub-header">
                          <span>📍 {_html.escape(gid)}</span>
                          <span class="grid-sub-badge">CENTER: {clat:.4f}, {clon:.4f}</span>
                        </div>""", unsafe_allow_html=True)
                        render_table(r["filtered_targets"], show_summary=True)


# ───────────────────────────────────────────────────────────────────────────
# TAB 3 — DATABASE
# ───────────────────────────────────────────────────────────────────────────
with tab_db:
    st.markdown("<br>", unsafe_allow_html=True)

    area_summaries = get_area_summary(db)
    total_areas    = len(area_summaries)
    total_grids    = sum(s["total_grids"]   for s in area_summaries)
    total_targets  = sum(s["total_targets"] for s in area_summaries)

    col_d1, col_d2 = st.columns([3, 1])
    with col_d1:
        st.markdown(
            f"<div class='query-meta'>▸ AREAS: {total_areas} &nbsp;·&nbsp; "
            f"GRIDS: {total_grids} &nbsp;·&nbsp; TARGETS: {total_targets}</div>",
            unsafe_allow_html=True,
        )
    with col_d2:
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🔄 RELOAD", key="reload_db"):
                st.session_state.db = load_db()
                _safe_rerun()
        with c2:
            if st.button("🗑️ CLEAR", key="clear_db"):
                st.session_state.db = {}
                save_db({})
                _safe_rerun()

    if not db:
        st.markdown("""
        <div class="empty-db-msg">
          <div class="icon">🗄️</div>
          <div class="title">DATABASE IS EMPTY</div>
          <div>No records found. Ingest a report first.</div>
        </div>""", unsafe_allow_html=True)
    else:
        for summary in area_summaries:
            area_name = summary["area_name"]
            last_upd  = _html.escape(format_dtg_display(summary["last_updated"]))
            st.markdown(f"""
            <div class="area-header">
              <span>🌍 {_html.escape(area_name)}</span>
              <span class="area-badge">
                {summary['total_grids']} GRID(S) · {summary['total_targets']} TARGET(S) · UPDATED: {last_upd}
              </span>
            </div>""", unsafe_allow_html=True)

            sorted_grids = sorted(
                summary["grids"].items(),
                key=lambda x: max(
                    (t.get("last_updated", "") for t in x[1].get("targets", {}).values()),
                    default="",
                ),
                reverse=True,
            )

            for gid, gdata in sorted_grids:
                clat    = gdata.get("center_lat", 0)
                clon    = gdata.get("center_lon", 0)
                targets = gdata.get("targets", {})
                dates   = [t.get("last_updated", "") for t in targets.values()]
                g_last  = _html.escape(format_dtg_display(max(dates)) if dates else "—")
                st.markdown(f"""
                <div class="grid-sub-header">
                  <span>📍 {_html.escape(gid)}</span>
                  <span class="grid-sub-badge">
                    UPDATED: {g_last} &nbsp;|&nbsp;
                    CENTER: {clat:.4f}, {clon:.4f} &nbsp;|&nbsp;
                    {len(targets)} TARGET(S)
                  </span>
                </div>""", unsafe_allow_html=True)
                render_table(targets, show_summary=True)


# ───────────────────────────────────────────────────────────────────────────
# TAB 4 — ENGINEERING MODE
# ───────────────────────────────────────────────────────────────────────────
with tab_eng:
    st.markdown("<br>", unsafe_allow_html=True)
    _show_flash()

    st.markdown("""
    <div class="eng-header">⚙ ENGINEERING MODE — MANUAL REPORT ENTRY WITH PER-UNIT DAMAGE</div>
    """, unsafe_allow_html=True)
    st.markdown(
        '<div style="font-family:\'Share Tech Mono\',monospace;font-size:0.75rem;'
        'color:var(--dim);letter-spacing:1px;margin-bottom:16px">'
        '▸ Enter precise per-unit damage for assets with strength &gt; 1. '
        'Up to 5 unit fields shown; if strength exceeds 5, the 5th value applies to remaining units.'
        '</div>',
        unsafe_allow_html=True,
    )

    st.markdown("**📍 LOCATION & TIMESTAMP**")
    ec1, ec2, ec3, ec4 = st.columns(4)
    with ec1: eng_lat  = st.number_input("Latitude",  value=24.8607, format="%.4f", key="eng_lat")
    with ec2: eng_lon  = st.number_input("Longitude", value=67.0011, format="%.4f", key="eng_lon")
    with ec3: eng_date = st.date_input("Date",  value=date.today(), key="eng_date")
    with ec4: eng_time = st.time_input("Time",  value=time(10, 0),  key="eng_time")

    st.markdown("---")
    st.markdown("**🎯 REPORT DETAILS**")
    er1, er2, er3 = st.columns(3)
    with er1: eng_source   = st.selectbox("Source Type",       SOURCES,                    index=0, key="eng_src")
    with er2: eng_target   = st.selectbox("Target / Asset",    [t.upper() for t in TARGET_LIST], index=0, key="eng_tgt")
    with er3: eng_strength = st.number_input("Strength (units)", min_value=1, max_value=50, value=3, key="eng_str")

    st.markdown("---")
    st.markdown("**💥 PER-UNIT DAMAGE ASSESSMENT**")

    max_fields   = min(int(eng_strength), 5)
    unit_damages = []
    cols         = st.columns(max_fields)

    for u_idx in range(max_fields):
        with cols[u_idx]:
            label = (
                f"Unit {u_idx+1}–{int(eng_strength)}"
                if u_idx == 4 and int(eng_strength) > 5
                else f"Unit {u_idx+1}"
            )
            st.markdown(f'<div class="unit-damage-label">{label}</div>', unsafe_allow_html=True)
            dmg_sel = st.selectbox(
                f"Damage U{u_idx+1}", DAMAGE_KEYWORD_OPTIONS,
                index=7, key=f"eng_udmg_{u_idx}", label_visibility="collapsed",
            )
            unit_damages.append(dmg_sel)

    # Live preview
    if int(eng_strength) > 0:
        st.markdown("---")
        preview_items = "".join(
            f'<span style="display:inline-block;padding:1px 6px;margin:2px;border-radius:2px;'
            f'background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.1);'
            f'font-family:monospace;font-size:0.72rem;color:{damage_color(extract_damage_value(unit_damages[min(i, len(unit_damages)-1)]))}">'
            f'U{i+1}: {extract_damage_value(unit_damages[min(i, len(unit_damages)-1)])}% '
            f'{_html.escape(unit_damages[min(i, len(unit_damages)-1)])}</span> '
            for i in range(int(eng_strength))
        )
        avg_val = round(
            sum(extract_damage_value(unit_damages[min(i, len(unit_damages)-1)])
                for i in range(int(eng_strength))) / int(eng_strength)
        )
        avg_col = damage_color(avg_val)
        st.markdown(
            f'<div style="font-family:\'Share Tech Mono\',monospace;font-size:0.78rem;'
            f'color:var(--dim);margin:8px 0;line-height:2">'
            f'▸ PREVIEW: {preview_items}<br>'
            f'<span style="color:{avg_col};font-weight:700;font-size:0.92rem">'
            f'FUSED AVG: {avg_val}% ({damage_label(avg_val)})</span></div>',
            unsafe_allow_html=True,
        )

    st.markdown("---")

    if st.button("⚙  SUBMIT ENGINEERING REPORT", key="submit_eng", use_container_width=True):
        eng_ts      = datetime.combine(eng_date, eng_time).strftime("%Y-%m-%dT%H:%M:%S")
        eng_grid_id, eng_clat, eng_clon = lat_lon_to_grid(float(eng_lat), float(eng_lon))

        with st.spinner("Resolving area & generating summary…"):
            eng_area = get_area_name(float(eng_lat), float(eng_lon))
            per_unit_details = [
                {"damage_text":  unit_damages[min(u_idx, len(unit_damages)-1)],
                 "damage_value": extract_damage_value(unit_damages[min(u_idx, len(unit_damages)-1)])}
                for u_idx in range(int(eng_strength))
            ]
            primary_damage = unit_damages[0] if unit_damages else "MODERATE"
            rec = update_target_report(
                db, eng_grid_id, eng_area, eng_clat, eng_clon,
                eng_target, eng_source, primary_damage,
                int(eng_strength), eng_ts,
                per_unit_details=per_unit_details,
            )

        save_db(db)
        st.session_state.db = db
        fv = rec["fused_damage"]
        _flash(
            f"✅ **{eng_target}** [{eng_source}] → Grid {eng_grid_id} ({eng_area}) "
            f"| Fused: {fv}% ({damage_label(fv)}) via {rec['fused_source']} "
            f"| Strength: {int(eng_strength)}",
            "success",
        )
        _safe_rerun()