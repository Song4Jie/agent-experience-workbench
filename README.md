# 🛡️ Regulated Agent Experience & Reliability Workbench

**Live Demo:** [agent-experience-workbench.streamlit.app](https://agent-experience-workbench.streamlit.app/)

## Why I Built This
Anyone can prompt an LLM to summarize a customer account. In regulated enterprise environments, however, happy-path demos fail on Day 1—due to dirty vendor feeds, tail-latency spikes, subtle compliance leaks, and silent user distrust.

I built this workbench as the **PM Control Plane** behind that embedded card—to stress-test reliability, compliance guardrails, costs, and post-launch user trust before scaling to thousands of users.

---

## Why This Workflow Works
Instead of dumping raw data into one prompt, this 4-stage architecture puts **deterministic code, reinforcement learning, and LLMs** in the exact lanes where each excels:

1. **Code for Hard Rules, AI for Friction Resolution (Tab 1):** Upstream data contracts quarantine malformed or unconsented feeds before they touch the model. Deterministic masks lock out restricted or fatigued channels (0% policy violation), a contextual RL bandit adapts channel selection, and the LLM synthesizes recent signals into a scannable, **friction-resolution** brief (pairing a detected customer barrier with a compliant next step).
2. **Pre-Launch Release Gates & Proven Lift (Tab 2):** Every prompt or model change must clear a 20-case severity-weighted eval suite (any `P0` compliance or grounding failure blocks release), paired with a 1,000-interaction A/B simulation proving lift over static rules.
3. **Selective Routing Economics (Tab 3):** Rather than paying a 2x–3x multi-agent cost and latency tax on 100% of traffic, rule-based routing sends only high-risk external outreach through an independent Verifier Agent—cutting monthly LLM spend by >50% without sacrificing `P0` safety.
4. **Closed-Loop Trust & Day-2 Operations (Tabs 1 & 4):** Passing evals doesn't prove user trust. Tracking **user edit-rate** (>25% rewrite = silent trust drop) surfaces underperforming messaging for Marketing refreshes, while an event-driven radar auto-quarantines stale queued CRM drafts the moment a policy or label changes. *(Production note: While this prototype connects heavy edits directly to the RL loop for demonstration, production systems decouple **content-quality feedback**—edit rates driving prompt/asset refreshes—from **channel-selection rewards** so clunky copy never corrupts channel win rates.)*

---

## Why Pharma as the Stress Test — and How It Adapts
This prototype uses **Pharma Commercial Sales** (live openFDA/DailyMed labels, FDA Fair Balance, Boxed Warnings, and US CAN-SPAM vs. EU GDPR) as a deliberate **high-bar regulatory stress test**. If an agent control plane can survive FDA labeling rules and multi-vendor pharma data contracts, adapting it to other compliance-sensitive account summary workflows is a simplification, not a stretch:

* **Wealth Management & FinServ:** Ground advisor pre-call briefs in FINRA/SEC-approved disclosures, mask restricted products by client risk tier, and auto-quarantine queued drafts when compliance guidance updates.
* **Enterprise B2B SaaS Sales:** Ground account briefs in 10-K filings, CRM call notes, and approved ROI case studies—blocking unverified claims and tracking seller edit rates to refine GTM messaging.
* **Insurance & Healthcare Ops:** Synthesize member or account history into next-best-action plays while enforcing HIPAA/GDPR consent masks and state-specific rules.

---

## Demo Mode & Running Live
The hosted app defaults to **Cached Replay (Instant / $0)**—a deterministic test fixture so anyone can inspect every guardrail and trace instantly without API latency or 503 outages. To run against live **Gemini, openFDA, and DailyMed** endpoints, switch **Execution Mode** in the sidebar to **Live Gemini API** and add `GEMINI_API_KEY` to `.streamlit/secrets.toml`.
