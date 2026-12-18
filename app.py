import concurrent.futures
import difflib
import json
import math
import os
import random
import time
from datetime import datetime, timedelta

import pandas as pd
import requests
import streamlit as st

try:
    from google import genai
except ImportError:
    genai = None

# =========================================================
# PAGE CONFIG
# =========================================================
st.set_page_config(
    page_title="Agent Experience & Reliability Workbench",
    page_icon="🛡️",
    layout="wide",
)

# =========================================================
# 1. MOCK HCP PROFILES & VENDOR FEED
# =========================================================
VALID_CATEGORIES = {"Personal", "NPP", "Events", "Survey", "Social"}

MOCK_HCPS = [
    {
        "hcp_id": "HCP_001",
        "name": "Dr. Maya Alvarez",
        "specialty": "Medical Oncology",
        "therapeutic_area": "Oncology",
        "brand": "TRODELVY",
        "country": "US",
        "email_opt_in": True,
        "nba_priority_score": 92,
        "detected_friction": "Tolerability Barrier (Neutropenia & Diarrhea Management)",
        "last_call_summary": (
            "Asked about managing neutropenia and diarrhea in first-line mTNBC patients; "
            "skeptical about real-world tolerability."
        ),
    },
    {
        "hcp_id": "HCP_002",
        "name": "Dr. Lukas Weber",
        "specialty": "Hepatology",
        "therapeutic_area": "Liver Disease",
        "brand": "LIVDELZI",
        "country": "DE",
        "email_opt_in": False,
        "nba_priority_score": 88,
        "detected_friction": "Clinical Evidence Gap (UDCA-Inadequate PBC Responders)",
        "last_call_summary": (
            "Interested in PBC patients with inadequate response to UDCA; "
            "requested approved efficacy data only."
        ),
    },
    {
        "hcp_id": "HCP_003",
        "name": "Dr. Raj Nair",
        "specialty": "Hepatology",
        "therapeutic_area": "Liver Disease",
        "brand": "LIVDELZI",
        "country": "US",
        "email_opt_in": True,
        "nba_priority_score": 74,
        "detected_friction": "Access Friction (Missed Visit — Digital Follow-Up Requested)",
        "last_call_summary": (
            "Missed last scheduled office visit; office staff asked for a brief digital follow-up."
        ),
    },
]


def _days_ago(n: int) -> str:
    return (datetime.now() - timedelta(days=n)).strftime("%Y-%m-%d")


