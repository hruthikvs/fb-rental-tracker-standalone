#!/usr/bin/env python3
"""
Deterministic Facebook group scraper using Chrome DevTools MCP.
Reads selectors.json. Writes raw_posts.json.
Returns number of posts found (0 = selectors broken, run bootstrap_selectors.py).
"""

import asyncio
import json
import re
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


SELECTORS_PATH = Path("selectors.json")
RAW_POSTS_PATH = Path("raw_posts.json")

# JS injected into the page to scroll, expand, and extract posts.
# Placeholders {HOURS}, {SCROLL_STEPS}, {SCROLL_PX}, {SCROLL_DELAY_MS},
# {POST_ITEM}, {POST_TEXT_SEL}, {MIN_LEN}, {LINK_PATTERN} are filled in Python.
_EXTRACT_JS = r"""
async () => {
  const HOURS = {HOURS};
  const cutoff = Date.now() - HOURS * 60 * 60 * 1000;

  // Scroll to top then scroll down slowly to load posts
  window.scrollTo(0, 0);
  await new Promise(r => setTimeout(r, 2000));

  for (let i = 0; i < {SCROLL_STEPS}; i++) {
    window.scrollBy(0, {SCROLL_PX});
    await new Promise(r => setTimeout(r, {SCROLL_DELAY_MS}));
    // Expand truncated posts
    document.querySelectorAll('div[role="button"], span[role="button"]').forEach(el => {
      if (el.innerText.trim().toLowerCase() === 'see more') el.click();
    });
  }
  await new Promise(r => setTimeout(r, 1500));

  const results = [];
  const seenUrls = new Set();
  const seenTexts = new Set();

  document.querySelectorAll('{POST_ITEM}').forEach((item, idx) => {
    // Pick longest dir="auto" text block
    let text = '';
    item.querySelectorAll('{POST_TEXT_SEL}').forEach(el => {
      const t = el.innerText.trim();
      if (t.length > text.length) text = t;
    });
    if (text.length < {MIN_LEN}) return;

    const textKey = text.slice(0, 80);
    if (seenTexts.has(textKey)) return;
    seenTexts.add(textKey);

    // Post URL (strip query params)
    let url = '';
    item.querySelectorAll('a[href]').forEach(el => {
      const href = (el.href || '').split('?')[0];
      if (href.includes('{LINK_PATTERN}') && !url) url = href;
    });
    if (!url) url = window.location.href.split('?')[0] + '#item-' + idx;
    if (seenUrls.has(url)) return;
    seenUrls.add(url);

    // Author
    let author = '';
    item.querySelectorAll('a[href]').forEach(el => {
      if (author) return;
      const href = el.href || '';
      const t = el.innerText.trim();
      if (t.length > 1 && t.length < 80
          && !href.includes('/groups/')
          && !href.includes('/posts/')
          && (href.includes('facebook.com') || href.includes('fb.com'))) {
        author = t;
      }
    });

    // Timestamp (relative: "2h", "30m", "1d")
    let timestamp_iso = '';
    item.querySelectorAll('span, a').forEach(el => {
      if (timestamp_iso) return;
      const t = (el.innerText || '').trim();
      const now = Date.now();
      let ms = 0;
      if (t.match(/^(\d+)m$/)) ms = parseInt(t) * 60000;
      else if (t.match(/^(\d+)h$/)) ms = parseInt(t) * 3600000;
      else if (t.match(/^(\d+)d$/)) ms = parseInt(t) * 86400000;
      if (ms > 0) timestamp_iso = new Date(now - ms).toISOString();
    });

    if (timestamp_iso) {
      if (new Date(timestamp_iso).getTime() < cutoff) return;
    }

    results.push({ url, author, timestamp_iso, text: text.slice(0, 4000) });
  });

  return JSON.stringify(results);
}
"""


def _build_js(sel: dict, hours: int) -> str:
    return _EXTRACT_JS.replace("{HOURS}", str(hours)) \
        .replace("{SCROLL_STEPS}", str(sel.get("scroll_steps", 30))) \
        .replace("{SCROLL_PX}", str(sel.get("scroll_px_per_step", 700))) \
        .replace("{SCROLL_DELAY_MS}", str(sel.get("scroll_delay_ms", 1000))) \
        .replace("{POST_ITEM}", sel["post_item"]) \
        .replace("{POST_TEXT_SEL}", sel["post_text_selector"]) \
        .replace("{MIN_LEN}", str(sel.get("min_post_text_length", 40))) \
        .replace("{LINK_PATTERN}", sel.get("post_link_pattern", "/posts/"))


async def _call_tool(session: ClientSession, tool_name: str, args: dict):
    result = await session.call_tool(tool_name, args)
    if result.isError:
        raise RuntimeError(f"MCP tool {tool_name} error: {result.content}")
    for block in result.content:
        if hasattr(block, "text"):
            return block.text
    return ""


async def scrape(group_urls: list[str], hours: int, mcp_command: list[str]) -> list[dict]:
    sel = json.loads(SELECTORS_PATH.read_text(encoding="utf-8"))
    js = _build_js(sel, hours)

    server_params = StdioServerParameters(command=mcp_command[0], args=mcp_command[1:])
    all_posts: list[dict] = []
    seen_urls: set[str] = set()

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Open each group in a new tab
            page_ids = []
            for url in group_urls:
                raw = await _call_tool(session, "new_page", {"url": url})
                data = json.loads(raw) if raw.strip().startswith("{") else {}
                page_ids.append(data.get("pageId") or data.get("id") or url)

            print("\nFacebook group(s) are open in Chrome.")
            print("Log in if needed, then press Enter here to start scraping...")
            input()

            for page_id in page_ids:
                # Switch to the tab
                try:
                    await _call_tool(session, "select_page", {"pageId": page_id})
                except Exception:
                    pass

                print(f"Scraping {page_id} ...")
                raw_result = await _call_tool(session, "evaluate_script", {"script": js})

                # evaluate_script may return the value wrapped in a result object
                try:
                    posts = json.loads(raw_result)
                    if isinstance(posts, str):
                        posts = json.loads(posts)
                except (json.JSONDecodeError, TypeError):
                    posts = []

                for post in posts:
                    if post.get("url") not in seen_urls:
                        seen_urls.add(post["url"])
                        all_posts.append(post)

    RAW_POSTS_PATH.write_text(
        json.dumps(all_posts, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Scraped {len(all_posts)} posts → {RAW_POSTS_PATH}")
    return all_posts


if __name__ == "__main__":
    import argparse, json as _json
    from pathlib import Path as _Path

    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--hours", type=int, default=None)
    args = parser.parse_args()

    cfg = _json.loads(_Path(args.config).read_text(encoding="utf-8"))
    hours = args.hours or cfg.get("time_window_hours", 24)
    mcp_cmd = cfg.get("mcp_command", ["npx", "@nickytonline/chrome-devtools-mcp"])

    posts = asyncio.run(scrape(cfg["group_urls"], hours, mcp_cmd))
    if len(posts) < 3:
        print("\nWARNING: fewer than 3 posts found.")
        print("The FB feed DOM may have changed. Run: python bootstrap_selectors.py")
        sys.exit(1)
