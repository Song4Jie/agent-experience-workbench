# Regulated Agent Experience & Reliability Workbench

**Live Interactive Demo:** [https://agent-experience-workbench.streamlit.app/](https://agent-experience-workbench.streamlit.app/)

## Why I Built This

Most AI agent demos stop at the happy path. I built this workbench based on lessons learned the hard way from launching production ML and GenAI products:

* **Upstream data hygiene makes or breaks the agent:** Entity matching, cleaning dirty vendor feeds, and handling RAG context carefully (like never truncating critical safety text) are far easier to design up front than to patch after launch.
* **Post-launch monitoring and cost optimization are unglamorous—until they break:** They are often the least exciting parts of the roadmap for PMs, but I learned early on how fast unmonitored models erode user trust (for example, watching a production time-series Sales Change Detection model flood field teams with false alerts when COVID hit).

My goal wasn't just to build a working agent—it was to build the surrounding reliability layer that catches what actually goes wrong in production: tail-latency outages, silent fallback hallucinations, prompt-context leakage, and the real latency and cost trade-offs of multi-agent verification.

## System Architecture (Deterministic Code for Rules, LLMs for Synthesis)
```text
[Media Vendor Feeds] 
   --> 1. Upstream Data Contract & Quarantine (blocks missing NPI, unverified consent, invalid taxonomy)
   --> 2. Compliance-Masked RL Bandit (masks GDPR/frequency-capped/cooldown arms BEFORE Thompson Sampling)
   --> 3. Live openFDA + DailyMed Retrieval (full Boxed Warning + federal label version-drift detector)
   --> 4. Latency-Budgeted Fallback Router (hard wall-clock timeout -> fast fallback -> raw-label fallback)
   --> 5. Optional Multi-Agent MLR Verifier (JSON P0 audit + targeted rewrite benchmarked vs. single agent)
