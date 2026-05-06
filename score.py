#!/usr/bin/env python3
"""
Pure-Python broker detection and match scoring.
Reads extracted_posts.json + config.json. Writes analyzed_posts.json.
No LLM calls.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

EXTRACTED_PATH = Path("extracted_posts.json")
ANALYZED_PATH  = Path("analyzed_posts.json")

# Hyderabad area adjacency for commute estimation.
# office_location from config is compared against area_locality.
SAME_AREA = {
    "gachibowli":       {"gachibowli", "financial district", "raidurg", "nanakramguda"},
    "financial district": {"financial district", "gachibowli", "raidurg", "nanakramguda"},
    "raidurg":          {"raidurg", "gachibowli", "financial district"},
    "hitech city":      {"hitech city", "hitec city", "madhapur", "kondapur"},
    "hitec city":       {"hitech city", "hitec city", "madhapur", "kondapur"},
    "madhapur":         {"madhapur", "hitech city", "hitec city", "kondapur", "jubilee hills"},
    "kondapur":         {"kondapur", "madhapur", "hitech city", "gachibowli"},
    "jubilee hills":    {"jubilee hills", "road no 10", "banjara hills", "film nagar"},
    "banjara hills":    {"banjara hills", "jubilee hills", "film nagar"},
}

CLOSE_TO = {
    "gachibowli":       {"manikonda", "nanakramguda", "tellapur", "hafeezpet", "miyapur"},
    "financial district": {"manikonda", "hafeezpet", "kokapet"},
    "hitech city":      {"hafeezpet", "manikonda", "sri ram nagar", "miyapur"},
    "hitec city":       {"hafeezpet", "manikonda", "sri ram nagar", "miyapur"},
    "madhapur":         {"manikonda", "hafeezpet", "sri ram nagar", "jubilee hills"},
    "kondapur":         {"hafeezpet", "miyapur", "manikonda", "Sri ram nagar"},
}

MODERATE_TO = {
    "gachibowli":       {"begumpet", "ameerpet", "sr nagar", "kukatpally"},
    "financial district": {"begumpet", "ameerpet", "sr nagar"},
    "hitech city":      {"begumpet", "ameerpet", "banjara hills"},
    "hitec city":       {"begumpet", "ameerpet", "banjara hills"},
    "madhapur":         {"begumpet", "ameerpet"},
}


def _commute(office: str, area: str) -> tuple[str, int]:
    """Returns (label, score)."""
    o = office.lower().strip()
    a = area.lower().strip()
    if not a:
        return "Unknown", 10
    same = SAME_AREA.get(o, set())
    if a in same or a == o:
        return "Same area", 25
    close = CLOSE_TO.get(o, set())
    if a in close:
        return "Close (<5km)", 18
    moderate = MODERATE_TO.get(o, set())
    if a in moderate:
        return "Moderate (5–15km)", 12
    # Check partial match for same area
    for region in same:
        if region in a or a in region:
            return "Same area", 25
    for region in close:
        if region in a or a in region:
            return "Close (<5km)", 18
    return "Far (>15km)", 5


def _budget_score(total: int, cfg: dict) -> int:
    if total == 0:
        return 15  # unknown price → neutral
    ideal_min = cfg["budget_ideal_min"]
    ideal_max = cfg["budget_ideal_max"]
    hard_min  = cfg["budget_hard_min"]
    hard_max  = cfg["budget_hard_max"]

    if ideal_min <= total <= ideal_max:
        return 30
    midpoint  = (ideal_min + ideal_max) / 2
    half_span = (ideal_max - ideal_min) / 2 + (hard_max - ideal_max)
    score = 30 * (1 - abs(total - midpoint) / half_span)
    return max(0, round(score))


def _room_score(room_type: str, preference: str) -> int:
    rt = room_type.lower()
    pref = preference.lower()
    if pref == "any":
        return 10
    if pref == "any_private":
        return 10 if rt in ("master", "semi-master", "single", "full flat") else 5 if rt == "shared" else 5
    if pref == "single":
        if rt == "single":   return 10
        if rt in ("semi-master",): return 5
        if rt == "master":   return 3
        return 0
    if pref == "master":
        if rt == "master":   return 10
        if rt == "semi-master": return 7
        if rt == "single":   return 3
        return 0
    return 5


def _broker_score(flag: str) -> int:
    return {"None": 15, "Doubt": 9, "Suspected": 4, "Likely": 0}.get(flag, 15)


def _gated_score(gated: str, pref: str) -> int:
    if gated == "Yes":
        return 15
    if gated == "No":
        return 0 if pref == "required" else 0
    return 8  # Unknown


def _soft_score(post: dict) -> int:
    score = 5
    if post.get("veg_only") == "Yes":
        score -= 2.5
    if post.get("bachelor_friendly") == "No":
        score -= 2.5
    return max(0, round(score))


def _detect_brokers(posts: list[dict]) -> list[dict]:
    phone_map: dict[str, list[int]] = defaultdict(list)
    author_map: dict[str, list[int]] = defaultdict(list)

    for i, p in enumerate(posts):
        phone = p.get("contact_number", "").strip()
        if phone:
            phone_map[phone].append(i)
        author = p.get("author", "").strip()
        if author:
            author_map[author].append(i)

    flags  = ["None"] * len(posts)
    reasons = [""] * len(posts)

    def _upgrade(i: int, new_flag: str, reason: str):
        order = ["None", "Doubt", "Suspected", "Likely"]
        if order.index(new_flag) > order.index(flags[i]):
            flags[i] = new_flag
        reasons[i] = (reasons[i] + "; " + reason).strip("; ")

    # Phone repeats
    for phone, indices in phone_map.items():
        if len(indices) >= 2:
            for i in indices:
                _upgrade(i, "Suspected", f"Same phone in {len(indices)} posts")

    # Prolific author
    for author, indices in author_map.items():
        if len(indices) >= 3:
            for i in indices:
                _upgrade(i, "Likely", f"Author posted {len(indices)} listings")

    # Explicit brokerage mention in raw text (check amenities_summary as proxy)
    broker_kw = re.compile(r"brokerage applicable|brokerage:|broker fee|brokerage charges", re.I)
    for i, p in enumerate(posts):
        summary = p.get("amenities_summary", "") + p.get("brokerage", "")
        if broker_kw.search(summary):
            _upgrade(i, "Doubt", "Brokerage keyword detected")

    for i, p in enumerate(posts):
        p["broker_flag"]   = flags[i]
        p["broker_reason"] = reasons[i]

    return posts


def score_all(cfg: dict) -> list[dict]:
    posts = json.loads(EXTRACTED_PATH.read_text(encoding="utf-8"))
    prefs  = cfg.get("preferences", {})
    office = cfg.get("office_location", "")

    hard_min = cfg.get("budget_hard_min", 0)
    hard_max = cfg.get("budget_hard_max", 999999)

    # Hard filter
    filtered = []
    for p in posts:
        if not p.get("is_room_listing"):
            continue
        total = p.get("total_monthly", 0)
        if total > 0 and not (hard_min <= total <= hard_max):
            continue
        filtered.append(p)

    # Broker detection (cross-post)
    filtered = _detect_brokers(filtered)

    # Scoring
    gated_pref = prefs.get("gated_community", "preferred")
    room_pref  = prefs.get("room_type", "any_private")

    for p in filtered:
        commute_label, commute_pts = _commute(office, p.get("area_locality", ""))
        p["commute_estimate"] = commute_label

        budget_pts = _budget_score(p.get("total_monthly", 0), cfg)
        gated_pts  = _gated_score(p.get("gated_community", "Unknown"), gated_pref)
        broker_pts = _broker_score(p.get("broker_flag", "None"))
        room_pts   = _room_score(p.get("room_type", "Unknown"), room_pref)
        soft_pts   = _soft_score(p)

        p["match_score"] = budget_pts + commute_pts + gated_pts + broker_pts + room_pts + soft_pts

    filtered.sort(key=lambda p: p.get("match_score", 0), reverse=True)

    ANALYZED_PATH.write_text(
        json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Scored {len(filtered)} listings → {ANALYZED_PATH}")
    return filtered


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    score_all(cfg)
