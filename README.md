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

QuickShop is built as a single **orchestrating agent** (Strands harness; Gemini when `GEMINI_API_KEY`
is set, otherwise `gpt-oss-120b` via the ASU Research Computing gateway) with a small set of typed tools and deterministic scoring. The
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
| **4. Evidence Extraction** | The agent checks each seller with `check_merchant` (cheap), then reads at most 5 product pages with `fetch_product_evidence` (costly). The credit-budget intervention denies a sixth page read. |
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

### Dashboard (Next.js + FastAPI)

```bash
# Terminal 1: backend API on http://localhost:8000 (reads keys from .env)
source .venv/bin/activate
pip install -e . fastapi uvicorn
uvicorn backend.api.main:app --port 8000

# Terminal 2: dashboard on http://localhost:3000
cd ui
npm install
npm run dev
```

Open http://localhost:3000. `GET http://localhost:8000/health` shows which model is active and whether
each key is set.

**API keys.** Put them in `.env` (copied from `.env.example`), then restart the backend: it reads `.env`
only at start-up. If the dashboard shows **Degraded**, a key is missing:

| Dashboard says missing | Key in `.env` | Where to get it |
|------------------------|---------------|-----------------|
| Product search | `SERPAPI_KEY` | [serpapi.com](https://serpapi.com) |
| Page reader | `FIRECRAWL_API_KEY` | [firecrawl.dev](https://firecrawl.dev) |
| AI model | `GEMINI_API_KEY` (Gemini) **or** `API_KEY` (ASU gateway, may need the ASU VPN) | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) or ASU Research Computing |

### Evaluation (results tables)

Compare QuickShop with the three baselines on the benchmark queries in `eval/benchmark.py`.

```bash
# 1. Run every system on every query, live, once. Results go to eval/results/eval_<date>.json
python -m eval.runner

# Only some systems, some queries, or one category:
python -m eval.runner --systems quickshop b1 --queries q1 q6
python -m eval.runner --category trust
python -m eval.runner --list            # show all benchmark queries

# Dataset 2 (20 Reddit-sourced queries in eval/dataset2.py). --resume continues the newest results file.
python -m eval.runner --dataset 2
python -m eval.runner --dataset 2 --resume
python -m eval.runner --dataset 2 --from-id d2q7

# 2. Run QuickShop again on the same saved data, to check the results repeat (no API calls)
python -m eval.runner --systems quickshop --frozen

# 3. Make the results table from the newest results file (or name the files you want)
python -m eval.metrics
python -m eval.metrics eval/results/eval_20261122_190556.json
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

### Datasets, baselines and results

| Dataset | Size | File | Saved run |
|---------|------|------|-----------|
| Pilot | 1 query (black straight-leg jeans, size 32, under $80) | `outputs/` | `outputs/*_output.txt` |
| Dataset 1: benchmark | 12 queries (basic 3, quality 2, trust 2, edge 3, abstain 2) | `eval/benchmark.py` | _not yet saved in `eval/results/`_ |
| Dataset 2: Reddit-sourced | 20 queries (basic 4, quality 5, trust 4, edge 4, abstain 3) | `eval/dataset2.py` | `eval/results/eval_20261122_190556.json` (QuickShop, B0, B1) and `eval_20261123_061857.json` (B2) |

| System | What it is |
|--------|------------|
| **QuickShop** | The agent: search, seller check, page reads (max 5), deterministic scoring with a legitimacy gate |
| **B0** | Fixed catalog (`baselines/b0/products.json`) + one LLM call that ranks it |
| **B1** | One SerpAPI search + one LLM call that ranks the results, no page reads |
| **B2** | One Gemini call with Google Search grounding |

**Dataset 2 headline results** (from [`analysis_eval_20261122_190556.md`](eval/results/analysis_eval_20261122_190556.md)):

| Metric | QuickShop | B0 | B1 | B2 |
|--------|----------:|---:|---:|---:|
| Runs completed | 20/20 | 15/20 | 14/20 | 20/20 |
| Recommendations, all ranks | 48 | 3 | 42 | 57 |
| Not a product page | 4/48 | — | 40/42 | 53/57 |
| No exact price from the page or listing | 15/48 | — | 42/42 | 57/57 |
| Top-3 picks below the legitimacy threshold | 0/41 | — | — | — |
| Median seconds per query | 377.9 | 23.5 | 40.7 | 6.1 |

QuickShop also abstained on 2 of the 3 abstain queries, blocked 15 candidates at the legitimacy gate,
and made 668 tool calls (33.4 per query) using 1,090 Firecrawl credits. Known failures, such as
recommendations made after every search failed (d2q3, d2q5, d2q6), are analysed in the same file.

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
| `check_merchant` | merchant signals (known brand, domain, return policy) | built-in allowlist of brands and retailer domains (heuristic, no external lookup) |
| `score_product` | per-axis scores | deterministic Python |
| `ask_user` | clarification answers | user |

### External services

- **SerpAPI** : Google Shopping endpoint for discovery, plus the product endpoint for real retailer URLs
  (about 11 calls per `search_listings` call). Key: `SERPAPI_KEY`.
- **Firecrawl** : schema-constrained JSON extracted from a product page for evidence (about 5 credits per
  fresh page). Key: `FIRECRAWL_API_KEY`.
- **Models** : `quickshop/config.py` uses Gemini (`models/gemini-3.5-flash`) when `GEMINI_API_KEY` is set,
  otherwise `gpt-oss-120b` through the ASU Research Computing gateway (`API_KEY`). B0 and B1 use the ASU
  model. B2 uses Gemini with Google Search grounding.
- **External code** : [Strands Agents](https://strandsagents.com) and its harness (agent loop, interventions,
  hooks, sessions), FastAPI, Next.js, Chakra UI, Framer Motion, Streamlit, httpx, Pydantic.

### Final version

Final branch: `main`. Final commit: the commit tagged [`release-v1.0`](https://github.com/harpreet16/quickshop-shoppilot/tree/release-v1.0).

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

### Contributions

| Student | GitHub username | Specific contributions | Supporting evidence |
|---------|-----------------|------------------------|---------------------|
| Rashi Sharma | [rashi-24](https://github.com/rashi-24) | **1. Product evidence fetch (Firecrawl).** Built the `fetch_product_evidence` tool that reads a product page and returns one validated record: price, fabric, natural-fibre share of the main fabric, photo, return policy and ratings, with a confidence label (explicit, ambiguous or missing). Firecrawl copies the fabric text, and our own Python turns it into fibre percentages, so the same page always gives the same result. Text that isn't on the page is discarded, and missing details are recorded as unknown, never guessed. When a page names fibres without percentages, the record keeps them as a hint. Added a cache so no page is paid for twice, a replay mode for repeatable evaluation, repair of garbled page text, and more reliable page reads (limits simultaneous reads and waits longer after rate-limit errors). Wired the tool into the agent and set up configuration and secrets handling. Wrote a full offline test suite with 24 saved pages, including live Gap and Levi's pages.<br><br>**2. Product images (UI).** Took the product photo from the page and passed it through to the dashboard. Updated the UI product card to show each photo, with a hover tilt effect, and fall back to the search result's thumbnail when no page was read. Built the image display and tilt as new UI components.<br><br>**3. Reducing SerpAPI tool calls.** Analysed the saved evaluation: about 33 tool calls per query, 43% of them `search_listings`. Each search can cost up to 11 SerpAPI calls, and 60 of 289 searches failed, mostly on rate limits. The agent then reworded and retried. Rewrote the agent's search rules to ask all questions first, search once with the full request, and never retry after an error. These rules are not yet re-measured.<br><br>**4. Chat session and memory.** Added session-based memory to the chat, so each conversation keeps its own saved context. When you ask a follow-up, the earlier search results are remembered and the answer still shows the full product names and details. Added an End chat button that deletes the session, a session that survives a page refresh, and automatic cleanup after 2 hours of inactivity.<br><br>**5. UI design with Sreeram.** Pair-programmed with Sreeram on the dashboard's look and feel: the design and styling of the interface, to make it clean and easy to use.<br><br>**6. README.** Page-reading documentation, setup guide, contributions section, and the description of the chat session feature.<br><br>**7. Work outside commits.** Worked on Milestone 1. | **1. Firecrawl:** PR [#1](https://github.com/harpreet16/quickshop-shoppilot/pull/1) / commit [`2cb73c6`](https://github.com/harpreet16/quickshop-shoppilot/commit/2cb73c642f59ae6d064ea5d0d186e4e5ff6b30e6) (44 files, +2,723 lines); PR [#6](https://github.com/harpreet16/quickshop-shoppilot/pull/6) / commit [`46679ef`](https://github.com/harpreet16/quickshop-shoppilot/commit/46679ef937f2030b6553cabf6f0d57930545c9c4) (encoding repair, fibre hints, fixtures); PR [#9](https://github.com/harpreet16/quickshop-shoppilot/pull/9) / commit [`1729705`](https://github.com/harpreet16/quickshop-shoppilot/commit/1729705b9e0a97767881691d01d031ed26b68573) (more reliable page reads, [`firecrawl_client.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/evidence/firecrawl_client.py)); files [`quickshop/evidence/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/quickshop/evidence), [`tests/evidence/`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/tests/evidence)<br><br>**2. Product images:** PR [#9](https://github.com/harpreet16/quickshop-shoppilot/pull/9) / commit [`1729705`](https://github.com/harpreet16/quickshop-shoppilot/commit/1729705b9e0a97767881691d01d031ed26b68573); files [`ProductCard.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/ProductCard.tsx), [`ProductImage.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/ProductImage.tsx), [`useTilt.ts`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/hooks/useTilt.ts), [`search.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/search.py)<br><br>**3. SerpAPI tool calls:** PR [#18](https://github.com/harpreet16/quickshop-shoppilot/pull/18) / commit [`82651ee`](https://github.com/harpreet16/quickshop-shoppilot/commit/82651eee115b4c2bbb91906196e87b18f8fec379); file [`prompts.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/prompts.py); analysis data [`eval/results/eval_20261122_190556.json`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/eval_20261122_190556.json)<br><br>**4. Chat session and memory:** PR [#21](https://github.com/harpreet16/quickshop-shoppilot/pull/21) / commit [`45bacba`](https://github.com/harpreet16/quickshop-shoppilot/commit/45bacbab1d56549c2400d525d15e44b7a3b4826c); files [`session_store.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/backend/api/session_store.py), [`chatStorage.ts`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/lib/chatStorage.ts), [`Header.tsx`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/ui/src/components/Header.tsx)<br><br>**5. UI design:** pair-programmed with Sreeram, so the commits are under his account (see his row)<br><br>**6. README:** commit [`2cb73c6`](https://github.com/harpreet16/quickshop-shoppilot/commit/2cb73c642f59ae6d064ea5d0d186e4e5ff6b30e6) (evidence section, setup doc); PRs [#19](https://github.com/harpreet16/quickshop-shoppilot/pull/19), [#20](https://github.com/harpreet16/quickshop-shoppilot/pull/20), [#22](https://github.com/harpreet16/quickshop-shoppilot/pull/22) (contributions section, chat session description); [`README.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/README.md)<br><br>**7. Milestone 1:** work outside commits |
| Harsh Tita | [iamharshtita](https://github.com/iamharshtita) | **1. Pilot outputs.** QuickShop and the three baselines run on the pilot jeans query; the first side-by-side results and the poster's end-to-end example.<br><br>**2. FastAPI backend.** `/chat` streams each tool call to the dashboard live; `/health` reports keys and model. Fixed "Unnamed listing" product cards by tracing two separate root causes: (1) listing URLs with tracking parameters (`?wmlspartner=...`) did not match the clean URL the agent passes to `score_product` — fixed by normalising the URL key; (2) `_result_json` parsed each Strands content block individually, so large `search_listings` responses split across blocks silently returned `None` and no listings were ever stored — fixed by concatenating all blocks before parsing.<br><br>**3. Real store links.** Discovered `search_listings` was returning `google.com/search?ibp=oshop` internal URLs — not scrapeable by Firecrawl. Traced the fix to the `serpapi_product_api` endpoint and found a second bug: `httpx params=` does not merge into the existing query string on that endpoint, requiring the API key to be appended directly. Verified with a live end-to-end test (Walmart URL → Firecrawl → `100% cotton`, `status: ok`). Original code made up to 41 SerpAPI calls per search; designed a five-signal candidate scoring function (`multiple_sources` bonus, rating × log(reviews+1), known merchant, Google position, price plausibility) to select the top 10 candidates and reduce to ~11 calls without losing result quality. Seller allowlist updated with real brand domains returned by the fix.<br><br>**4. Dataset 2.** Reddit's direct API and HTML scraping were both blocked (HTTP 403); used the Arctic Shift archive API (`arctic-shift.photon-reddit.com`) to retrieve 74 real posts from r/malefashionadvice and r/femalefashionadvice. Filtered megathreads and non-shopping posts, curated to 25 with PII removed, then trimmed to 20 by removing footwear queries, duplicate categories (two scarves), and all-synthetic edge cases. `--dataset` option added to the eval runner.<br><br>**5. Crash-safe runner.** Saves results after every query so a crash only loses the query in progress; `--resume` and `--from-id` continue a stopped run from the last saved point. Agent questions answered automatically during evaluation to prevent stdin blocking. Also suppressed three Strands SDK warnings that printed on every query and made eval output unreadable, and added `context_window_limit` to both Gemini and OpenAI model configs to remove a fourth.<br><br>**6. First Dataset 2 results.** Partial run, 5 of 20 queries. | **1. Pilot outputs:** PR [#2](https://github.com/harpreet16/quickshop-shoppilot/pull/2) / [`ca363eb`](https://github.com/harpreet16/quickshop-shoppilot/commit/ca363eb53634244253939bfa63204d51fe1a20e2); [`outputs`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/outputs)<br><br>**2. Backend:** PR [#7](https://github.com/harpreet16/quickshop-shoppilot/pull/7) / [`6b63195`](https://github.com/harpreet16/quickshop-shoppilot/commit/6b63195307574a419dbb5c510e3d2c0898657178) (8 files, +286 lines); fixes PR [#16](https://github.com/harpreet16/quickshop-shoppilot/pull/16) / [`c6f1299`](https://github.com/harpreet16/quickshop-shoppilot/commit/c6f129996166b4011940aaded9075f853209fc84), PR [#17](https://github.com/harpreet16/quickshop-shoppilot/pull/17) / [`19d347d`](https://github.com/harpreet16/quickshop-shoppilot/commit/19d347de6dd799dafb06cfda1184c56e84cd5831); [`api`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/backend/api)<br><br>**3. Real store links:** PR [#10](https://github.com/harpreet16/quickshop-shoppilot/pull/10) / [`56fba71`](https://github.com/harpreet16/quickshop-shoppilot/commit/56fba71cb6e6c52b83ac4916845d84049ae7dc86), PR [#11](https://github.com/harpreet16/quickshop-shoppilot/pull/11) / [`0ddbe24`](https://github.com/harpreet16/quickshop-shoppilot/commit/0ddbe2423d785f5345d33bdc0bc93daef7ed4c10), [`3cfcde1`](https://github.com/harpreet16/quickshop-shoppilot/commit/3cfcde1dc6c8be69cade3b5a38d771745d27abba) (allowlist); [`search.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/search.py), [`merchant.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/merchant.py)<br><br>**4. Dataset 2:** [`c3ecfed`](https://github.com/harpreet16/quickshop-shoppilot/commit/c3ecfed95d785ea13137c9e391f6c70a34583fd5), PR [#13](https://github.com/harpreet16/quickshop-shoppilot/pull/13) / [`831f65a`](https://github.com/harpreet16/quickshop-shoppilot/commit/831f65adc525d3b51ce29f5a23f81e4356034f04); [`dataset2.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/dataset2.py)<br><br>**5. Runner:** PR [#12](https://github.com/harpreet16/quickshop-shoppilot/pull/12) / [`275d666`](https://github.com/harpreet16/quickshop-shoppilot/commit/275d666671480cf3f633a78d1f9066a4dea10311), PR [#14](https://github.com/harpreet16/quickshop-shoppilot/pull/14) / [`be05b94`](https://github.com/harpreet16/quickshop-shoppilot/commit/be05b94f209d4d0b2a2da0323aa7f644c21ae13d); [`runner.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/runner.py)<br><br>**6. First Dataset 2 results:** PR [#15](https://github.com/harpreet16/quickshop-shoppilot/pull/15) / [`88d0e55`](https://github.com/harpreet16/quickshop-shoppilot/commit/88d0e5521acd945a73d08f01a0e6c834d8cf0960) |
| Harpreet Kaur Brar | [harpreet16](https://github.com/harpreet16) | **1. Project foundation.** Package setup, dependencies, setup guide, model settings and the shared data formats every tool returns. Placeholder tools, sample data and the `ask_user` tool, so tools could be built and tested independently.<br><br>**2. The agent.** First working agent on the Strands harness, limited to QuickShop's five tools. Page-read budget: 5 reads, the 6th refused, so the agent must choose which pages are worth paying for. Trace hook records every tool call. Both tested.<br><br>**3. No repeated questions.** Code guard that reads the budget and size from the request and blocks questions asking for them again (the pilot asked "max budget?" for a query that said "under $80").<br><br>**4. Frozen replay.** Every live search is saved; `--frozen` replays saved searches and page results with no SerpAPI or Firecrawl calls, so runs repeat on identical data.<br><br>**5. Evaluation metrics.** `eval/metrics.py` plus a tool recorder that saves every tool input and output. Metrics use real scores, not the written answer: risky sellers in top 3, sellers blocked, fabric checked, picks in budget, calls, cost and time per system. Tested on pilot outputs.<br><br>**6. Outside commits.** Team repository host. Keys and settings for resuming Dataset 2, SerpAPI cost trace (about 11 calls per search), Dataset 2 numbers checked against the analysis. Group 10 poster: problem and agent-loop sections, results table, dashboard screenshots, icons. | **1. Foundation:** [`986def9`](https://github.com/harpreet16/quickshop-shoppilot/commit/986def9225ea4eeec6b15e02d016f01ebfed3620) (setup, [`SETUP.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/docs/SETUP.md)), [`a9188da`](https://github.com/harpreet16/quickshop-shoppilot/commit/a9188da19851a098b0aa3af0847e0691fd7c33e9) ([`config.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/config.py), [`schemas.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/schemas.py)), [`5c33441`](https://github.com/harpreet16/quickshop-shoppilot/commit/5c33441309b18be748e1c8c1c298729b3f5a8bdd) (placeholder tools, sample data, [`user.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/user.py))<br><br>**2. Agent:** [`18bd52f`](https://github.com/harpreet16/quickshop-shoppilot/commit/18bd52ff5dc10d50c5150a98f2a68a973259b97d); [`orchestrator.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/orchestrator.py), [`interventions.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/interventions.py), [`hooks.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/hooks.py), [`test_agent.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_agent.py)<br><br>**3. No repeated questions:** PR [#3](https://github.com/harpreet16/quickshop-shoppilot/pull/3) / [`04c2e28`](https://github.com/harpreet16/quickshop-shoppilot/commit/04c2e286318ef984d49ff9407abb4ddfb41dbcd3); [`interventions.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/agent/interventions.py)<br><br>**4. Frozen replay:** same PR [#3](https://github.com/harpreet16/quickshop-shoppilot/pull/3) (10 files, +383 lines); [`search_snapshot.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/search_snapshot.py), [`test_frozen_and_constraints.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_frozen_and_constraints.py)<br><br>**5. Metrics:** PR [#4](https://github.com/harpreet16/quickshop-shoppilot/pull/4) / [`99b39fd`](https://github.com/harpreet16/quickshop-shoppilot/commit/99b39fd90a3d2a3cea722439b358168728d63094) (+536 lines); [`metrics.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/metrics.py), [`recorder.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/recorder.py), [`test_metrics.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_metrics.py)<br><br>**6. Outside commits:** repository [harpreet16/quickshop-shoppilot](https://github.com/harpreet16/quickshop-shoppilot); numbers checked against [`analysis_eval_20261122_190556.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/analysis_eval_20261122_190556.md) |
| Kaustav Chanda | [Kaustav97](https://github.com/Kaustav97) | **1. Dataset 2 evaluation run.** All four systems on 20 queries (80 runs), with QuickShop's full tool log. Source of every Dataset 2 number on the poster.<br><br>**2. B2 re-run.** First B2 run finished 5 of 20; re-run on all 20 so every system covers the same queries.<br><br>**3. Results analysis and audit.** Four systems compared on completion, recommendations, product links, exact prices, fabric evidence, time and cost. Every recommendation link checked. Failures documented: answers after failed searches (d2q3, d2q5, d2q6), category pages as products, over-strict refusal (d2q19), two metrics-code flaws.<br><br>**4. Streamlit app.** First browser version: chat, live tool-call cards, options table with verdicts, frozen demo mode. About 500 lines of tests.<br><br>**5. README.** Environment setup steps and Streamlit documentation. | **1. Dataset 2 run:** [`d6d6c3a`](https://github.com/harpreet16/quickshop-shoppilot/commit/d6d6c3acfbfa2d6b4a2f1e24085d2affcd0709bc); [`eval_20261122_190556.json`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/eval_20261122_190556.json)<br><br>**2. B2 re-run:** [`900eecb`](https://github.com/harpreet16/quickshop-shoppilot/commit/900eecb91e93d72af1f1f6d4f9a1d8acea884070); [`eval_20261123_061857.json`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/eval_20261123_061857.json)<br><br>**3. Analysis and audit:** [`900eecb`](https://github.com/harpreet16/quickshop-shoppilot/commit/900eecb91e93d72af1f1f6d4f9a1d8acea884070); [`analysis_eval_20261122_190556.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/analysis_eval_20261122_190556.md), [`eligibility_audit_eval_20261122_190556.md`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/results/eligibility_audit_eval_20261122_190556.md)<br><br>**4. Streamlit app:** [`89414f9`](https://github.com/harpreet16/quickshop-shoppilot/commit/89414f94d5ef859e528858806af68d809a0d9725) (11 files, +1,196 lines); [`app.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/app.py), [`ui.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/ui.py), [`web.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/web.py), [`frozen.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/frozen.py), [`test_web.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_web.py)<br><br>**5. README:** [`69f7506`](https://github.com/harpreet16/quickshop-shoppilot/commit/69f75065d0e2e6d8c0832179e910ed9775cc2456), [`89414f9`](https://github.com/harpreet16/quickshop-shoppilot/commit/89414f94d5ef859e528858806af68d809a0d9725) |
| Sreeram Saravana Prasad | [sreeram2001](https://github.com/sreeram2001) | **1. Milestone 1 design and baselines.** Wrote the Milestone 1 architecture and the first README. Built the three baselines QuickShop is compared against: B0 (a model picks from a fixed product catalog), B1 (one SerpAPI search handed to a model) and B2 (one Gemini call with Google Search grounding).<br><br>**2. Agent tools: `search_listings`, `check_merchant`, `score_product`.**<br>• `search_listings` (`search.py`, created it): implemented the SerpAPI integration. It queries SerpAPI's Google Shopping engine and returns typed `Listing` records (title, price, seller, domain, rating, reviews, URL). A missing key, timeout or HTTP error comes back as an explicit `available: false` result instead of an exception, so the agent can see the failure and react to it.<br>• `check_merchant` (`merchant.py`): rates a seller against about 150 known brand names and about 50 trusted retailer domains and returns `MerchantSignals` (known brand, domain age, third-party reviews, return policy). It makes no paid API calls, so the agent can check every seller before spending Firecrawl credits on page reads.<br>• `score_product` (`scoring.py`): deterministic 1 to 5 scores with no model involved. Price comes from fixed brackets (under $30 scores 5, $120 and up scores 1), quality from natural-fiber share (90% or more scores 5, under 30% scores 1), and legitimacy from weighted seller signals. A seller under 3 on legitimacy is marked ineligible however cheap or well made the item is. Eligible items are ranked by a weighted geometric mean (legitimacy 1.5, quality 1.2, price 1.0), so one weak score cannot be hidden by two strong ones. Every score comes with readable evidence lines and a low, medium or high risk level.<br>• Connected the real tools to the agent (`quickshop/tools/__init__.py`), replacing the placeholder stubs so the agent runs on live data. Added 15 tool tests and fixed a price-scoring bug that dropped the evidence text when the price was unknown.<br><br>**3. Evaluation runner and Dataset 1.** `eval/runner.py` runs QuickShop and the baselines on the same benchmark queries and saves the results as JSON; `eval/benchmark.py` holds the 12 Dataset 1 queries; `quickshop/report.py` renders the results.<br><br>**4. Next.js dashboard and API.** Built the Next.js frontend (Chakra UI, Framer Motion): landing page, a live research-progress card driven by the FastAPI Server-Sent Events stream, product cards with score meters and risk tags, a separate "Not recommended" list for risky sellers, and a Markdown renderer for the agent's written summary. On the API side, made the SSE events valid JSON and made the final `done` event carry structured product results, built by a hook that matches each search listing with its scores. Added Gemini as the agent's model in `quickshop/config.py` (used when `GEMINI_API_KEY` is set, with the ASU model as fallback) and made `/health` report which model is active. API tests for health and product results.<br><br>**5. `ask_user` in the web app (web version).** The web `ask_user` in `backend/api/routers/chat.py` sends the question over the open SSE stream and blocks until the shopper replies through a new `POST /chat/answer` endpoint, so the same agent run continues, just like terminal input. It stops waiting after 5 minutes or when the browser disconnects. This also fixed a bug: the old version kept the stream in a thread-local that Strands' tool thread could not see, so questions never reached the browser; it now uses a contextvar. The dashboard shows a "QuickShop asks" card, unlocks the input for the answer and switches the progress card to "Waiting for your answer". The agent prompt now asks for size, gender or department, and fabric preference whenever the request leaves them out. Tested end to end with a fake agent, including the timeout.<br><br>**6. Fixes.** Fabric composition is also read from a page's structured JSON-LD data when the page text lacks it, with tests. Fixed a `NameError` that stopped the agent from starting (`build_agent` was missing its `instructions` parameter). Added `GEMINI_API_KEY` to `.env.example`.<br><br>**7. Milestone 2 report.** Wrote the Milestone 2 report (done outside the repo, so it has no commit). | **1. Design and baselines:** [`b376862`](https://github.com/harpreet16/quickshop-shoppilot/commit/b376862e297ccd40be4994263c7fb5dcd3932737), [`b7cb38b`](https://github.com/harpreet16/quickshop-shoppilot/commit/b7cb38b8c5a8180b0c3b722d2e1adcf6b237ceec); [`baselines`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/baselines)<br><br>**2. Tools:** `search_listings` [`e9e20c5`](https://github.com/harpreet16/quickshop-shoppilot/commit/e9e20c5a002aa6370be850c478afaf2285317f72) (SerpAPI integration); `check_merchant` [`484b6f1`](https://github.com/harpreet16/quickshop-shoppilot/commit/484b6f167fa6c77a1480008ba0f646305bbf3cc3); `score_product` [`3191b05`](https://github.com/harpreet16/quickshop-shoppilot/commit/3191b05aa527d7ece79605e5dfe34a454b209f91); connecting the tools [`4f3db42`](https://github.com/harpreet16/quickshop-shoppilot/commit/4f3db424d802b12c1c2aa1037f7ee0cac7c8fd65); tests and scoring fix [`5136d7d`](https://github.com/harpreet16/quickshop-shoppilot/commit/5136d7dd1cf894552a58e21507ce64a893728445); [`search.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/search.py), [`merchant.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/merchant.py), [`scoring.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/scoring.py), [`__init__.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/tools/__init__.py), [`test_tools.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_tools.py)<br><br>**3. Runner and Dataset 1:** [`6e9bd15`](https://github.com/harpreet16/quickshop-shoppilot/commit/6e9bd15958ed6a9ab22b75eaef11c3f18a06856f); [`runner.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/runner.py), [`benchmark.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/eval/benchmark.py), [`report.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/report.py)<br><br>**4. Dashboard and API:** [`0471c41`](https://github.com/harpreet16/quickshop-shoppilot/commit/0471c41a870ea6ee5a671d9dba366639a731498f), [`5b85ff6`](https://github.com/harpreet16/quickshop-shoppilot/commit/5b85ff67d815138ac6a969f4ab078ae37bfe13e5), [`35f84f7`](https://github.com/harpreet16/quickshop-shoppilot/commit/35f84f75de1c9bb93a01dbd226c27044346bb98b) (SSE, products, Gemini), [`025ddca`](https://github.com/harpreet16/quickshop-shoppilot/commit/025ddcae565090d75720b7871ed37f96f2f64d4b), [`714fccb`](https://github.com/harpreet16/quickshop-shoppilot/commit/714fccb3ee066ebb736c6d438381930899048b11); [`ui`](https://github.com/harpreet16/quickshop-shoppilot/tree/main/ui), [`hooks.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/backend/api/hooks.py), [`config.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/quickshop/config.py), [`test_api_products.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_api_products.py)<br><br>**5. `ask_user` web version:** [`43df880`](https://github.com/harpreet16/quickshop-shoppilot/commit/43df880c05702314a9b8a9bdf4d6d477257a8541) (backend), [`9811134`](https://github.com/harpreet16/quickshop-shoppilot/commit/98111348c03b218f974155d9bfec316771812e69) (tests), [`c91bb72`](https://github.com/harpreet16/quickshop-shoppilot/commit/c91bb7283695bc56eb2c886fd6a9bbbfac81b80e) (UI), [`7202f31`](https://github.com/harpreet16/quickshop-shoppilot/commit/7202f31faf678150466cb6c8093561d71e1e1103) (prompt); [`chat.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/backend/api/routers/chat.py), [`test_api_ask_user.py`](https://github.com/harpreet16/quickshop-shoppilot/blob/main/tests/test_api_ask_user.py)<br><br>**6. Fixes:** [`f696ff5`](https://github.com/harpreet16/quickshop-shoppilot/commit/f696ff59091799a93345cd7a57ef6c5dc9655a06), [`c87db6a`](https://github.com/harpreet16/quickshop-shoppilot/commit/c87db6ad454823632660c765fefabd02112bdf03), [`8b7bd51`](https://github.com/harpreet16/quickshop-shoppilot/commit/8b7bd5146a4a7253d2de8799355745bf990ac61f)<br><br>**7. Milestone 2 report:** submitted outside the repo |
