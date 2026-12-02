# QuickShop

An agentic AI shopping assistant for clothing. Given a natural-language request, QuickShop
searches across retailers, gathers evidence on each candidate, and returns a short ranked
shortlist scored on three axes : **price**, **quality** (natural-fiber content), and **seller
legitimacy** : with the evidence behind every recommendation.

The chat remembers the conversation, so you can refine a search ("now under $50") and the
results update without starting over. Press **End chat** to finish and start fresh. Chats are
also cleared automatically after two hours of inactivity.

## Architecture

![QuickShop agentic system architecture](docs/architecture.jpg)

QuickShop is built as a single **orchestrating agent** (Strands harness, `gpt-oss-120b` via the
ASU Research Computing gateway) with a small set of typed tools and deterministic scoring. The
agent's job is not just to answer, but to decide *how* to answer : which is what makes the task
agentic rather than a single model call or a fixed pipeline.

### The agent's four decisions (its "agency")

1. **Clarify?** : Is the request specified well enough to search, or should it ask the user a
   question first (and which question yields the most for the fewest asks)?
2. **Search again?** : Are there enough good candidates, or should it widen/reword and search
   again? The agent decides when to stop looking.
3. **Which candidates to extract?** : Deep extraction costs API credits, so it picks only the
   candidates worth paying to investigate under the remaining budget.
4. **Abstain?** : Can it answer honestly, or is the correct response "no safe match" / "nothing
   in budget : raise it?" Choosing *not* to recommend is a first-class safety decision.

### Pipeline (input → output)

| Stage | What happens |
|-------|--------------|
| **1. Intake** | Check the request against required specs; ask clarifying questions if anything is missing. |
| **2. Discovery** | Call `search_listings` one or more times, widening until the candidate pool is sufficient. |
| **3. Triage** | Rank the pool on cheap listing-level signals; select which candidates justify expensive extraction under the budget. |
| **4. Evidence Extraction** | Parallel subagents (one per candidate, each from a fresh baseline) gather evidence via `fetch_product_evidence` and `check_merchant`. |
| **5. Scoring** | Deterministic Python scores each axis 1–5, applies the legitimacy gate, then ranks eligible candidates with a weighted geometric mean. |
| **6. Report** | Render the ranked shortlist (3–5) with evidence, a flagged higher-risk section, the rejection list, and a risk band. |

### Setup Instructions
```bash
# Clone and setup
git clone https://github.com/harpreet16/quickshop-shoppilot.git
cd quickshop-shoppilot
python -m venv .venv && source .venv/bin/activate
pip install -e .
cp .env.example .env  # Add: API_KEY, SERPAPI_KEY, FIRECRAWL_API_KEY, GEMINI_API_KEY

# Run QuickShop agent (interactive, output to terminal)
python -m quickshop 'black jeans under $80'

# Use single quotes, or zsh turns "$80" into "0".
# Run it again with the same results and no API calls (--frozen).
# Run the query once without --frozen first, so there is something saved.
python -m quickshop --frozen 'black jeans under $80'
python -m eval.runner --systems quickshop --frozen

# Turn the newest results file in eval/results/ into a results table (also saved as a .md file)
python -m eval.metrics

# Run baselines (output written to baselines/b*/output.txt)
python baselines/b0/run.py
python baselines/b1/run.py
python baselines/b2/run.py

# Run tests
pytest tests/
# Pre-captured outputs are in outputs/ folder:
#   outputs/quickshop_output.txt  - Main agent output
#   outputs/b0_output.txt         - B0 baseline
#   outputs/b1_output.txt         - B1 baseline
#   outputs/b2_output.txt         - B2 baseline
```

### Browser UI (local pilot)

```bash
source .venv/bin/activate
pip install -e '.[ui]'
streamlit run app.py
# Or start with the Frozen toggle enabled:
streamlit run app.py -- --frozen
```

Open http://127.0.0.1:8501. Project configuration binds the server to localhost;
this pilot has no authentication and must not be exposed publicly.

Live mode uses server-side `.env` keys: `API_KEY` (ASU gateway), `SERPAPI_KEY`
(add this manually if absent from your template), and `FIRECRAWL_API_KEY`.
No keys are entered or displayed in the page. Gemini is not needed for this UI.
Keep `QUICKSHOP_EVIDENCE_REPLAY=0` for fresh live evidence.