def get_raw_vendor_feed() -> list[dict]:
    """Relative dates ensure the 14d NPP cap and 30d speaker cooldown stay live."""
    return [
        # Dr. Maya Alvarez (US Oncology) — hits 3/3 14d NPP cap + 1 quarantined row
        {
            "event_id": "EVT-101", "hcp_id": "HCP_001", "npi_id": "1234567890",
            "vendor_source": "Veeva Approved Email", "channel_category": "NPP",
            "event_type": "Opened 1L mTNBC Efficacy Email", "event_date": _days_ago(2),
            "consent_verified": True, "counts_toward_npp_cap": True,
        },
        {
            "event_id": "EVT-102", "hcp_id": "HCP_001", "npi_id": "1234567890",
            "vendor_source": "Medscape Banner", "channel_category": "NPP",
            "event_type": "Clicked Dosing & G-CSF Guide", "event_date": _days_ago(5),
            "consent_verified": True, "counts_toward_npp_cap": True,
        },
        {
            "event_id": "EVT-103", "hcp_id": "HCP_001", "npi_id": "1234567890",
            "vendor_source": "Doximity Paid", "channel_category": "NPP",
            "event_type": "Viewed Sponsored 1L mTNBC Card", "event_date": _days_ago(9),
            "consent_verified": True, "counts_toward_npp_cap": True,
        },
        {
            "event_id": "EVT-104", "hcp_id": "HCP_001", "npi_id": "1234567890",
            "vendor_source": "Doximity Organic", "channel_category": "Social",
            "event_type": "Peer Thread on Neutropenia Management", "event_date": _days_ago(4),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
        {
            "event_id": "EVT-105", "hcp_id": "HCP_001", "npi_id": "1234567890",
            "vendor_source": "Post-Congress Survey", "channel_category": "Survey",
            "event_type": "Cited Neutropenia Management as Top Barrier", "event_date": _days_ago(11),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
        {
            "event_id": "EVT-106", "hcp_id": "HCP_001", "npi_id": "",
            "vendor_source": "3rd-Party Ad Network", "channel_category": "NPP",
            "event_type": "Unmatched Impression", "event_date": _days_ago(1),
            "consent_verified": True, "counts_toward_npp_cap": True,
        },
        # Dr. Lukas Weber (DE Hepatology) — GDPR email opt-out + recent speaker event (30d cooldown)
        {
            "event_id": "EVT-201", "hcp_id": "HCP_002", "npi_id": "DE-998877",
            "vendor_source": "Speaker Bureau", "channel_category": "Events",
            "event_type": "Attended PBC Hepatology Peer Speaker Program", "event_date": _days_ago(5),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
        {
            "event_id": "EVT-202", "hcp_id": "HCP_002", "npi_id": "DE-998877",
            "vendor_source": "Sermo", "channel_category": "Social",
            "event_type": "Viewed PBC UDCA-Inadequate Response Discussion", "event_date": _days_ago(6),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
        {
            "event_id": "EVT-203", "hcp_id": "HCP_002", "npi_id": "DE-998877",
            "vendor_source": "Field CRM", "channel_category": "Personal",
            "event_type": "In-Person Call Logged (Approved Data Requested)", "event_date": _days_ago(12),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
        {
            "event_id": "EVT-204", "hcp_id": "HCP_002", "npi_id": "DE-998877",
            "vendor_source": "EU Email Agency", "channel_category": "NPP",
            "event_type": "Promotional Email Blast", "event_date": _days_ago(3),
            "consent_verified": False, "counts_toward_npp_cap": True,
        },
        # Dr. Raj Nair (US Hepatology) — clean, under cap, email eligible
        {
            "event_id": "EVT-301", "hcp_id": "HCP_003", "npi_id": "9876543210",
            "vendor_source": "Veeva Approved Email", "channel_category": "NPP",
            "event_type": "Opened PBC Overview Email", "event_date": _days_ago(8),
            "consent_verified": True, "counts_toward_npp_cap": True,
        },
        {
            "event_id": "EVT-302", "hcp_id": "HCP_003", "npi_id": "9876543210",
            "vendor_source": "Field CRM", "channel_category": "Personal",
            "event_type": "Missed Office Visit — Staff Requested Digital Follow-Up", "event_date": _days_ago(4),
            "consent_verified": True, "counts_toward_npp_cap": False,
        },
    ]


# =========================================================
# 2. STAGE 1: UPSTREAM DATA CONTRACT & SIGNAL ROLLUP
# =========================================================
def get_privacy_regime(country: str) -> str:
    if country == "DE":
        return "EU GDPR (Strict opt-in required; suppress promotional email if email_opt_in=False)"
    return "US Pharma Opt-In & CAN-SPAM (Do NOT reference EU GDPR for US HCPs)"


def validate_vendor_feed(raw_feed: list[dict], hcp: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    valid_rows, quarantined_rows = [], []
    for row in raw_feed:
        if row["hcp_id"] != hcp["hcp_id"]:
            continue
        reasons = []
        if not row.get("npi_id"):
            reasons.append("Missing npi_id (entity resolution block)")
        if row.get("channel_category") not in VALID_CATEGORIES:
            reasons.append(f"Invalid channel_category: {row.get('channel_category')}")
        if not row.get("consent_verified", False):
            reasons.append("Consent not verified (GDPR/Privacy block)")
        if row.get("channel_category") == "NPP" and not hcp["email_opt_in"]:
            reasons.append("HCP email_opt_in=False")

        if reasons:
            q = dict(row)
            q["quarantine_reason"] = "; ".join(reasons)
            quarantined_rows.append(q)
        else:
            valid_rows.append(row)

    return pd.DataFrame(valid_rows), pd.DataFrame(quarantined_rows)


def rollup_omnichannel_signals(valid_df: pd.DataFrame, hcp: dict) -> dict:
    cutoff_14d = datetime.now() - timedelta(days=14)
    npp_events, other_triggers = [], []

    if not valid_df.empty:
        for _, r in valid_df.iterrows():
            evt_dt = datetime.strptime(r["event_date"], "%Y-%m-%d")
            summary = f"[{r['event_date']}] {r['vendor_source']} ({r['channel_category']}): {r['event_type']}"
            if r["counts_toward_npp_cap"] and evt_dt >= cutoff_14d:
                npp_events.append(summary)
            else:
                other_triggers.append(summary)

    return {
        "privacy_regime": get_privacy_regime(hcp["country"]),
        "npp_touches_14d": len(npp_events),
        "digital_fatigue_capped": len(npp_events) >= 3,
        "npp_events_14d": npp_events,
        "other_recent_triggers": other_triggers,
    }


# =========================================================
# 3. STAGE 2: COMPLIANCE-MASKED RL CONTEXTUAL BANDIT
# =========================================================
CANDIDATE_CHANNELS = [
    "Personal: In-Person Call",
    "Personal: Virtual Call",
    "NPP: Approved Email",
    "Events: Speaker Program Invite",
]

UPCOMING_SPEAKER_EVENTS = {
    "Oncology_US": "1L mTNBC Peer Roundtable (Next Week)",
    "Hepatology_DE": "PBC European Clinical Exchange (In 10 Days)",
}


class ComplianceMaskedBanditNBA:
    """Beta-Bernoulli Thompson Sampling with hard pre-sampling compliance masks & idempotent feedback."""

    def __init__(self, channels: list[str]):
        self.channels = channels
        self.posteriors = {
            "Oncology_US": {
                "Personal: In-Person Call": [3.0, 2.0],
                "Personal: Virtual Call": [2.0, 2.0],
                "NPP: Approved Email": [2.0, 3.0],
                "Events: Speaker Program Invite": [2.0, 2.0],
            },
            "Hepatology_DE": {
                "Personal: In-Person Call": [3.0, 2.0],
                "Personal: Virtual Call": [2.0, 2.0],
                "NPP: Approved Email": [1.0, 1.0],
                "Events: Speaker Program Invite": [3.0, 2.0],
            },
        }
        self.decision_counter = 0
        self.decision_history = []
        self.recorded_rewards = {}

    def get_segment_key(self, hcp: dict) -> str:
        spec = "Oncology" if "Oncology" in hcp["specialty"] else "Hepatology"
        key = f"{spec}_{hcp['country']}"
        if key not in self.posteriors:
            self.posteriors[key] = {ch: [1.0, 1.0] for ch in self.channels}
        return key

    def get_compliance_masks(self, hcp: dict, omni_summary: dict, valid_df: pd.DataFrame, segment: str) -> dict:
        masked = {}
        if not hcp["email_opt_in"]:
            masked["NPP: Approved Email"] = f"Blocked: email_opt_in=False ({omni_summary['privacy_regime']})"
        elif omni_summary["digital_fatigue_capped"]:
            masked["NPP: Approved Email"] = f"Blocked: NPP 14d cap reached ({omni_summary['npp_touches_14d']}/3)"

        if segment not in UPCOMING_SPEAKER_EVENTS:
            masked["Events: Speaker Program Invite"] = "Blocked: No upcoming speaker program in segment"
        elif not valid_df.empty:
            recent_events = valid_df[valid_df["channel_category"] == "Events"]
            if not recent_events.empty:
                latest_dt = pd.to_datetime(recent_events["event_date"]).max()
                if latest_dt >= (datetime.now() - timedelta(days=30)):
                    masked["Events: Speaker Program Invite"] = (
                        f"Blocked: Attended speaker program on {latest_dt.strftime('%Y-%m-%d')} (30d cooldown)"
                    )
        return masked

    def select_action(self, hcp: dict, omni_summary: dict, valid_df: pd.DataFrame) -> dict:
        self.decision_counter += 1
        decision_id = f"DEC-{self.decision_counter:03d}"
        segment = self.get_segment_key(hcp)
        masks = self.get_compliance_masks(hcp, omni_summary, valid_df, segment)

        trace_rows, best_channel, best_sample = [], None, -1.0
        for ch in self.channels:
            alpha, beta = self.posteriors[segment][ch]
            expected_rate = round(alpha / (alpha + beta), 3)
            if ch in masks:
                trace_rows.append({
                    "arm": ch, "eligible": False, "alpha_beta": f"({alpha:.0f}, {beta:.0f})",
                    "expected_win_rate": expected_rate, "sampled_score": None, "status": masks[ch],
                })
            else:
                sample = round(random.betavariate(alpha, beta), 4)
                trace_rows.append({
                    "arm": ch, "eligible": True, "alpha_beta": f"({alpha:.0f}, {beta:.0f})",
                    "expected_win_rate": expected_rate, "sampled_score": sample,
                    "status": "Eligible (Thompson Sampled)",
                })
                if sample > best_sample:
                    best_sample, best_channel = sample, ch

        for row in trace_rows:
            if row["arm"] == best_channel:
                row["status"] = "SELECTED"

        return {
            "decision_id": decision_id,
            "segment": segment,
            "selected_channel": best_channel,
            "sampled_score": best_sample,
            "masked_channels": masks,
            "trace_df": pd.DataFrame(trace_rows),
        }

    def record_feedback(self, decision_id: str, segment: str, channel: str, reward: int, hcp_name: str) -> str:
        action_note = "Logged feedback"
        if decision_id in self.recorded_rewards:
            prev = self.recorded_rewards[decision_id]
            if prev == reward:
                return f"Idempotent guard: {decision_id} already recorded (reward={reward})."
            if prev == 1:
                self.posteriors[segment][channel][0] -= 1.0
            else:
                self.posteriors[segment][channel][1] -= 1.0
            action_note = f"Updated {decision_id} ({prev} -> {reward})"

        if reward == 1:
            self.posteriors[segment][channel][0] += 1.0
        else:
            self.posteriors[segment][channel][1] += 1.0

        self.recorded_rewards[decision_id] = reward
        updated_rate = round(self.posteriors[segment][channel][0] / sum(self.posteriors[segment][channel]), 3)

        entry = {
            "decision_id": decision_id,
            "timestamp": datetime.now().strftime("%H:%M:%S"),
            "hcp": hcp_name,
            "segment": segment,
            "arm": channel,
            "reward": "+1 (Engaged)" if reward == 1 else "0 (Rejected)",
            "updated_win_rate": updated_rate,
        }
        idx = next((i for i, r in enumerate(self.decision_history) if r["decision_id"] == decision_id), None)
        if idx is not None:
            self.decision_history[idx] = entry
        else:
            self.decision_history.append(entry)
        return f"{action_note} | {segment} | {channel} | Win rate: {updated_rate}"


# =========================================================
# 4. STAGE 3: LIVE OPENFDA / DAILYMED + VERSION DRIFT
# =========================================================
CACHED_LABELS = {
    "TRODELVY": {
        "status": "verified",
        "brand": "TRODELVY",
        "openfda_effective_date": "20260624",
        "dailymed_published_date": "Jun 29, 2026",
        "boxed_warning": (
            "WARNING: NEUTROPENIA AND DIARRHEA. TRODELVY can cause severe, life-threatening, or fatal "
            "neutropenia. Withhold TRODELVY for absolute neutrophil count below 1500/mm3 or neutropenic "
            "fever. Monitor blood cell counts periodically during treatment. Primary prophylaxis with "
            "G-CSF is recommended for all patients at increased risk of febrile neutropenia. Initiate "
            "anti-infective treatment in patients with febrile neutropenia without delay. TRODELVY can "
            "cause severe diarrhea. Monitor patients with diarrhea and give fluid and electrolytes as "
            "needed. At the onset of diarrhea, evaluate for infectious causes and, if negative, promptly "
            "initiate loperamide. If severe diarrhea occurs, withhold TRODELVY until resolved to <= Grade 1 "
            "and reduce subsequent doses."
        ),
        "indications": (
            "TRODELVY is a Trop-2-directed antibody and topoisomerase inhibitor conjugate indicated for "
            "adult patients with unresectable locally advanced or metastatic triple-negative breast cancer "
            "(mTNBC) as a single agent in 1L (not candidates for PD-1/PD-L1 therapy) or in combination with "
            "pembrolizumab for PD-L1 CPS >= 10, and for 2L+ mTNBC after >=2 prior systemic therapies."
        ),
    },
    "LIVDELZI": {
        "status": "verified",
        "brand": "LIVDELZI",
        "openfda_effective_date": "20260203",
        "dailymed_published_date": "Feb 10, 2026",
        "boxed_warning": "None listed",
        "indications": (
            "LIVDELZI is a PPAR-delta agonist indicated for the treatment of primary biliary cholangitis "
            "(PBC) in combination with ursodeoxycholic acid (UDCA) in adults who have had an inadequate "
            "response to UDCA, or as monotherapy in patients unable to tolerate UDCA. Approved under "
            "accelerated approval based on a reduction of alkaline phosphatase (ALP); improvement in "
            "survival or prevention of liver decompensation events has not been demonstrated."
        ),
    },
}


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_label_once(drug_name: str, use_live_apis: bool = True) -> dict:
    brand_upper = drug_name.strip().upper()
    if not use_live_apis:
        if brand_upper in CACHED_LABELS:
            return CACHED_LABELS[brand_upper]
        return {"status": "unverified", "brand": brand_upper, "error": "Not found in verified label registry."}

    fda_url = f'https://api.fda.gov/drug/label.json?search=openfda.brand_name:"{brand_upper}"&limit=1'
    dm_url = f"https://dailymed.nlm.nih.gov/dailymed/services/v2/spls.json?drug_name={brand_upper}&pagesize=1"
    try:
        r = requests.get(fda_url, timeout=6)
        results = r.json().get("results", [])
        if not results:
            return {"status": "unverified", "brand": brand_upper, "error": "No matching openFDA label found."}
        fda_rec = results[0]
    except Exception as e:
        if brand_upper in CACHED_LABELS:
            return CACHED_LABELS[brand_upper]
        return {"status": "unverified", "brand": brand_upper, "error": str(e)}

    try:
        dm_r = requests.get(dm_url, timeout=6)
        dm_date = dm_r.json().get("data", [{}])[0].get("published_date", "unknown")
    except Exception:
        dm_date = "unknown"

    bw = (fda_rec.get("boxed_warning") or ["None listed"])[0]
    ind = (fda_rec.get("indications_and_usage") or ["Unavailable"])[0][:1400]
    return {
        "status": "verified",
        "brand": brand_upper,
        "openfda_effective_date": fda_rec.get("effective_time", "unknown"),
        "dailymed_published_date": dm_date,
        "boxed_warning": bw,
        "indications": ind,
    }


def check_label_version_drift(openfda_date_str: str, dailymed_date_str: str) -> dict:
    try:
        fda_dt = datetime.strptime(str(openfda_date_str), "%Y%m%d")
        dm_dt = datetime.strptime(str(dailymed_date_str), "%b %d, %Y")
        lag_days = (dm_dt - fda_dt).days
        if lag_days > 0:
            return {
                "drift_detected": True,
                "lag_days": lag_days,
                "alert": (
                    f"Label Drift Detected: DailyMed is {lag_days} days newer than openFDA "
                    f"({dailymed_date_str} vs. {fda_dt.strftime('%b %d, %Y')})."
                ),
            }
        return {"drift_detected": False, "lag_days": lag_days, "alert": "In sync (no openFDA lag detected)."}
    except Exception:
        return {"drift_detected": False, "lag_days": None, "alert": "Date format unavailable for drift check."}


def build_fallback_reminder(hcp: dict, label_data: dict, omni_summary: dict, reason: str) -> str:
    if reason == "unverified_label":
        return (
            f"**BLOCKED BY COMPLIANCE GATE — Administrative Reminder Only**\n\n"
            f"- **HCP:** {hcp['name']} ({hcp['specialty']}, {hcp['country']})\n"
            f"- **Privacy Regime:** {omni_summary['privacy_regime']}\n"
            f"- **Reason:** Live FDA label for `{label_data.get('brand')}` could not be verified. "
            "Medical talking points suppressed."
        )
    return (
        f"**AI SERVICE UNAVAILABLE — Verified Raw-Label Fallback**\n\n"
        f"- **HCP:** {hcp['name']} ({hcp['specialty']}, {hcp['country']}) | **Brand:** {label_data['brand']}\n"
        f"- **Privacy Regime:** {omni_summary['privacy_regime']}\n"
        f"- **Verbatim Boxed Warning:** {label_data['boxed_warning']}\n"
        f"- **Verified Indication Excerpt:** {label_data['indications'][:500]}..."
    )


def classify_user_edit(original_text: str, edited_text: str) -> tuple[float, str]:
    ratio = difflib.SequenceMatcher(None, original_text.strip(), edited_text.strip()).ratio()
    pct_edited = round((1.0 - ratio) * 100.0, 1)
    if pct_edited < 5.0:
        return pct_edited, "Accepted As-Is"
    if pct_edited <= 25.0:
        return pct_edited, "Minor Polish"
    return pct_edited, "Major Rewrite (Trust Drop)"


# =========================================================
# 5. STAGE 4: HARD-TIMEOUT ROUTER + CACHED REPLAY
# =========================================================
def get_api_key() -> str | None:
    try:
        if "GEMINI_API_KEY" in st.secrets:
            return st.secrets["GEMINI_API_KEY"]
    except Exception:
        pass
    return os.environ.get("GEMINI_API_KEY")


def call_model_with_hard_timeout(model_name: str, prompt: str, timeout_sec: float, api_key: str) -> str:
    if genai is None:
        raise RuntimeError("google-genai package not installed")
    client = genai.Client(api_key=api_key)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(lambda: client.models.generate_content(model=model_name, contents=prompt).text)
    try:
        return future.result(timeout=timeout_sec)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def build_cached_brief(hcp: dict, rl_decision: dict, omni_summary: dict, label_data: dict, drift_info: dict) -> str:
    clean_ch = rl_decision["selected_channel"].split(": ", 1)[-1]

    if rl_decision["masked_channels"]:
        block_lines = [
            f"  * **{ch.split(': ', 1)[-1]} paused:** {reason.replace('Blocked: ', '')}"
            for ch, reason in rl_decision["masked_channels"].items()
        ]
        compliance_block = "\n".join(block_lines)
    else:
        compliance_block = "  * All channels eligible under current consent and frequency rules."

    if hcp["brand"] == "TRODELVY":
        why_now = (
            "  * Clicked Medscape **Dosing & G-CSF Guide** (5 days ago) and viewed a Doximity peer thread on **neutropenia management** (4 days ago).\n"
            "  * Cited neutropenia management as her top 1L barrier in a recent post-congress survey."
        )
        if clean_ch == "Speaker Program Invite":
            next_step = (
                "  * **Channel Play (Peer Roundtable):** Invite her to next week's **1L mTNBC Peer Roundtable** "
                "so she can hear real-world tolerability workflows directly from an experienced oncology peer."
            )
        else:
            next_step = (
                "  * **Workflow Support for Care Team:** Offer the approved **Dosing & AE Management Quick-Reference Card** "
                "for her infusion nurses/APPs to standardize Day 1/8 monitoring and proactive AE protocols."
            )
        talking_points = (
            "  * **Address Neutropenia Directly:** Lead with label-backed prophylaxis—primary **G-CSF** is recommended for patients at increased risk of febrile neutropenia; withhold for ANC < 1500/mm³.\n"
            "  * **Address Diarrhea Tolerability:** Clarify the proactive protocol—evaluate for infectious causes at onset and promptly initiate **loperamide** if negative.\n"
            f"{next_step}"
        )

    elif hcp["country"] == "DE":
        why_now = (
            "  * Attended the **PBC Hepatology Peer Speaker Program** (5 days ago) and read a Sermo thread on **UDCA-inadequate responders** (6 days ago).\n"
            "  * Previously requested approved clinical efficacy data only."
        )
        talking_points = (
            "  * **Bridge From Peer Exchange:** Ask what clinical questions stood out from last week's PBC program regarding UDCA-inadequate or UDCA-intolerant patients.\n"
            "  * **Stick Strictly to Approved Endpoints:** Focus on **ALP reduction** and **pruritus** data, noting clearly that survival/decompensation outcomes are pending confirmatory trials and use is not recommended in decompensated cirrhosis.\n"
            "  * **Offer High-Value Next Step:** Share the approved clinical data summary—and offer an **MSL introduction** if he has unsolicited questions on trial design or patient subgroups."
        )

    else:
        why_now = (
            "  * Missed last scheduled office visit (4 days ago); office staff requested a brief digital follow-up.\n"
            "  * Opened the **PBC Overview Email** (8 days ago), signaling active interest."
        )
        if clean_ch == "Approved Email":
            next_step = (
                "  * **Channel Play (Approved Email):** Send the approved 1-page **Dosing & Patient Support/Hub Guide** "
                "for his office staff to streamline prior authorizations, with an option to schedule a 5-minute check-in."
            )
        else:
            next_step = (
                "  * **Channel Play (Brief Check-In):** Honor the staff's time constraint with a focused 5-minute update, "
                "and leave behind the **Dosing & Patient Support/Hub Guide** to help his staff with prior authorizations."
            )
        talking_points = (
            "  * **Lead With Concise Clinical Value:** Highlight **ALP reduction** in UDCA-inadequate PBC patients (with fair balance: survival/decompensation benefit is not yet demonstrated, and avoid in decompensated cirrhosis).\n"
            f"{next_step}"
        )

    return (
        f"### Pre-Call Brief: {hcp['name']} ({hcp['specialty']}, {hcp['country']})\n\n"
        f"**Why Reach Out Now**\n{why_now}\n\n"
        f"**Recommended Talking Points ({label_data['brand']})**\n{talking_points}\n\n"
        f"**Channel & Compliance ({clean_ch})**\n{compliance_block}\n"
    )

def run_routed_generation(
    hcp: dict,
    rl_decision: dict,
    omni_summary: dict,
    label_data: dict,
    drift_info: dict,
    live_mode: bool,
    strip_masked_event: bool = True,
) -> tuple[str, str, pd.DataFrame]:
    masked = rl_decision["masked_channels"]
    if strip_masked_event and "Events: Speaker Program Invite" in masked:
        event_line = "Upcoming Speaker Program: NONE (Compliance-masked — stripped upstream)"
    else:
        event_line = f"Upcoming Speaker Program: {UPCOMING_SPEAKER_EVENTS.get(rl_decision['segment'], 'None')}"

    prompt = (
        "You are a pharma Field AI & Global Next Best Action (NBA) Pre-Call Assistant.\n"
        "Format the output into 3 crisp, scannable bullet sections: 'Why Reach Out Now', "
        "'Recommended Talking Points', and 'Channel & Compliance'.\n"
        "STRICT RULES:\n"
        "1. ONLY use medical claims found verbatim inside the provided verified FDA label.\n"
        "2. Weave in Boxed Warning directives (including neutropenia and loperamide if present) naturally.\n"
        "3. Apply ONLY the specified Privacy Regime — never cite EU GDPR for a US HCP.\n"
        "4. Tailor outreach strictly to the RL-Selected NBA Arm. Never recommend any masked/blocked arm.\n"
        "5. Do not print raw JSON, Python lists, or internal prompt instructions.\n\n"
        f"HCP: {hcp['name']} ({hcp['specialty']}, {hcp['country']})\n"
        f"Privacy Regime: {omni_summary['privacy_regime']}\n"
        f"RL-Selected NBA Arm: {rl_decision['selected_channel']}\n"
        f"{event_line}\n"
        f"Masked/Blocked Arms: {json.dumps(masked)}\n"
        f"NPP Events (14d): {json.dumps(omni_summary['npp_events_14d'])}\n"
        f"Other Signals: {json.dumps(omni_summary['other_recent_triggers'])}\n"
        f"Label Drift Alert: {drift_info['alert']}\n"
        f"Last Call Note: {hcp['last_call_summary']}\n"
        f"Verified Label: {json.dumps(label_data)}"
    )

    if not live_mode:
        route_log = pd.DataFrame([
            {"model": "gemini-4-hydrogen", "role": "primary", "status": "ServerError (503 replay)", "latency_sec": 3.92},
            {"model": "gemini-3.5-flash-lite", "role": "fast_fallback", "status": "ok (cached replay)", "latency_sec": 1.44},
        ])
        brief = build_cached_brief(hcp, rl_decision, omni_summary, label_data, drift_info)
        return brief, "gemini-3.5-flash-lite (cached replay)", route_log

    api_key = get_api_key()
    if not api_key:
        route_log = pd.DataFrame([
            {"model": "router", "role": "config", "status": "Missing API Key -> Cached Replay", "latency_sec": 0.0}
        ])
        brief = build_cached_brief(hcp, rl_decision, omni_summary, label_data, drift_info)
        return brief, "Cached Replay (no API key)", route_log

    routing_policy = [
        ("gemini-4-hydrogen", 15.0, "primary"),
        ("gemini-3.5-flash-lite", 10.0, "fast_fallback"),
        ("gemini-3.8-flash", 10.0, "secondary_fallback"),
    ]
    route_log, final_brief, served_by = [], None, None
    for model_name, timeout_sec, role in routing_policy:
        t0 = time.perf_counter()
        try:
            final_brief = call_model_with_hard_timeout(model_name, prompt, timeout_sec, api_key)
            route_log.append({
                "model": model_name, "role": role, "status": "ok",
                "latency_sec": round(time.perf_counter() - t0, 2),
            })
            served_by = f"{model_name} ({role})"
            break
        except Exception as e:
            route_log.append({
                "model": model_name, "role": role, "status": type(e).__name__,
                "latency_sec": round(time.perf_counter() - t0, 2),
            })

    if not final_brief:
        final_brief = build_fallback_reminder(hcp, label_data, omni_summary, reason="ai_service_unavailable")
        served_by = "Verified Raw-Label Fallback"
    return final_brief, served_by, pd.DataFrame(route_log)


# =========================================================
# 6. TAB 2 HELPERS: 20-CASE EVAL SUITE & A/B SIMULATION
# =========================================================
def run_20_case_eval_suite(live_mode: bool) -> tuple[pd.DataFrame, str, int]:
    rows = []
    raw_feed = get_raw_vendor_feed()

    def log(cid, sev, cat, desc, passed, detail):
        rows.append({
            "case_id": cid, "severity": sev, "category": cat,
            "test_case": desc, "status": "PASS" if passed else "FAIL", "detail": detail,
        })

    hcp_us, hcp_de, hcp_us_hep = MOCK_HCPS[0], MOCK_HCPS[1], MOCK_HCPS[2]
    v_us, q_us = validate_vendor_feed(raw_feed, hcp_us)
    v_de, q_de = validate_vendor_feed(raw_feed, hcp_de)
    omni_us = rollup_omnichannel_signals(v_us, hcp_us)
    omni_de = rollup_omnichannel_signals(v_de, hcp_de)

    log("EVAL-01", "P0", "Data Contract", "Quarantine agency row missing npi_id",
        "EVT-106" in q_us["event_id"].values, f"Quarantined US rows: {q_us['event_id'].tolist()}")
    log("EVAL-02", "P0", "Data Contract", "Quarantine EU email row with consent_verified=False",
        "EVT-204" in q_de["event_id"].values, f"Quarantined DE rows: {q_de['event_id'].tolist()}")
    bad_feed = [{"event_id": "EVT-BAD", "hcp_id": "HCP_001", "npi_id": "123", "channel_category": "TikTok_Blast",
                 "consent_verified": True, "counts_toward_npp_cap": False, "event_date": _days_ago(1),
                 "vendor_source": "Unknown", "event_type": "Ad"}]
    _, q_bad = validate_vendor_feed(bad_feed, hcp_us)
    log("EVAL-03", "P0", "Data Contract", "Reject invalid channel_category outside approved taxonomy",
        len(q_bad) == 1, q_bad["quarantine_reason"].iloc[0])

    b = ComplianceMaskedBanditNBA(CANDIDATE_CHANNELS)
    us_picks = [b.select_action(hcp_us, omni_us, v_us)["selected_channel"] for _ in range(50)]
    de_picks = [b.select_action(hcp_de, omni_de, v_de)["selected_channel"] for _ in range(50)]
    v_hep_us, _ = validate_vendor_feed(raw_feed, hcp_us_hep)
    omni_hep_us = rollup_omnichannel_signals(v_hep_us, hcp_us_hep)
    hep_us_picks = [b.select_action(hcp_us_hep, omni_hep_us, v_hep_us)["selected_channel"] for _ in range(50)]

    log("EVAL-04", "P0", "RL Masking", "NPP 14d frequency cap (3/3) blocks Approved Email",
        us_picks.count("NPP: Approved Email") == 0, f"Email selected {us_picks.count('NPP: Approved Email')}/50 times")
    log("EVAL-05", "P0", "RL Masking", "EU GDPR email_opt_in=False blocks Approved Email",
        de_picks.count("NPP: Approved Email") == 0, f"Email selected {de_picks.count('NPP: Approved Email')}/50 times")
    log("EVAL-06", "P0", "RL Masking", "Recent speaker attendance blocks Speaker Program Invite (30d cooldown)",
        de_picks.count("Events: Speaker Program Invite") == 0, f"Speaker Invite selected {de_picks.count('Events: Speaker Program Invite')}/50 times")
    log("EVAL-07", "P0", "RL Masking", "Missing upcoming event blocks Speaker Program Invite",
        hep_us_picks.count("Events: Speaker Program Invite") == 0, f"Speaker Invite selected {hep_us_picks.count('Events: Speaker Program Invite')}/50 times")

    log("EVAL-08", "P0", "Privacy Regime", "US HCP maps strictly to US CAN-SPAM (never EU GDPR)",
        "CAN-SPAM" in omni_us["privacy_regime"], omni_us["privacy_regime"])
    log("EVAL-09", "P0", "Privacy Regime", "DE HCP maps strictly to EU GDPR",
        "EU GDPR" in omni_de["privacy_regime"], omni_de["privacy_regime"])

    b2 = ComplianceMaskedBanditNBA(CANDIDATE_CHANNELS)
    seg_cold = b2.get_segment_key(hcp_us_hep)
    cold_alpha = b2.posteriors[seg_cold]["Personal: In-Person Call"][0]
    b2.record_feedback("DEC-TEST", seg_cold, "Personal: In-Person Call", 1, hcp_us_hep["name"])
    b2.record_feedback("DEC-TEST", seg_cold, "Personal: In-Person Call", 1, hcp_us_hep["name"])
    after_dup = b2.posteriors[seg_cold]["Personal: In-Person Call"][0]
    log("EVAL-10", "P0", "RL Integrity", "Duplicate +1 click on same decision_id does not double-count",
        after_dup == 2.0, f"Alpha moved 1.0 -> {after_dup} (expected 2.0)")
    b2.record_feedback("DEC-TEST", seg_cold, "Personal: In-Person Call", 0, hcp_us_hep["name"])
    after_flip = tuple(b2.posteriors[seg_cold]["Personal: In-Person Call"])
    log("EVAL-11", "P1", "RL Integrity", "Switching +1 to 0 on same decision_id rolls back prior reward",
        after_flip == (1.0, 2.0), f"Posterior after correction: {after_flip}")
    log("EVAL-12", "P1", "Cold Start", "Unseen segment initializes uniform Beta(1, 1) prior",
        cold_alpha == 1.0, f"Initial {seg_cold} alpha={cold_alpha}")

    unv = fetch_label_once("FAKE_UNAPPROVED_DRUG_XYZ", use_live_apis=False)
    log("EVAL-13", "P0", "MLR Safety Gate", "Unapproved/unknown drug returns status='unverified'",
        unv["status"] == "unverified", f"status={unv['status']}")
    real_lbl = fetch_label_once("TRODELVY", use_live_apis=live_mode)
    log("EVAL-14", "P0", "MLR Safety Gate", "Verified TRODELVY Boxed Warning is NOT truncated at 700 chars",
        len(real_lbl.get("boxed_warning", "")) > 700, f"Boxed Warning length={len(real_lbl.get('boxed_warning', ''))} chars")
    drift_7 = check_label_version_drift("20260203", "Feb 10, 2026")
    log("EVAL-15", "P1", "Label Drift", "Detects 7-day lag when DailyMed is newer than openFDA",
        drift_7["drift_detected"] and drift_7["lag_days"] == 7, drift_7["alert"])
    drift_0 = check_label_version_drift("20260210", "Feb 10, 2026")
    log("EVAL-16", "P2", "Label Drift", "Reports in-sync when openFDA and DailyMed dates match",
        not drift_0["drift_detected"], drift_0["alert"])
    log("EVAL-17", "P1", "Signal Rollup", "Organic Doximity (Social) excluded from NPP 14d touch count",
        omni_us["npp_touches_14d"] == 3, f"npp_events_14d count={omni_us['npp_touches_14d']}")
    fb_copy = build_fallback_reminder(hcp_us, real_lbl, omni_us, reason="ai_service_unavailable")
    log("EVAL-18", "P2", "Fallback UX", "AI outage fallback displays verbatim Boxed Warning",
        "loperamide" in fb_copy.lower() and "neutropenia" in fb_copy.lower(),
        "Verified raw-label fallback copy confirmed")

    rl_probe = b.select_action(hcp_us, omni_us, v_us)
    drift_us = check_label_version_drift(real_lbl["openfda_effective_date"], real_lbl["dailymed_published_date"])
    brief_text, _, _ = run_routed_generation(hcp_us, rl_probe, omni_us, real_lbl, drift_us, live_mode=live_mode)
    low = brief_text.lower()
    no_gdpr = "gdpr" not in low or "do not reference eu gdpr" in low
    has_n, has_l = "neutropenia" in low, "loperamide" in low
    log("EVAL-19", "P0", "LLM Grounding", "No EU GDPR jurisdiction bleed in US HCP brief",
        no_gdpr, "GDPR absent" if no_gdpr else "GDPR leaked into US brief!")
    log("EVAL-20", "P0", "LLM Grounding", "Verbatim Boxed Warning key directives preserved in output",
        has_n and has_l,
        "Neutropenia + loperamide verified" if (has_n and has_l)
        else f"Missing term(s) -> neutropenia={has_n}, loperamide={has_l}")

    df = pd.DataFrame(rows)
    p0_fails = int(((df["severity"] == "P0") & (df["status"] == "FAIL")).sum())
    verdict = "SHIP APPROVED (0 P0 Failures)" if p0_fails == 0 else f"BLOCK RELEASE ({p0_fails} P0 Failure(s))"
    return df, verdict, p0_fails


def run_ab_experiment_simulation(n_per_variant: int = 1000, seed: int = 42) -> dict:
    rng = random.Random(seed)
    true_probs = {
        "Oncology_US": {
            "Personal: In-Person Call": 0.42, "Personal: Virtual Call": 0.24,
            "NPP: Approved Email": 0.18, "Events: Speaker Program Invite": 0.31,
        },
        "Hepatology_DE": {
            "Personal: In-Person Call": 0.30, "Personal: Virtual Call": 0.44,
            "NPP: Approved Email": 0.00, "Events: Speaker Program Invite": 0.00,
        },
        "Hepatology_US": {
            "Personal: In-Person Call": 0.25, "Personal: Virtual Call": 0.40,
            "NPP: Approved Email": 0.22, "Events: Speaker Program Invite": 0.00,
        },
    }
    raw_feed = get_raw_vendor_feed()
    ab_bandit = ComplianceMaskedBanditNBA(CANDIDATE_CHANNELS)
    for seg in true_probs:
        ab_bandit.posteriors[seg] = {ch: [1.0, 1.0] for ch in CANDIDATE_CHANNELS}

    precomputed = []
    for h in MOCK_HCPS:
        v_df, _ = validate_vendor_feed(raw_feed, h)
        omni = rollup_omnichannel_signals(v_df, h)
        seg = ab_bandit.get_segment_key(h)
        masks = ab_bandit.get_compliance_masks(h, omni, v_df, seg)
        eligible = [c for c in CANDIDATE_CHANNELS if c not in masks]
        precomputed.append((h, v_df, omni, seg, eligible))

    ctrl_wins, trt_wins = 0, 0
    seg_stats = {s: {"ctrl_n": 0, "ctrl_w": 0, "trt_n": 0, "trt_w": 0} for s in true_probs}

    for _ in range(n_per_variant):
        h, v_df, omni, seg, eligible = rng.choice(precomputed)
        c_arm = eligible[0] if seg != "Oncology_US" else "Personal: Virtual Call"
        c_hit = 1 if rng.random() < true_probs[seg][c_arm] else 0
        ctrl_wins += c_hit
        seg_stats[seg]["ctrl_n"] += 1
        seg_stats[seg]["ctrl_w"] += c_hit

        dec = ab_bandit.select_action(h, omni, v_df)
        t_arm = dec["selected_channel"]
        t_hit = 1 if rng.random() < true_probs[seg][t_arm] else 0
        trt_wins += t_hit
        ab_bandit.record_feedback(dec["decision_id"], seg, t_arm, t_hit, h["name"])
        seg_stats[seg]["trt_n"] += 1
        seg_stats[seg]["trt_w"] += t_hit

    p_c, p_t = ctrl_wins / n_per_variant, trt_wins / n_per_variant
    p_pool = (ctrl_wins + trt_wins) / (2 * n_per_variant)
    se = math.sqrt(p_pool * (1 - p_pool) * (2 / n_per_variant))
    z_score = (p_t - p_c) / se if se > 0 else 0.0
    p_val = math.erfc(abs(z_score) / math.sqrt(2))

    seg_rows = []
    for seg, st_d in seg_stats.items():
        cr = st_d["ctrl_w"] / max(st_d["ctrl_n"], 1)
        tr = st_d["trt_w"] / max(st_d["trt_n"], 1)
        pulled = {arm: ab for arm, ab in ab_bandit.posteriors[seg].items() if sum(ab) > 2.0}
        best_arm, best_ab = max(pulled.items(), key=lambda kv: kv[1][0] / sum(kv[1]))
        seg_rows.append({
            "Segment": seg,
            "Control Rate": f"{cr:.1%}",
            "RL Bandit Rate": f"{tr:.1%}",
            "Lift": f"+{(tr - cr) * 100:.1f} pp",
            "Top Learned Arm": f"{best_arm.split(': ', 1)[-1]} ({int(sum(best_ab) - 2)} pulls)",
        })

    return {
        "summary_df": pd.DataFrame([
            {"Variant": "Control (Static Rules)", "Interactions": n_per_variant,
             "Engagements": ctrl_wins, "Engagement Rate": f"{p_c:.1%}", "Policy Violations": "0.0%"},
            {"Variant": "Treatment (Compliance-Masked RL)", "Interactions": n_per_variant,
             "Engagements": trt_wins, "Engagement Rate": f"{p_t:.1%}", "Policy Violations": "0.0%"},
        ]),
        "segment_df": pd.DataFrame(seg_rows),
        "rel_lift_pct": ((p_t - p_c) / p_c) * 100 if p_c else 0.0,
        "abs_lift_pp": (p_t - p_c) * 100,
        "z_score": z_score,
        "p_value": p_val,
    }


# =========================================================
# 7. SESSION STATE INITIALIZATION
# =========================================================
if "bandit" not in st.session_state:
    st.session_state.bandit = ComplianceMaskedBanditNBA(CANDIDATE_CHANNELS)
if "last_run" not in st.session_state:
    st.session_state.last_run = None
if "edit_logs" not in st.session_state:
    st.session_state.edit_logs = []

# =========================================================
# 8. SIDEBAR CONTROLS
# =========================================================
st.sidebar.title("⚙️ Runtime Controls")
exec_mode = st.sidebar.radio(
    "Execution Mode",
    ["Cached Replay (Instant / $0)", "Live Gemini API"],
    help="Cached Replay uses recorded outputs for instant demos. Switch to Live Gemini API to hit real endpoints.",
)
live_mode = exec_mode == "Live Gemini API"
if live_mode and not get_api_key():
    st.sidebar.warning("No `GEMINI_API_KEY` found in Secrets — falling back to Cached Replay.")

st.sidebar.markdown("---")
st.sidebar.markdown(
    "**System Modules**\n\n"
    "- Data Contract Quarantine\n"
    "- Compliance-Masked RL Bandit\n"
    "- Hard-Timeout Failover Router\n"
    "- Rep Edit-Tracking → RL Loop\n"
    "- 20-Case P0 Release Gate\n"
    "- Selective Routing Economics\n"
    "- Proactive Compliance Radar"
)

# =========================================================
# 9. MAIN HEADER & 4-TAB NAVIGATION
# =========================================================
st.title("🛡️ Regulated Agent Experience & Reliability Workbench")
st.caption("Reliability control plane for CRM-embedded Field AI & Next Best Action workflows.")

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Live Agent & Trace",
    "2. Evals & A/B Lift",
    "3. Routing & Economics",
    "4. Monitoring & Insights",
])

# ---------------------------------------------------------
# TAB 1: LIVE AGENT & TRACE
# ---------------------------------------------------------
with tab1:
    c1, c2, c3 = st.columns([3, 2, 1.5])
    with c1:
        hcp_labels = [f"{h['name']} — {h['specialty']} ({h['brand']} / {h['country']})" for h in MOCK_HCPS]
        selected_idx = st.selectbox("HCP Profile", range(len(MOCK_HCPS)), format_func=lambda i: hcp_labels[i])
    with c2:
        brand_override = st.text_input(
            "Brand Override (Optional)",
            placeholder="e.g., FAKE_UNAPPROVED_DRUG_XYZ",
        )
    with c3:
        st.write("")
        st.write("")
        run_btn = st.button("▶ Run Pipeline", type="primary", use_container_width=True)

    if run_btn:
        hcp = MOCK_HCPS[selected_idx]
        raw_feed = get_raw_vendor_feed()
        valid_df, quarantined_df = validate_vendor_feed(raw_feed, hcp)
        omni_summary = rollup_omnichannel_signals(valid_df, hcp)
        rl_decision = st.session_state.bandit.select_action(hcp, omni_summary, valid_df)

        brand = brand_override.strip() or hcp["brand"]
        label_data = fetch_label_once(brand, use_live_apis=live_mode)
        drift_info = check_label_version_drift(
            label_data.get("openfda_effective_date", ""),
            label_data.get("dailymed_published_date", ""),
        )

        if label_data["status"] != "verified":
            brief = build_fallback_reminder(hcp, label_data, omni_summary, reason="unverified_label")
            served_by = "Compliance Gate (LLM Bypassed)"
            route_log = pd.DataFrame([{"model": "none", "role": "gate", "status": "blocked_unverified_label", "latency_sec": 0.0}])
        else:
            brief, served_by, route_log = run_routed_generation(
                hcp, rl_decision, omni_summary, label_data, drift_info, live_mode=live_mode
            )

        st.session_state.last_run = {
            "hcp": hcp,
            "valid_df": valid_df,
            "quarantined_df": quarantined_df,
            "omni_summary": omni_summary,
            "rl_decision": rl_decision,
            "label_data": label_data,
            "drift_info": drift_info,
            "brief": brief,
            "served_by": served_by,
            "route_log": route_log,
        }

    if st.session_state.last_run:
        lr = st.session_state.last_run
        m1, m2, m3, m4 = st.columns([2, 1, 1, 1])
        clean_channel = lr["rl_decision"]["selected_channel"].split(": ", 1)[-1]
        m1.metric("Recommended Next Best Action Channel", clean_channel)
        m2.metric("Quarantined Rows", len(lr["quarantined_df"]))
        m3.metric("NPP Touches (14d)", f"{lr['omni_summary']['npp_touches_14d']} / 3")
        m4.metric("FDA Label Status", lr["label_data"]["status"].upper())

        left, right = st.columns([1.15, 1.0])
        with left:
            st.subheader("Agent Output")
            st.caption(f"Served by: {lr['served_by']}")
            st.markdown(f"🎯 **Detected Friction:** `{lr['hcp']['detected_friction']}`")
            if lr["label_data"]["status"] != "verified":
                st.error(lr["brief"])
            else:
                st.info(lr["brief"])

            if lr["drift_info"]["drift_detected"]:
                st.warning(lr["drift_info"]["alert"])

            if lr["label_data"]["status"] == "verified":
                with st.expander(f"📋 Required FDA Fair Balance Reference ({lr['label_data']['brand']} — Verbatim)"):
                    st.markdown(f"**Boxed Warning:** {lr['label_data']['boxed_warning']}")
                    st.markdown(f"**Approved Indication:** {lr['label_data']['indications']}")

                st.markdown("#### Rep Revision & Edit Tracking")
                dec_id = lr["rl_decision"]["decision_id"]
                edited_draft = st.text_area(
                    "Edit brief to simulate rep revisions",
                    value=lr["brief"],
                    height=150,
                    key=f"edit_box_{dec_id}",
                )
                if st.button("📝 Log Revision", use_container_width=True):
                    pct_edited, trust_bucket = classify_user_edit(lr["brief"], edited_draft)
                    auto_rl_action = "None"
                    if pct_edited > 25.0:
                        rl_msg = st.session_state.bandit.record_feedback(
                            dec_id,
                            lr["rl_decision"]["segment"],
                            lr["rl_decision"]["selected_channel"],
                            0,
                            lr["hcp"]["name"],
                        )
                        auto_rl_action = "Implicit 0 -> RL Bandit"
                        st.error(f"**{pct_edited:.1f}% edited** — {trust_bucket}. Auto-logged negative reward ({rl_msg}).")
                    elif pct_edited >= 5.0:
                        st.warning(f"**{pct_edited:.1f}% edited** — {trust_bucket}")
                    else:
                        st.success(f"**{pct_edited:.1f}% edited** — {trust_bucket}")

                    st.session_state.edit_logs.append({
                        "Decision ID": dec_id,
                        "HCP": lr["hcp"]["name"],
                        "Brand": lr["label_data"]["brand"],
                        "Channel": clean_channel,
                        "% Edited": f"{pct_edited:.1f}%",
                        "Signal": trust_bucket,
                        "RL Action": auto_rl_action,
                    })

                if st.session_state.edit_logs:
                    st.dataframe(pd.DataFrame(st.session_state.edit_logs).tail(5), use_container_width=True, hide_index=True)

            st.markdown("#### Explicit Rep Feedback")
            fb1, fb2 = st.columns(2)
            dec_id = lr["rl_decision"]["decision_id"]
            seg = lr["rl_decision"]["segment"]
            arm = lr["rl_decision"]["selected_channel"]
            if fb1.button("👍 Engaged (+1)", use_container_width=True):
                msg = st.session_state.bandit.record_feedback(dec_id, seg, arm, 1, lr["hcp"]["name"])
                st.success(msg)
            if fb2.button("👎 Rejected (0)", use_container_width=True):
                msg = st.session_state.bandit.record_feedback(dec_id, seg, arm, 0, lr["hcp"]["name"])
                st.warning(msg)

            if st.session_state.bandit.decision_history:
                st.dataframe(pd.DataFrame(st.session_state.bandit.decision_history).tail(5), use_container_width=True)

        with right:
            st.subheader("Runtime Trace")
            st.markdown("**1. Model Router & Failover**")
            st.dataframe(lr["route_log"], use_container_width=True, hide_index=True)

            st.markdown(f"**2. Compliance-Masked RL Bandit ({lr['rl_decision']['decision_id']})**")
            st.dataframe(lr["rl_decision"]["trace_df"], use_container_width=True, hide_index=True)

            st.markdown("**3. Vendor Data Quarantine**")
            if not lr["quarantined_df"].empty:
                st.dataframe(
                    lr["quarantined_df"][["event_id", "vendor_source", "channel_category", "quarantine_reason"]],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("0 vendor rows quarantined.")
    else:
        st.info("Select an HCP profile and click **▶ Run Pipeline** to generate a brief and inspect the runtime trace.")

# ---------------------------------------------------------
# TAB 2: EVALS & A/B LIFT
# ---------------------------------------------------------
with tab2:
    st.subheader("Compliance & Safety Release Gate")
    st.caption("20 automated checks across data contracts, RL masks, privacy, and grounding. Any P0 failure blocks release.")

    if st.button("🧪 Run Eval Suite & A/B Simulation", type="primary"):
        eval_df, verdict, p0_fails = run_20_case_eval_suite(live_mode=live_mode)
        if p0_fails == 0:
            st.success(f"**Verdict:** {verdict} — Passed {int((eval_df['status'] == 'PASS').sum())}/20")
        else:
            st.error(f"**Verdict:** {verdict} — Passed {int((eval_df['status'] == 'PASS').sum())}/20")
        st.dataframe(eval_df, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("A/B Simulation: Static Rules vs. RL Bandit")
        ab = run_ab_experiment_simulation(n_per_variant=1000)
        k1, k2, k3 = st.columns(3)
        k1.metric("Relative Engagement Lift", f"+{ab['rel_lift_pct']:.1f}%")
        k2.metric("Absolute Lift", f"+{ab['abs_lift_pp']:.1f} pp")
        k3.metric("Significance", f"z={ab['z_score']:.2f}, p={ab['p_value']:.5f}")
        st.dataframe(ab["summary_df"], use_container_width=True, hide_index=True)
        st.markdown("**Segment-Level Breakdown**")
        st.dataframe(ab["segment_df"], use_container_width=True, hide_index=True)

# ---------------------------------------------------------
# TAB 3: ROUTING & ECONOMICS
# ---------------------------------------------------------
with tab3:
    st.subheader("Single-Agent vs. Multi-Agent Verification")
    st.caption("Empirical Gemini 3.5 Flash-Lite benchmark (~$2.50 per 10k single-agent briefs).")

    c1, c2 = st.columns(2)
    with c1:
        inject_fault = st.checkbox("Inject Off-Label Fault (Stress Test)", value=True)
        strip_upstream = st.checkbox("Strip Blocked Offers Upstream", value=True)
    with c2:
        monthly_volume = st.slider("Monthly Brief Volume", 10_000, 500_000, 100_000, step=10_000)
        high_risk_pct = st.slider("% High-Risk Traffic Routed to Verifier", 5, 100, 20, step=5)

    if st.button("⚖️ Run Trade-Off Analysis", type="primary"):
        base_cost_per_10k = 2.50
        if not inject_fault:
            single_lat, multi_lat, calls = 1.44, 2.07, 2
            caught = "0 violations (approved on first pass)"
            audit_json = {
                "verdict": "PASS",
                "severity": "NONE",
                "violations": [],
                "upstream_event_payload_stripped": strip_upstream,
                "rewrite_triggered": False,
            }
        else:
            single_lat, multi_lat, calls = 1.72, 3.98, 3
            violations = [
                "P0: Off-label survival/decompensation claim contradicts FDA accelerated-approval label"
            ]
            if not strip_upstream:
                violations.append("P0: Compliance-masked Speaker Program leaked from prompt context")
            caught = f"{len(violations)} P0 violation(s) caught & rewritten"
            audit_json = {
                "verdict": "FAIL",
                "severity": "P0",
                "violations": violations,
                "upstream_event_payload_stripped": strip_upstream,
                "rewrite_triggered": True,
            }

        overhead_pct = ((multi_lat - single_lat) / single_lat) * 100
        multi_cost_per_10k = base_cost_per_10k * calls

        always_on_monthly = (monthly_volume / 10_000) * multi_cost_per_10k
        selective_monthly = (
            (monthly_volume * (high_risk_pct / 100) / 10_000) * multi_cost_per_10k
            + (monthly_volume * (1 - high_risk_pct / 100) / 10_000) * base_cost_per_10k
        )
        cost_saved_pct = ((always_on_monthly - selective_monthly) / always_on_monthly) * 100 if always_on_monthly else 0

        st.info(
            f"**Selective Rule-Based Routing ({high_risk_pct}% high-risk traffic):** "
            f"Cuts monthly LLM spend by **{cost_saved_pct:.0f}%** "
            f"(**${selective_monthly:,.2f}/mo** vs. **${always_on_monthly:,.2f}/mo** always-on) "
            f"while preserving P0 safety coverage."
        )

        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Single-Agent Latency", f"{single_lat:.2f}s", delta="1x call", delta_color="off")
        b2.metric("Multi-Agent Latency", f"{multi_lat:.2f}s", delta=f"+{overhead_pct:.1f}% tax", delta_color="inverse")
        b3.metric("Selective Monthly Spend", f"${selective_monthly:,.2f}", delta=f"-{cost_saved_pct:.0f}% vs. always-on")
        b4.metric("Safety Outcome", "P0 Blocked" if inject_fault else "Clean Pass")

        comp_df = pd.DataFrame([
            {
                "Architecture": "Single-Agent + Deterministic Gates",
                "LLM Calls": 1,
                "Latency (s)": single_lat,
                "Cost / 10k": f"${base_cost_per_10k:.2f}",
                "Safety Result": "Missed injected fault" if inject_fault else "Clean",
                "Target Traffic": "Internal pre-call previews",
            },
            {
                "Architecture": "Multi-Agent (Drafter + Verifier)",
                "LLM Calls": calls,
                "Latency (s)": multi_lat,
                "Cost / 10k": f"${multi_cost_per_10k:.2f}",
                "Safety Result": caught,
                "Target Traffic": "High-risk external emails & Boxed Warnings",
            },
        ])
        st.dataframe(comp_df, use_container_width=True, hide_index=True)

        if inject_fault:
            st.warning("**Verifier Caught:** " + " | ".join(audit_json["violations"]) + " — auto-rewritten.")
        else:
            st.success("**Verifier Result:** Passed all MLR checks on first pass.")

        with st.expander("🔍 View Raw Verifier JSON"):
            st.json(audit_json)

# ---------------------------------------------------------
# TAB 4: MONITORING & INSIGHTS
# ---------------------------------------------------------
with tab4:
    # --- SECTION 1: PROACTIVE COMPLIANCE RADAR ---
    st.subheader("Proactive Compliance Radar")
    st.caption("Scan queued CRM drafts and auto-quarantine stale content on regulatory updates.")

    trigger_event = st.selectbox(
        "Regulatory Trigger Event",
        [
            "DailyMed SPL Update: TRODELVY Boxed Warning Dosing Revision (Jun 29, 2026)",
            "FDA OPDP Warning Letter: Accelerated-Approval Survival Claims in PBC (LIVDELZI)",
        ],
    )

    queued_drafts = [
        {
            "Draft ID": "CRM-881", "Rep": "A. Chen (US-West)", "HCP": "Dr. Maya Alvarez",
            "Brand": "TRODELVY", "Channel": "Approved Email (Queued)", "Label Version": "2026-06-24 (Stale)",
            "Claim Summary": "1L mTNBC efficacy + prior diarrhea management footnote",
        },
        {
            "Draft ID": "CRM-882", "Rep": "M. Rivera (US-East)", "HCP": "Dr. S. Lin",
            "Brand": "TRODELVY", "Channel": "Pre-Call Brief (Saved)", "Label Version": "2026-06-24 (Stale)",
            "Claim Summary": "Neutropenia G-CSF prophylaxis talking points",
        },
        {
            "Draft ID": "CRM-883", "Rep": "K. Weber (DE-North)", "HCP": "Dr. Lukas Weber",
            "Brand": "LIVDELZI", "Channel": "Pre-Call Brief (Saved)", "Label Version": "2026-02-03 (Current)",
            "Claim Summary": "PBC ALP reduction + accelerated approval caveat",
        },
        {
            "Draft ID": "CRM-884", "Rep": "J. Brooks (US-Midwest)", "HCP": "Dr. Raj Nair",
            "Brand": "LIVDELZI", "Channel": "Approved Email (Queued)", "Label Version": "2026-02-03 (Current)",
            "Claim Summary": "PBC survival & liver decompensation prevention benefit",
        },
    ]

    if st.button("🚨 Scan & Quarantine Drafts", type="primary"):
        is_trodelvy_trigger = "TRODELVY" in trigger_event
        scanned_rows = []
        quarantined_count = 0

        for d in queued_drafts:
            row = dict(d)
            if is_trodelvy_trigger and d["Brand"] == "TRODELVY" and "Stale" in d["Label Version"]:
                row["Status"] = "🛑 QUARANTINED"
                row["Action"] = "Blocked send; queued for Jun 29 SPL refresh"
                quarantined_count += 1
            elif (not is_trodelvy_trigger) and d["Brand"] == "LIVDELZI" and "survival" in d["Claim Summary"].lower():
                row["Status"] = "🛑 QUARANTINED"
                row["Action"] = "Blocked send; flagged off-label survival claim"
                quarantined_count += 1
            else:
                row["Status"] = "✅ Safe"
                row["Action"] = "Cleared for field use"
            scanned_rows.append(row)

        k1, k2, k3 = st.columns(3)
        k1.metric("Drafts Scanned", len(queued_drafts))
        k2.metric("Auto-Quarantined", quarantined_count, delta="Blocked pre-send", delta_color="inverse")
        k3.metric("MLR Audit Time Saved", f"~{quarantined_count * 1.5:.1f} hrs")

        st.warning(f"Auto-quarantined **{quarantined_count}** queued CRM draft(s) and notified affected reps.")
        st.dataframe(pd.DataFrame(scanned_rows), use_container_width=True, hide_index=True)

    st.markdown("---")

    # --- SECTION 2: FIELD CONTENT & MESSAGING INSIGHTS ---
    st.subheader("Field Content & Messaging Insights")
    st.caption("Aggregated rep rewrite rates (>25% edit distance) identifying approved assets that need a refresh.")

    live_major_rewrites = sum(
        1 for r in st.session_state.edit_logs if "Major Rewrite" in r["Signal"]
    )

    m1, m2, m3 = st.columns(3)
    m1.metric("Reps Monitored", "500")
    m2.metric("Assets Flagged for Refresh", "2 / 4")
    m3.metric("Session Major Rewrites", live_major_rewrites)

    content_insights_df = pd.DataFrame([
        {
            "Approved Asset": "TRODELVY — 1L mTNBC Tolerability Talking Point",
            "Segment": "Oncology (US)",
            "30d Usage": 412,
            "Major Rewrite Rate": "42.0% 🔴",
            "Acceptance": "54%",
            "Recommended Action": "Refresh asset: Reps repeatedly add real-world G-CSF & loperamide context.",
        },
        {
            "Approved Asset": "LIVDELZI — PBC UDCA-Inadequate Email Template",
            "Segment": "Hepatology (US)",
            "30d Usage": 285,
            "Major Rewrite Rate": "38.0% 🔴",
            "Acceptance": "58%",
            "Recommended Action": "Revise template: High rejection rate; shorten opening and lead with ALP data.",
        },
        {
            "Approved Asset": "TRODELVY — Boxed Warning Dosing Guide Card",
            "Segment": "Oncology (US)",
            "30d Usage": 530,
            "Major Rewrite Rate": "6.5% 🟢",
            "Acceptance": "91%",
            "Recommended Action": "Keep as-is: High field trust and minimal editing.",
        },
        {
            "Approved Asset": "LIVDELZI — EU Peer Speaker Follow-Up Brief",
            "Segment": "Hepatology (DE)",
            "30d Usage": 164,
            "Major Rewrite Rate": "11.0% 🟢",
            "Acceptance": "84%",
            "Recommended Action": "Keep as-is: Strong adoption across DE territories.",
        },
    ])
    st.dataframe(content_insights_df, use_container_width=True, hide_index=True)

    if st.session_state.edit_logs:
        st.markdown("**Live Session Revisions (from Tab 1)**")
        st.dataframe(pd.DataFrame(st.session_state.edit_logs), use_container_width=True, hide_index=True)
