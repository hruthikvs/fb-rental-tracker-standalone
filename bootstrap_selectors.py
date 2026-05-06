#!/usr/bin/env python3
"""
Self-healing selector discovery using Agno + Kimi K2 + Chrome DevTools MCP.
Run this when scrape.py returns 0 posts (FB DOM has changed).
Writes a new selectors.json that scrape.py will use.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

SELECTORS_PATH = Path("selectors.json")
PROMPT_PATH    = Path("prompts/selector_discovery.md")
CONFIG_PATH    = Path("config.json")


def _make_agent():
    from agno.agent import Agent
    from agno.models.openai.like import OpenAILike

    api_key = os.environ.get("MOONSHOT_API_KEY") or os.environ.get("EXTRACTOR_API_KEY")
    if not api_key:
        print("ERROR: MOONSHOT_API_KEY not set.")
        sys.exit(1)

    model = OpenAILike(
        id="kimi-k2",
        api_key=api_key,
        base_url="https://api.moonshot.ai/v1",
    )
    system_message = PROMPT_PATH.read_text(encoding="utf-8")
    return Agent(model=model, system_message=system_message)


async def _discover(group_url: str, mcp_command: list[str]) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from agno.tools.function import Function

    server_params = StdioServerParameters(command=mcp_command[0], args=mcp_command[1:])

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Open the group
            raw = await session.call_tool("new_page", {"url": group_url})

            print("\nFacebook group is open in Chrome.")
            print("Log in if needed, scroll until posts are visible, then press Enter...")
            input()

            # Give the agent a tool to evaluate JS in the page
            async def evaluate_js(code: str) -> str:
                """Run JavaScript in the current browser page and return the result."""
                result = await session.call_tool("evaluate_script", {"script": code})
                for block in result.content:
                    if hasattr(block, "text"):
                        return block.text
                return ""

            # Build the agent with the evaluate_js tool
            agent = _make_agent()

            # Register the tool manually so the agent can call it
            from agno.tools.function import Function
            agent.tools = [Function.from_callable(evaluate_js)]

            print("Agent is probing the DOM for working selectors...")
            response = agent.run(
                "The user is on a Facebook group feed page. "
                "Discover the correct CSS selectors for post containers and text. "
                "Use evaluate_js to test selectors. Output only the final JSON."
            )

            # Parse the JSON from the agent's response
            raw_text = response.content if isinstance(response.content, str) else str(response.content)

            # Extract JSON block from the response
            start = raw_text.find("{")
            end   = raw_text.rfind("}") + 1
            if start == -1 or end == 0:
                raise ValueError(f"No JSON found in agent response:\n{raw_text}")

            new_selectors = json.loads(raw_text[start:end])
            return new_selectors


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Discover Facebook feed selectors")
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    group_url = cfg["group_urls"][0]
    mcp_cmd   = cfg.get("mcp_command", ["npx", "@nickytonline/chrome-devtools-mcp"])

    print(f"Discovering selectors for: {group_url}")
    try:
        new_selectors = asyncio.run(_discover(group_url, mcp_cmd))
    except Exception as e:
        print(f"ERROR during discovery: {e}")
        sys.exit(1)

    # Preserve the scroll/timing settings from the existing selectors.json
    if SELECTORS_PATH.exists():
        old = json.loads(SELECTORS_PATH.read_text(encoding="utf-8"))
        for key in ("scroll_steps", "scroll_px_per_step", "scroll_delay_ms", "min_post_text_length"):
            if key not in new_selectors and key in old:
                new_selectors[key] = old[key]

    SELECTORS_PATH.write_text(
        json.dumps(new_selectors, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nNew selectors written to {SELECTORS_PATH}")
    print("Run python run.py to scrape with the updated selectors.")


if __name__ == "__main__":
    main()