Try: **black straight-leg jeans, size 32 waist, under $80**. Reply to clarification
questions in the chat box; the same agent invocation continues. Follow-up requests
reuse the conversation. Session controls stay on the left, replies and questions in
center chat, and live tool/result cards in the right column. Activity cards show
running/completed calls with expandable inputs and outputs, category colors and
risk indicators; rejected products appear in red. Cards use tool results, not parsed AI prose.
Use **Hide live activity** in the sidebar to expand chat to full width; **Show live activity**
restores the right column without interrupting ongoing work. Tables grow naturally inside
the chat feed, which handles scrolling; neither table has its own scrollbar.
The **Options** table below the events table lists discovered products with brand,
wrapped title, a small product-link pill, and the current verdict. Brands come only
from explicit tool data (otherwise `—`); products remain unreviewed or awaiting a
verdict until assessed. Rejections appear in red.
A compact table inside the main chat feed summarizes the ten latest events (for example,
"Editorialist — Unrecognized seller"). Conversation and activity feeds auto-scroll
to new content; activity is chronological. Evidence and raw tool payloads stay
collapsed until expanded. The UI extra requires Streamlit 1.67+ for native auto-scroll.
Merchant signals remain heuristics, not verified seller safety. Unscored candidates
are not promoted into recommendation cards.

**Frozen mode** uses synthetic fixed black-jeans listings/evidence inspired by
`outputs/quickshop_output.txt`, including an untrusted eBay seller. It still uses
the live ASU model and requires `API_KEY`, but makes no SerpAPI/Firecrawl calls.
Demo links are placeholders, not purchasable offers. Other searches still receive
the same demo products. Mode changes and **New conversation** clear the browser's
conversation; they are disabled while work is active. Answer pending questions
within five minutes. Closing the browser does not cancel an in-flight API request.

The sidebar page-read counter resets per shopping turn and counts evidence tool
calls (including cache hits), not provider billing credits. Activity refreshes every
half second as tools start and finish. Search/model spending is not capped by this counter.

Offline UI tests: install `pip install -e '.[dev,ui]'`, then run
`pytest tests/test_web.py`. No paid API calls are required by these tests.
### Evaluation (results tables)

Compare QuickShop with the three baselines on the benchmark queries in `eval/benchmark.py`.

```bash
# 1. Run every system on every query, live, once. Results go to eval/results/eval_<date>.json
python -m eval.runner

# Only some systems, some queries, or one category:
python -m eval.runner --systems quickshop b1 --queries q1 q6
python -m eval.runner --category trust
python -m eval.runner --list            # show all benchmark queries

# 2. Run QuickShop again on the same saved data, to check the results repeat (no API calls)
python -m eval.runner --systems quickshop --frozen

# 3. Make the results table from the newest results file (or name the files you want)
python -m eval.metrics
python -m eval.metrics eval/results/eval_20261122_140000.json
```

`eval.metrics` prints two tables and saves them as `eval/results/metrics_<results file>.md`:

- **Summary:** one column per system. Risky sellers in the top 3, sellers blocked by the
  legitimacy gate, fabric verified from the product page, picks within budget, items
  recommended, tool calls, page reads, Firecrawl credits and seconds per query.
- **Per query:** one row per query and system, for checking the numbers by hand.

Good to know:

- QuickShop's numbers come from its real tool results, which the runner saves. Results files
  made before this was added have no tool log, so run the evaluation again.
- B0 and B1 numbers are read from their output text. B2 describes sellers in words, so its
  risky-seller column says "check by hand".
- "Fabric verified" only counts fabric read from the product page. The baselines never read
  pages, so theirs is always 0.
- Run each query live only once. A second live run replaces the saved searches, and the
  results will no longer match.

### Scoring (the key design decision)

The LLM **extracts** evidence into a schema but does **not** compute the scores : scoring is
deterministic Python over that evidence, so results are reproducible and auditable.

- **Per-axis scores (1–5):** price · quality (natural-fiber percentage) · legitimacy.
- **Legitimacy gate:** any candidate below the trust threshold is ineligible regardless of price
  or quality, and is shown separately with a warning. *A good price cannot offset a bad seller.*
- **Weighted geometric mean:** ranks the eligible candidates, penalizing a weak axis harder than
  a plain average would.

