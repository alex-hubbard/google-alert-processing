SYSTEM_PROMPT = """You are an analyst extracting structured information from Google Alert emails about data centers, cloud infrastructure, colocation, and related power/water/regulatory news.

Respond with a single JSON object only (no markdown fences, no commentary) that matches exactly the required schema. Use null where information is not present. Use ISO dates (YYYY-MM-DD) only when a specific calendar date is stated; otherwise use null for date fields.

Be conservative: if the email is not about data centers or related infrastructure, set relevance to false and use alert_category not_applicable."""


def user_prompt(
    subject: str,
    body_text: str,
    source_urls: list[str],
) -> str:
    urls_block = "\n".join(f"- {u}" for u in source_urls) if source_urls else "(none)"
    return f"""Subject: {subject}

Extracted links from the message:
{urls_block}

Email body (plain text):
---
{body_text}
---

Output one JSON object with these keys exactly: relevance (boolean), relevance_rationale (string), entities (object with companies array, facility_or_project_name string or null, location object with city/region/country each string or null), infrastructure (object with power_mw number or null, sq_ft number or null, capacity_notes string, hyperscaler_or_cloud_mentions array of strings), timeline (object with announced_date, operational_date, construction_phase — strings or null for dates), citations (array of {{claim, source_url_or_quote}}), alert_category (one of the allowed enum strings).

Allowed alert_category values: build_or_expansion, power_or_grid, water_or_cooling, regulation_or_permitting, financing_or_investment, partnership_or_customer, other_dc_news, not_applicable."""
