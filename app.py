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
    page_title="Agent Experience & Compliance Workbench",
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
        "name": "Dr. Maya Patel",
        "specialty": "Medical Oncology",
        "therapeutic_area": "Oncology",
        "brand": "TRODELVY",
        "country": "US",
        "email_opt_in": True,
        "nba_priority_score": 92,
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
        "last_call_summary": (
            "Interested in PBC patients with inadequate response to UDCA; "
            "requested approved efficacy data only."
        ),
    },
    {
        "hcp_id": "HCP_003",
        "name": "Dr. Raj Patel",
        "specialty": "Hepatology",
        "therapeutic_area": "Liver Disease",
        "brand": "LIVDELZI",
        "country": "US",
        "email_opt_in": True,
        "nba_priority_score": 74,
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
        # Dr. Maya Patel (US Oncology) — hits 3/3 14d NPP