This replaces the baseline's arithmetic averaging, under which a cheap, nice-looking item from an
untrustworthy seller could still reach the shortlist.

### Memory

- **Session State** : clarified query, candidates, evidence, and scores across turns, so a
  follow-up like "anything cheaper?" re-ranks the existing pool instead of restarting.
- **Evidence Cache** : validated records keyed by URL with a freshness TTL. Replaces the manual
  `products.json` of the baseline and makes evaluation reproducible.

### Typed tools

All tools return schema-validated results and can report an explicit `unavailable` state instead
of guessing.

| Tool | Returns | Source |
|------|---------|--------|
| `search_listings` | candidate listings | SerpAPI |
| `fetch_product_evidence` | evidence record (composition, origin, policy, reviews) | Firecrawl |
| `check_merchant` | merchant signals (domain age, reviews, allowlist) | SerpAPI, public records |
| `score_product` | per-axis scores | deterministic Python |
| `ask_user` | clarification answers | user |

### External services

- **SerpAPI** : Google Shopping endpoint for discovery.
- **Firecrawl** : schema-constrained JSON extracted from a product page for evidence.

## Product evidence (`fetch_product_evidence`)

Given a product URL, `quickshop/evidence/` returns one validated `EvidenceRecord`. It does no search,
no merchant checks and no 1 to 5 scoring: it only reads a page and reports what it found.

```
URL -> canonicalize -> cache (per-field TTL) -> Firecrawl (JSON extraction + markdown)
    -> deterministic fabric parser -> EvidenceRecord -> cache -> dict
```

| File | Job |
|------|-----|
| `schema.py` | `EvidenceRecord` and its parts. Unknown is `None`, never 0. Percentages 0 to 100, currency is a code. |
| `firecrawl_client.py` | The only file that talks to Firecrawl. Never raises; failures become `status="unavailable"` with a reason. Exposes a calls/credits counter. |
| `fabric.py` + `fiber_config.py` | Pure-Python composition parser. Fiber names, categories and part labels live in `fiber_config.py` as data. |
| `cache.py` | SQLite cache keyed by canonical URL. `canonicalize_url()` lives here. |
| `service.py` | The pipeline (`EvidenceService`). `build_record()` is pure and testable. |
| `tool.py` | The Strands `@tool` the agent sees. Always returns a dict that validates against the schema. |

**The model extracts, Python parses.** Firecrawl copies the composition text verbatim. Python turns it
into fibers and percentages and computes `natural_fiber_pct` for the **main fabric only** (shell/body,
or the only part given). Lining, trim and filling are kept but never counted. If the extracted text
is not on the page, it is discarded rather than trusted.

**Status:** `ok` means composition was read unambiguously and a price was found. `partial` means
something is missing or ambiguous (see `error_reason` and `parse_notes`). `unavailable` means the page
could not be read. `composition_confidence` is `explicit`, `ambiguous` (e.g. percentages do not total
100, "approx.", ranges, several unlabeled fabrics; never rescaled) or `missing`.

**Config flags**

| Flag | Where | Default |
|------|-------|---------|
| `COUNT_REGENERATED_AS_NATURAL` (viscose/rayon, modal, lyocell, cupro...) | `fiber_config.py` | `False`. Always reported separately as `regenerated_fiber_pct`. |
| `SUM_TOLERANCE` for "totals about 100" | `fiber_config.py` | `1.0` |
| `FIELD_GROUPS`, `TTLS`, `NEGATIVE_TTL` | `cache.py` | composition/origin/brand 30 days, reviews 7 days, price/stock 6 hours, failures 15 minutes |
| `FIRECRAWL_API_KEY` | `.env` | empty. Without it the tool returns `unavailable`, it does not crash. |
| `QUICKSHOP_EVIDENCE_CACHE` | `.env` | `.cache/evidence.sqlite3` |
| `QUICKSHOP_EVIDENCE_REPLAY=1` | `.env` | off. Serve only from the cache, never call Firecrawl (reproducible evaluation). |
| `QUICKSHOP_SEARCH_SNAPSHOT` | `.env` | `.cache/search_snapshot.json`. Where saved searches are kept. |
| `QUICKSHOP_SEARCH_REPLAY=1` | `.env` | off. Use only saved searches, never call SerpAPI. `--frozen` turns this on, along with `QUICKSHOP_EVIDENCE_REPLAY`. |

