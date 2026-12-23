from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src.ai_guide import analyze_jobs_with_gemini
from src.analyze import (
    compute_skill_demand,
    compute_skill_stacks,
    compute_tiers_and_roadmap,
    deduplicate_for_market,
)
from src.budget import BudgetExceededError, BudgetGuard
from src.expand import QueryExpander
from src.extract import JobExtractor, load_config
from src.normalize import JobPosting
from src.rank import rank_postings
from src.report import export_markdown_report
from src.sources.bundesagentur import fetch_bundesagentur
from src.sources.linkedin import fetch_linkedin
from src.sources.stepstone import fetch_stepstone
from src.sources.watchlist import check_link_still_open, check_watchlist_url
from src.sources.websearch import fetch_google_company_jobs
from src.sources.xing import fetch_xing
from src.store import JobStore

st.set_page_config(page_title="Job Market Radar", page_icon="📡", layout="wide")

CFG = load_config("config.yaml")
STORE = JobStore("data/jobs.db")
BUDGET = BudgetGuard(STORE, max_budget_usd=CFG["budget"]["max_budget_usd"], max_items=CFG["budget"]["max_items_per_source"])
EXTRACTOR = JobExtractor("config.yaml")
EXPANDER = QueryExpander("config.yaml")

# Database starts clean (no auto-loaded sample postings)

# --- Main Page Header + Prominent Budget Meter ---
col_title, col_budget = st.columns([3, 2])
with col_title:
    st.title("📡 Job Market Radar")
    st.caption("Search-first job discovery & market-demand analytics across Germany")
with col_budget:
    spent = BUDGET.spent_this_month()
    remaining = BUDGET.remaining_usd()
    max_b = BUDGET.max_budget_usd
    st.metric(
        label="Monthly Apify Budget Left",
        value=f"${remaining:.2f} / ${max_b:.2f}",
        delta=f"-${spent:.2f} spent this month",
        delta_color="normal",
    )
    st.progress(min(1.0, remaining / max_b if max_b > 0 else 0.0))

# --- Sidebar ---
with st.sidebar:
    st.header("Profile & Settings")
    all_skills = sorted(CFG.get("skills", {}).keys())
    default_my = [s for s in CFG["profile"]["my_skills"] if s in all_skills]
    my_skills = st.multiselect("My Skills", options=all_skills, default=default_my)

    st.divider()
    st.subheader("Cache Management")
    src_to_clear = st.selectbox(
        "Clear specific portal",
        options=["xing", "linkedin", "stepstone", "bundesagentur", "company_site"],
        key="src_clear_sel",
    )
    if st.button(f"🧹 Clear {src_to_clear} cache"):
        deleted = STORE.delete_by_source(src_to_clear)
        st.toast(f"Removed {deleted} {src_to_clear} postings")
        st.rerun()
    if st.button("🗑️ Clear All Cached Jobs"):
        Path("data/jobs.db").unlink(missing_ok=True)
        st.rerun()

    st.divider()
    st.subheader("Saved Searches")
    for ss in STORE.get_saved_searches():
        if st.button(f"▶ {ss['name']} ({ss['location']})", key=f"ss_{ss['id']}"):
            st.session_state["query"] = ss["query"]
            st.session_state["location"] = ss["location"]

    st.divider()
    st.subheader("Company Watchlist")
    wl_comp = st.text_input("Company name", key="wl_comp")
    wl_url = st.text_input("Career URL", key="wl_url")
    if st.button("Add to Watchlist") and wl_comp and wl_url:
        STORE.add_watchlist(wl_comp, wl_url)
        st.success(f"Added {wl_comp}")
    for w in STORE.get_watchlist():
        c1, c2 = st.columns([3, 1])
        c1.write(f"**{w['company']}**")
        if c2.button("Check", key=f"wl_{w['id']}"):
            found = check_watchlist_url(w["company"], w["career_url"])
            ins, _ = STORE.upsert_postings([EXTRACTOR.enrich_posting(p) for p in found])
            STORE.update_watchlist_checked(w["career_url"], ins)
            st.toast(f"{w['company']}: {ins} new postings")

tab_jobs, tab_market = st.tabs(["🔍 Search & Jobs", "📊 Market Demand"])

