# Regulated Agent Experience & Reliability Workbench

**Live Interactive Demo:** `[PASTE YOUR STREAMLIT APP URL HERE]`  
**2-Minute Architecture Walkthrough (Loom):** `[PASTE YOUR LOOM URL HERE]`

## Why I Built This
Most AI agent demos stop at the happy path. I built this multi-stage agent prototype in Python (using live openFDA/DailyMed APIs and Gemini models) to get firsthand experience with **where agent experiences break in production**—tail-latency outages, silent fallback hallucinations, prompt-context leakage, and multi-agent cost/latency taxes—and to engineer concrete observability and release-gating controls around them.

## System Architecture (Deterministic Code for Rules, LLMs for Synthesis)
```text
[Media Vendor Feeds] 
   --> 1. Upstream Data Contract & Quarantine (blocks missing NPI, unverified consent, invalid taxonomy)
   --> 2. Compliance-Masked RL Bandit (masks GDPR/frequency-capped/cooldown arms BEFORE Thompson Sampling)
   --> 3. Live openFDA + DailyMed Retrieval (full Boxed Warning + federal label version-drift detector)
   --> 4. Latency-Budgeted Fallback Router (hard wall-clock timeout -> fast fallback -> raw-label fallback)
   --> 5. Optional Multi-Agent MLR Verifier (JSON P0 audit + targeted rewrite benchmarked vs. single agent)