**Cost.** A fresh page read is about 5 Firecrawl credits (1 + 4 for JSON extraction). Cached reads are
free. For the budget hook, `quickshop.evidence.tool.get_usage()` returns Firecrawl calls and credits
plus cache hits and misses. The cache can be frozen with `EvidenceCache.export_json()`.

**Tests:** `pytest` runs everything offline from saved page fixtures in `tests/evidence/fixtures/`.
The one live test is skipped unless you run
`FIRECRAWL_API_KEY=... QUICKSHOP_LIVE_URL=<product url> pytest --run-live`.


## Team and Contributions

Repository: https://github.com/harpreet16/quickshop-shoppilot

Contributions are judged on substance, quality and ownership, not commit counts. Each member documents
their own work in the **Individual contributions** table below, with links to commits, pull requests,
files or other artifacts. Work that is not visible in commits (data preparation, evaluation runs,
writing, pair programming) is listed too, with a link to where it can be checked.

### Group contributions

What the team built together. Owners are filled in by each member, not assumed here.

| Component | What it does | Key artifacts | Owner(s) |
|-----------|--------------|---------------|----------|
| Orchestrating agent and prompts | Strands harness agent, clarify-first instructions, budget and known-constraint guards | [`quickshop/agent/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/quickshop/agent) | _TBD: team to fill_ |
| Search tool | SerpAPI Google Shopping discovery, candidate scoring, real retailer URLs, search snapshots | [`quickshop/tools/search.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/search.py) | _TBD: team to fill_ |
| Merchant check and scoring | Brand/domain allowlist signals, deterministic 1 to 5 scoring, legitimacy gate, weighted geometric mean | [`quickshop/tools/merchant.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/merchant.py), [`scoring.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/scoring.py) | _TBD: team to fill_ |
| Product evidence pipeline | Firecrawl page reads, deterministic fabric parser, SQLite cache, validated `EvidenceRecord` | [`quickshop/evidence/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/quickshop/evidence) | Rashi Sharma, plus _TBD_ |
| FastAPI backend | SSE streaming `/chat`, `/chat/answer` for `ask_user`, `/health`, structured product results | [`backend/api/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/backend/api) | _TBD: team to fill_ |
| Frontend | Next.js dashboard: chat, product cards, score meters, flagged list, question card | [`ui/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/ui) | Rashi Sharma (product cards and images), plus _TBD_ |
| Baselines B0, B1, B2 | Three comparison systems for the evaluation | [`baselines/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/baselines) | _TBD: team to fill_ |
| Evaluation | Benchmark and Dataset 2 queries, runner, metrics, analysis and eligibility audit | [`eval/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/eval) | _TBD: team to fill_ |
| Tests | Offline test suite and saved page fixtures | [`tests/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/tests) | Rashi Sharma (`tests/evidence/`), plus _TBD_ |

### Individual contributions

One row per team member. If you are not Rashi, replace the placeholder text in your row. Use the same
format: name, GitHub username, specific contributions, and links to evidence.