# --- TAB 1: SEARCH & JOBS ---
with tab_jobs:
    c_q, c_loc = st.columns([3, 1])
    query = c_q.text_input("Search jobs", value=st.session_state.get("query", "Data Analyst"), placeholder="e.g. Data Analyst, ML Engineer, Werkstudent")
    location = c_loc.selectbox("Location", options=CFG["profile"]["preferred_locations"], index=0)

    fc1, fc2, fc3, fc4 = st.columns(4)
    entry_only = fc1.checkbox("Werkstudent / Praktikum / Junior", value=False)
    english_only = fc2.checkbox("English-only OK", value=False)
    remote_only = fc3.checkbox("Remote only", value=False)
    view_mode = fc4.radio("View", ["By source", "All merged"], horizontal=True)

    expanded = EXPANDER.expand(query)
    if expanded:
        st.caption("Expanded terms: " + " · ".join(f"`{t}`" for t in expanded[:8]))

    # Live fetch controls
    b1, b2, b3, b4, b5 = st.columns(5)
    if b1.button("🆓 Refresh Bundesagentur"):
        with st.spinner("Fetching Bundesagentur API..."):
            try:
                ba_jobs = [EXTRACTOR.enrich_posting(p) for p in fetch_bundesagentur(query, location, size=25)]
                ins, upd = STORE.upsert_postings(ba_jobs)
                st.success(f"Bundesagentur: {ins} new, {upd} updated")
            except Exception as e:
                st.error(f"Bundesagentur failed: {e}")

    for col, label, fn, est in [
        (b2, "LinkedIn (~$0.05)", fetch_linkedin, 0.05),
        (b3, "StepStone (~$0.06)", fetch_stepstone, 0.06),
    ]:
        if col.button(label):
            try:
                BUDGET.check_or_raise(est)
                with st.spinner(f"Fetching {label}..."):
                    jobs = [EXTRACTOR.enrich_posting(p) for p in fn(query, location, max_items=50, budget=BUDGET)]
                    ins, upd = STORE.upsert_postings(jobs)
                    st.success(f"{label}: {ins} new, {upd} updated")
            except BudgetExceededError as be:
                st.error(str(be))
            except Exception as e:
                st.error(f"{label} failed: {e}")

    if b4.button("🌐 Company Sites (~$0.03)"):
        try:
            BUDGET.check_or_raise(0.03)
            ats_queries = [
                f'site:jobs.personio.de "{query}" {location}',
                f'site:boards.greenhouse.io "{query}" {location}',
                f'site:jobs.lever.co "{query}" {location}',
                f'site:join.com "{query}" {location}',
            ]
            with st.spinner("Searching Google for company career pages..."):
                known_urls = STORE.get_existing_urls()
                jobs = [EXTRACTOR.enrich_posting(p) for p in fetch_google_company_jobs(ats_queries, max_results_per_query=10, budget=BUDGET, existing_urls=known_urls)]
                ins, upd = STORE.upsert_postings(jobs)
                st.success(f"Company Sites: {ins} new, {upd} updated")
        except BudgetExceededError as be:
            st.error(str(be))
        except Exception as e:
            st.error(f"Company Sites failed: {e}")

    if b5.button("💾 Save Search"):
        STORE.save_search(query, query, location, {"entry_only": entry_only, "english_only": english_only})
        st.toast("Search saved!")
    st.caption("Xing: unavailable (no reliable public Apify actor)")

    all_posts = STORE.get_all_postings()
    ranked = rank_postings(all_posts, expanded, location)

    if entry_only:
        ranked = [p for p in ranked if p.employment_type in ("Werkstudent", "Praktikum", "Junior", "Abschlussarbeit")]
    if english_only:
        ranked = [p for p in ranked if p.english_ok]
    if remote_only:
        ranked = [p for p in ranked if p.remote_flag]

    total_in_db = len(all_posts)
    if len(ranked) == 0 and total_in_db > 0:
        st.warning(f"0 results match your query/filters ({total_in_db} total postings in DB). Try broadening your search or unchecking filters.")
    else:
        st.info(f"Showing **{len(ranked)}** cached results matching your filters ({total_in_db} total in DB).")

    if ranked:
        with st.expander("🤖 Gemini Career Guide for this search", expanded=False):
            if st.button("✨ Analyze 'About the job' with Gemini", key="gemini_search_btn"):
                with st.spinner("Gemini is reading the job descriptions..."):
                    try:
                        guide_md = analyze_jobs_with_gemini(query, location, ranked, my_skills)
                        st.session_state["gemini_guide_search"] = guide_md
                    except Exception as e:
                        st.error(f"Gemini analysis failed: {e}")
            if "gemini_guide_search" in st.session_state:
                st.markdown(st.session_state["gemini_guide_search"])

    def render_card(p: JobPosting, idx: int) -> None:
        with st.container(border=True):
            top1, top2 = st.columns([4, 1])
            top1.markdown(f"**{p.title}** — {p.company} ({p.city or 'Germany'})")
            top2.caption(f"Score: {p.relevance_score} | {p.posted_date or 'n/a'}")
            badges = [f"`{p.source_detail or p.source}`"]
            if p.employment_type:
                badges.append(f"`{p.employment_type}`")
            if p.german_level:
                badges.append(f"`German: {p.german_level}`")
            if p.remote_flag:
                badges.append("`Remote`")
            st.markdown(" ".join(badges))
            if p.skills_required or p.skills_nice:
                st.caption("Skills: " + ", ".join(p.skills_required + p.skills_nice))

            a1, a2, a3, a4 = st.columns([1, 1, 1, 2])
            a1.link_button("Apply", p.apply_url or p.posting_url, type="primary")
            a2.link_button(f"View on {p.source}", p.posting_url)
            if a3.button("Check open", key=f"chk_{p.source}_{p.job_id}_{idx}"):
                st_open = check_link_still_open(p.posting_url)
                STORE.update_open_status(p.source, p.job_id, st_open)
                st.toast(f"Status: {st_open}")
            new_status = a4.selectbox(
                "Status",
                options=["none", "saved", "applied", "interview", "rejected", "hidden"],
                index=["none", "saved", "applied", "interview", "rejected", "hidden"].index(p.app_status),
                key=f"st_{p.source}_{p.job_id}_{idx}",
                label_visibility="collapsed",
            )
            if new_status != p.app_status:
                STORE.update_application_status(p.source, p.job_id, new_status)

    if view_mode == "By source":
        by_src = defaultdict(list)
        for p in ranked:
            by_src[p.source].append(p)
        for src_name in ["linkedin", "stepstone", "xing", "bundesagentur", "company_site"]:
            items = by_src.get(src_name, [])
            with st.expander(f"{src_name.upper()} ({len(items)})", expanded=len(items) > 0):
                if not items:
                    st.caption("No matching cached postings in this lane.")
                for idx, p in enumerate(items[:20]):
                    render_card(p, idx)
    else:
        merged = deduplicate_for_market(ranked)
        for idx, p in enumerate(merged[:40]):
            render_card(p, idx)

