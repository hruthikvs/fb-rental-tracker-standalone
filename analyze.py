#!/usr/bin/env python3
"""
Per-post field extraction using Agno + Kimi K2.
Reads raw_posts.json + config.json. Writes extracted_posts.json.
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

RAW_POSTS_PATH = Path("raw_posts.json")
EXTRACTED_PATH = Path("extracted_posts.json")
PROMPT_PATH    = Path("prompts/extractor.md")


class ListingExtraction(BaseModel):
    is_room_listing:  bool   = Field(description="True if this is a room/flat available for rent")
    society_name:     str    = Field(description="Building or society name, empty string if unknown")
    area_locality:    str    = Field(description="Neighbourhood/area, empty string if unknown")
    flat_type:        str    = Field(description="1BHK/2BHK/3BHK/4BHK/Studio/1RK/Unknown")
    room_type:        str    = Field(description="Master/Semi-Master/Single/Shared/Full Flat/Unknown")
    rent:             int    = Field(description="Monthly rent in ₹, 0 if unknown")
    maintenance:      int    = Field(description="Monthly maintenance in ₹, 0 if included or unknown")
    deposit_months:   int    = Field(description="Security deposit in months, 0 if unknown")
    brokerage:        str    = Field(description="None/Applicable/₹X/Unknown")
    available_from:   str    = Field(description="Date string, Immediate, or Unknown")
    furnishing:       str    = Field(description="Fully Furnished/Semi-Furnished/Unfurnished/Unknown")
    gated_community:  str    = Field(description="Yes/No/Unknown")
    amenities_summary: str   = Field(description="1-2 sentence summary of amenities")
    contact_number:   str    = Field(description="Phone number digits only, empty string if none")
    google_maps_link: str    = Field(description="Maps/forms URL if present, else empty string")
    veg_only:         str    = Field(description="Yes/No/Unknown")
    bachelor_friendly: str   = Field(description="Yes/No/Unknown")


def _make_agent(cfg: dict):
    from agno.agent import Agent
    from agno.models.openai.like import OpenAILike

    model_cfg = cfg.get("models", {}).get("extractor", {})
    key_env   = model_cfg.get("api_key_env", "MOONSHOT_API_KEY")
    api_key   = os.environ.get(key_env)
    if not api_key:
        print("ERROR: MOONSHOT_API_KEY not set in environment / .env")
        sys.exit(1)

    model = OpenAILike(
        id=model_cfg.get("id", "kimi-k2.5"),
        api_key=api_key,
        base_url=model_cfg.get("base_url", "https://api.moonshot.ai/v1"),
    )
    system_message = PROMPT_PATH.read_text(encoding="utf-8")
    return Agent(model=model, system_message=system_message, output_schema=ListingExtraction)


def extract_all(cfg: dict) -> list[dict]:
    raw_posts = json.loads(RAW_POSTS_PATH.read_text(encoding="utf-8"))
    if not raw_posts:
        print("raw_posts.json is empty — nothing to analyze.")
        return []

    agent = _make_agent(cfg)
    results: list[dict] = []

    for i, post in enumerate(raw_posts, 1):
        text = post.get("text", "").strip()
        if not text:
            continue

        print(f"  [{i}/{len(raw_posts)}] Extracting: {text[:60].replace(chr(10), ' ')}...")

        try:
            response = agent.run(text)
            extraction = response.content
            if isinstance(extraction, ListingExtraction):
                data = extraction.model_dump()
            elif isinstance(extraction, dict):
                data = extraction
            else:
                data = json.loads(str(extraction))
        except Exception as e:
            print(f"    WARNING: extraction failed ({e}), skipping post.")
            continue

        # Merge extraction with scraped metadata
        data["url"]           = post.get("url", "")
        data["author"]        = post.get("author", "")
        data["timestamp_iso"] = post.get("timestamp_iso", "")
        data["total_monthly"] = data["rent"] + data["maintenance"]

        results.append(data)

    EXTRACTED_PATH.write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Extracted {len(results)} posts -> {EXTRACTED_PATH}")
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    extract_all(cfg)