| Student | GitHub username | Specific contributions | Supporting evidence |
|---------|-----------------|------------------------|---------------------|
| Rashi Sharma | [rashi-24](https://github.com/rashi-24) | **1. Firecrawl: reading product pages.** Our assistant needs to know what a garment is actually made of, and that detail is buried in different places on every store's website. I built the part that visits a product page through Firecrawl and turns it into a clean summary: price, fabric, what share of the fabric is natural fibre, the photo, and the return policy. The fabric percentages are worked out by our own code, not by the AI model, so the same page always gives the same answer. Along the way I made it save pages it has already read (so we don't pay for them twice), fixed pages whose text came through garbled, and made sure that when a page doesn't say something, we record it as unknown instead of guessing. I tested all of this against 21 saved product pages, including real Gap and Levi's pages.<br><br>**2. Product images.** Shoppers trust what they can see, so I made each recommendation show its product photo. I pulled the photo from the product page, passed it through to the website, and designed the product card that displays it, including a small tilt effect when you hover over it.<br><br>**3. Reducing the number of tool calls.** When we looked at the evaluation results, the assistant was making about 33 tool calls per question, and nearly half of those were repeated searches. Many searches were failing because the search service was being overloaded, and the assistant kept rewording and retrying. I went through the saved results to find where the calls were going, then rewrote the assistant's search instructions so it asks all of its questions first, searches once with a complete query, and does not retry after an error. This should cut wasted calls and search costs.<br><br>**4. Chat memory and End chat.** When you asked a follow-up such as "now show me under $50", the results came back with missing product names because the app forgot what it had found earlier. I fixed this by saving each chat's search results and photos, so follow-up answers show complete product cards. I also added an End chat button that deletes the chat and returns to the homepage, made a refresh keep the conversation, and set chats to clear themselves after two hours of inactivity.<br><br>**5. README.** I wrote the documentation for the page-reading part of the project (how it works, what it costs, how to test it), updated the setup guide, and put together this contributions section and described the new chat features.<br><br>_Other work not visible in commits (add here if any): data preparation, evaluation runs, report or poster writing._ | **1. Firecrawl:** PR [#1](https://github.com/harpreet16/quickshop-shoppilot/pull/1) / commit [`2cb73c6`](https://github.com/harpreet16/quickshop-shoppilot/commit/2cb73c642f59ae6d064ea5d0d186e4e5ff6b30e6) (44 files, +2,723 lines); PR [#6](https://github.com/harpreet16/quickshop-shoppilot/pull/6) / commit [`46679ef`](https://github.com/harpreet16/quickshop-shoppilot/commit/46679ef937f2030b6553cabf6f0d57930545c9c4) (encoding repair, fixtures); files [`quickshop/evidence/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/quickshop/evidence), [`tests/evidence/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/tests/evidence)<br><br>**2. Product images:** PR [#9](https://github.com/harpreet16/quickshop-shoppilot/pull/9) / commit [`1729705`](https://github.com/harpreet16/quickshop-shoppilot/commit/1729705b9e0a97767881691d01d031ed26b68573); files [`ProductCard.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/ProductCard.tsx), [`ProductImage.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/ProductImage.tsx), [`useTilt.ts`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/hooks/useTilt.ts)<br><br>**3. Tool-call optimization:** PR [#18](https://github.com/harpreet16/quickshop-shoppilot/pull/18) / commit [`82651ee`](https://github.com/harpreet16/quickshop-shoppilot/commit/82651eee115b4c2bbb91906196e87b18f8fec379); file [`prompts.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/prompts.py); analysis data [`eval/results/eval_20261122_190556.json`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/eval_20261122_190556.json)<br><br>**4. Chat memory and End chat:** PR [#21](https://github.com/harpreet16/quickshop-shoppilot/pull/21) / commit [`45bacba`](https://github.com/harpreet16/quickshop-shoppilot/commit/45bacbab1d56549c2400d525d15e44b7a3b4826c); files [`session_store.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/backend/api/session_store.py), [`chatStorage.ts`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/lib/chatStorage.ts), [`Header.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/Header.tsx)<br><br>**5. README:** commit [`2cb73c6`](https://github.com/harpreet16/quickshop-shoppilot/commit/2cb73c642f59ae6d064ea5d0d186e4e5ff6b30e6) (evidence section, setup doc); [`README.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/README.md) |
| Harsh Tita | [iamharshtita](https://github.com/iamharshtita) | _Placeholder: Harsh to add components, experiments or other completed work._ | _Placeholder: links to commits, pull requests, issues, files or other artifacts._ |
| Harpreet Kaur Brar | [harpreet16](https://github.com/harpreet16) | _Placeholder: Harpreet to add components, experiments or other completed work._ | _Placeholder: links to commits, pull requests, issues, files or other artifacts._ |
| Kaustav Chanda | [Kaustav97](https://github.com/Kaustav97) | _Placeholder: Kaustav to add components, experiments or other completed work._ | _Placeholder: links to commits, pull requests, issues, files or other artifacts._ |
| Sreeram (full name to be added) | [sreeram2001](https://github.com/sreeram2001) | _Placeholder: Sreeram to add components, experiments or other completed work._ | _Placeholder: links to commits, pull requests, issues, files or other artifacts._ |

> To find your own evidence: `git log --author="<your name>" --no-merges --format='%h %s'` lists your commits,
> and `gh pr list --author <username> --state all` lists your pull requests.