# --- TAB 2: MARKET DEMAND ---
with tab_market:
    market_posts = deduplicate_for_market(STORE.get_all_postings())
    N = len(market_posts)
    st.markdown(f"### Based on **{N}** collected deduplicated postings.")
    if N < 30:
        st.warning("Low sample (N < 30) — treat market percentages with caution.")

    demand = compute_skill_demand(market_posts)
    if demand:
        df_dem = pd.DataFrame(demand[:15])
        fig = px.bar(df_dem, x="pct", y="skill", orientation="h", title="Top 15 Skills (% of postings)")
        fig.update_layout(yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No skills extracted from these postings yet (some APIs omit full descriptions in search results).")

    # Always show Where the Jobs Are (cities & companies) even if skills are empty
    if market_posts:
        w1, w2 = st.columns(2)
        with w1:
            st.subheader("Top Cities")
            city_counts = pd.Series([p.city or "Unknown" for p in market_posts]).value_counts().head(10).reset_index()
            city_counts.columns = ["City", "Postings"]
            st.dataframe(city_counts, use_container_width=True)
        with w2:
            st.subheader("Top Companies")
            comp_counts = pd.Series([p.company or "Unknown" for p in market_posts]).value_counts().head(10).reset_index()
            comp_counts.columns = ["Company", "Postings"]
            st.dataframe(comp_counts, use_container_width=True)

    c_left, c_right = st.columns(2)
    with c_left:
        st.subheader("Top Skill Stacks (3-skill bundles)")
        stacks = compute_skill_stacks(market_posts, size=3, top_n=8)
        if stacks:
            st.dataframe(pd.DataFrame(stacks), use_container_width=True)
    with c_right:
        st.subheader("My Position & Top Learning Gaps")
        roadmap = compute_tiers_and_roadmap(market_posts, CFG.get("skills", {}), my_skills)
        for role, cov in roadmap["role_coverage"].items():
            st.write(f"- **{role}**: ~{cov}% skill demand covered")
        if roadmap["top_gaps"]:
            st.dataframe(pd.DataFrame(roadmap["top_gaps"][:8])[["skill", "pct", "effort_weeks", "priority_score"]], use_container_width=True)

    if st.button("📄 Export Markdown Report"):
        out = export_markdown_report(market_posts, CFG.get("skills", {}), my_skills)
        st.success(f"Exported report to `{out}`")

st.divider()
st.caption("Scraping respects each site's terms; personal research at low volume; scraped text is not for republishing.")
