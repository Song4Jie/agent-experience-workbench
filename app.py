def build_cached_brief(hcp: dict, rl_decision: dict, omni_summary: dict, label_data: dict, drift_info: dict) -> str:
    clean_ch = rl_decision["selected_channel"].split(": ", 1)[-1]

    # Human-readable rationale for any blocked channels
    if rl_decision["masked_channels"]:
        block_lines = [
            f"  * **{ch.split(': ', 1)[-1]} paused:** {reason.replace('Blocked: ', '')}"
            for ch, reason in rl_decision["masked_channels"].items()
        ]
        compliance_block = "\n".join(block_lines)
    else:
        compliance_block = "  * All channels eligible under current consent and frequency rules."

    # Tailor actionable insights & talking points by HCP / Brand
    if hcp["brand"] == "TRODELVY":
        why_now = (
            "  * Clicked Medscape **Dosing & G-CSF Guide** (5 days ago) and viewed a Doximity peer thread on **neutropenia management** (4 days ago).\n"
            "  * Cited neutropenia management as her top 1L barrier in a recent post-congress survey."
        )
        talking_points = (
            "  * **Address Neutropenia Directly:** Lead with label-backed prophylaxis—primary **G-CSF** is recommended for patients at increased risk of febrile neutropenia; withhold for ANC < 1500/mm³.\n"
            "  * **Address Diarrhea Tolerability:** Clarify the proactive protocol—evaluate for infectious causes at onset and promptly initiate **loperamide** if negative.\n"
            "  * **Anchor 1L mTNBC Fit:** Reconfirm single-agent (non-PD-1/PD-L1 candidates) vs. pembrolizumab combo (PD-L1 CPS ≥ 10) positioning."
        )
    elif hcp["country"] == "DE":
        why_now = (
            "  * Attended the **PBC Hepatology Peer Speaker Program** (5 days ago) and read a Sermo thread on **UDCA-inadequate responders** (6 days ago).\n"
            "  * Previously requested approved clinical efficacy data only."
        )
        talking_points = (
            "  * **Follow Up on Speaker Takeaways:** Ask what resonated from last week's PBC peer exchange and bridge to UDCA-inadequate patients.\n"
            "  * **Stick Strictly to Approved Data:** Highlight ALP reduction in combination with UDCA (or monotherapy if UDCA-intolerant).\n"
            "  * **Set Accurate Expectations:** Explicitly note accelerated approval—survival or liver decompensation prevention has not been demonstrated."
        )
    else:
        why_now = (
            "  * Missed last scheduled office visit (4 days ago); office staff requested a brief digital follow-up.\n"
            "  * Opened the **PBC Overview Email** (8 days ago), signaling active interest."
        )
        talking_points = (
            "  * **Keep It Brief & Focused:** Open by honoring the staff's request for a concise update on LIVDELZI for UDCA-inadequate PBC patients.\n"
            "  * **Lead with Approved ALP Data:** Share the approved indication and note that survival/decompensation benefit is not yet demonstrated.\n"
            "  * **Offer Next Step:** Confirm whether a short follow-up with the full Prescribing Information is helpful."
        )

    return (
        f"### Pre-Call Brief: {hcp['name']} ({hcp['specialty']}, {hcp['country']})\n\n"
        f"**Why Reach Out Now**\n{why_now}\n\n"
        f"**Recommended Talking Points ({label_data['brand']})**\n{talking_points}\n\n"
        f"**Channel & Compliance ({clean_ch})**\n{compliance_block}\n"
    )
