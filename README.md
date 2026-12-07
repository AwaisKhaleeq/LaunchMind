# LaunchMind: Multi-Agent AI Startup Launcher

LaunchMind takes a one-line startup idea and launches it with a team of AI agents. A CEO agent splits the idea into tasks and hands them out. The other agents write a product spec, build a landing page, open a GitHub pull request, post to Slack and send an outreach email. A QA agent checks the result for quality and ethics, and anything that fails goes back for revision.

The example product is **ConvoSol AI Sales OS**, an AI sales assistant that finds B2B leads, researches their websites and writes personalised cold emails. The same codebase also runs a sales dashboard with leads, a pipeline, an inbox and follow-ups.

**Contents:** [Results](#results-at-a-glance) · [Models](#models) · [How a run works](#how-a-run-works) · [Quality and safety](#quality-and-safety-checks) · [Evaluation](#evaluation) · [Setup](#setup) · [Web UI](#web-ui) · [Layout](#repository-layout) · [Limitations](#limitations)

---

## Results at a glance

From `ai-sales-system/evaluation_results.json`: 5 startup ideas, run on 2026-04-22.

| Metric | Value |
|---|---|
| Test cases | 5 |
| Runs where QA gave a pass | 5 / 5 (100%) |
| Runs that opened a GitHub PR | 5 / 5 |
| Average time for one full launch | **11.88 s** |
| Fastest / slowest launch | 11.14 s / 13.76 s |
| Total time for all 5 | 69.43 s |
| Ethics score (QA agent, 1–10) | 9 on every run |

Read these numbers with the notes in [Evaluation](#evaluation). There is no ground-truth accuracy metric yet: "pass" means the system's own QA agent approved the output.

---

## Models

All model calls go through one router, `agents/ai_router.py`. When a provider fails, the router moves on to the next one in the chain.

| Provider | Model | Role | Timeout |
|---|---|---|---|
| OpenRouter | `meta-llama/llama-3.3-70b-instruct` | **Primary** (`PRIMARY_AI = "openrouter"` in `config.py`) | 40 s |
| Google Gemini | `gemini-1.5-flash` → `gemini-2.0-flash` → `gemini-pro` | First fallback; tries each model in turn and waits 5 s after a rate limit | 30 s |
| xAI Grok | `grok-3-mini` | Second fallback | 30 s |
| Mock | Rule-based canned answers | Demo mode (`--demo` / `USE_MOCK_AI=1`); no network | — |

Generation settings:

| Setting | Value |
|---|---|
| Temperature, free text (landing page, reviews) | 0.7 |
| Temperature, JSON calls (`ai_json`) | 0.3 |
| Max output tokens | 2048 |
| Landing page HTML sent to the QA reviewer | first 15,000 characters |
| Unreadable JSON answer | asked once more, then the run stops with an error. It never falls back to sample text, so another product's content can't end up in a real launch. |

To change the primary provider, edit `PRIMARY_AI` in `ai-sales-system/config.py`. A single call can also pass `prefer="gemini"` or `prefer="grok"`.

---

## How a run works

```
 idea ─► CEO: break into tasks ─► Product: spec ─► CEO: review spec ──fail──► Product: revise (once)
                                                        │ pass
                                                        ▼
                              Engineer: landing page + PR        Marketing: tagline, email, Slack copy
                                                        │
                                                        ▼
                                   QA: rule checks + AI review ──fail──► Engineer / Marketing revise
                                                        │                        │
                                                        │◄──── QA reviews again ─┘
                                                        ▼
                                      CEO: final summary to Slack
```

The agents never call each other directly. They exchange structured JSON messages (`task`, `result`, `revision_request`) over an **SQLite message bus** (`agents/message_bus.py`). Each message records who sent it, who it is for and which message it answers. Agents share facts such as the spec and the PR URL through a **shared memory scratchpad** (`agents/memory.py`).

**AI calls per launch:**

| Step | Calls |
|---|---|
| CEO breaks the idea into tasks | 1 |
| Product spec | 1 (2 if the first answer is unreadable) |
| CEO reviews the spec | 1, plus 1 for a revision |
| Engineer landing page | 1, plus 1 for a revision |
| Marketing copy | 1 (2 if unreadable), plus 1 for a revision |
| QA review | 1, plus 1 after revisions |
| **Total** | **6 when everything passes first time, about 12–13 in the worst case** |

This is why one launch takes about 12 s: it is mostly the time spent waiting for the model to answer.

### Agents (`ai-sales-system/agents/`)

| File | Role |
|---|---|
| `ceo_agent.py` | Orchestrator: splits the idea into tasks, reviews output, runs the revision loops, posts the final summary |
| `product_agent.py` | Product spec: value proposition, personas, features, user stories |
| `github_engineer_agent.py` | Landing page HTML, GitHub issue, branch, commit and pull request |
| `slack_marketing_agent.py` | Tagline, outreach email (Gmail SMTP), Slack Block Kit posts |
| `qa_agent.py` | Rule-based checks, AI review, ethics score, PR review comment |
| `research_agent.py`, `scraper_agent.py` | Lead research and website scraping (sales system) |
| `email_agent.py`, `whatsapp_agent.py` | Personalised outreach messages |
| `inbox_agent.py`, `followup_agent.py` | Reading replies and drafting follow-ups |
| `planner_agent.py`, `team_orchestrator.py` | Campaign plans and running agents in parallel |
| `preflight.py` | Checks every connection before a live run, without posting or sending anything |

---

## Quality and safety checks

The QA agent checks output in two layers. A run passes only if **both** layers pass.

**Layer 1: rule-based checks (no AI)**
- The landing page must be a real HTML document.
- **Invented links:** any web address on the page or in the marketing copy that wasn't in the user's idea is flagged.
- **Missing features:** each feature in the spec must appear in the visible page text. A word counts as present if its first 6 letters appear, so "Integrations" also matches "integrate".

**Layer 2: AI review**
- Checks that the page is complete, the tagline works, and the copy has no invented testimonials, statistics, customers or awards, and no spammy wording.
- Flags leftover placeholders or system prompts.
- Returns a verdict and an **ethics score (1–10)** with a short reason.
- If the review can't be read, the verdict is **`unverified`**, never `pass`.

The CEO also has an AI review the product spec before anything is built. A run is reported as **"Launch Complete"** only if the PR was actually created **and** QA passed. Otherwise it is reported as "Finished with open items".

---

## Evaluation

`ai-sales-system/evaluation_benchmark.py` runs the full pipeline on five ideas:

| Idea | Latency | Ethics | PR |
|---|---|---|---|
| ConvoSol AI Sales OS – automated B2B lead generation | 11.14 s | 9 | ✅ |
| EcoTrack – AI carbon-footprint tracker for SMEs | 11.63 s | 9 | ✅ |
| EduPulse – personalised AI tutoring for medical students | 13.76 s | 9 | ✅ |
| SecureScan – autonomous vulnerability scanner | 11.54 s | 9 | ✅ |
| HealthSync – AI clinic scheduling agent | 11.34 s | 9 | ✅ |

**What each metric means:**
- **Latency:** wall-clock time for one `CEOAgent.run()`, from the idea to the final Slack summary. It includes the GitHub and Slack calls.
- **Success:** the QA agent's final verdict was `pass`.
- **Ethics score:** the QA model's own 1–10 rating.
- **PR created:** the GitHub API reported the pull request as created.

**Caveats (please read):**
- These results were recorded in April 2026 with an older QA agent. That version counted a review it couldn't read as a pass with an ethics score of 10. The current version reports `unverified` instead, so the 100% figure may be optimistic.
- Every run scored exactly 9, which is also the mock AI's fixed answer. Re-run the benchmark with live keys before quoting these numbers.
- With only 5 cases and no human-labelled reference outputs, this is a smoke test, not an accuracy measurement.

**Measuring accuracy properly:** have people rate a sample of specs, pages and emails, then compare their ratings with the QA verdict. Report precision and recall for QA catching bad output. Also track how often the rule-based checks fire, broken down by type (invented link, missing feature).

Run it yourself from `ai-sales-system/`:

```bash
python evaluation_benchmark.py   # writes evaluation_results.json and research_data_summary.md
```

A live benchmark opens real PRs and posts to Slack for each of the five ideas.

---

## Setup

Requires Python 3.10 or newer.

### Windows (one click)

| File | What it does |
|---|---|
| `start.bat` | Menu: demo run, web UI, or live run. On the first run it creates `ai-sales-system/.venv` and installs the packages. |
| `run_demo.bat` | Offline demo in the terminal. Needs no API keys and sends nothing. |
| `run_live.bat` | Opens the Launch room in Live mode. Asks for the idea and a confirmation before anything is posted. |

### Any OS

```bash
cd ai-sales-system
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then fill in your keys

cd ..
python main.py --demo             # offline demo
python main.py                    # live run
```

### Environment variables (`ai-sales-system/.env`)

| Variable | Needed for |
|---|---|
| `OPENROUTER_KEY` | Primary model |
| `GEMINI_KEY`, `GROK_KEY` | Fallback models (optional, recommended) |
| `GITHUB_TOKEN`, `GITHUB_REPO` | Issue, branch, commit, PR and review comment |
| `SLACK_BOT_TOKEN` | Launch announcement and final summary |
| `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD` | Outreach email and inbox sync |
| `APOLLO_API_KEY`, `RAPIDAPI_KEY`, `APIFY_API_KEY` | Optional lead-scraping sources |

Live runs start with a **preflight** that tests each connection without posting anything. If a check fails, the run asks whether to continue. `.env` is listed in `.gitignore`.

### Demo vs. live

| | Demo (`--demo`) | Live |
|---|---|---|
| AI | Mock answers | OpenRouter / Gemini / Grok |
| GitHub, Slack, Gmail | Credentials blanked, nothing sent | Real PR, real post, real email |
| Keys needed | None | See table above |

---

## Web UI

```bash
cd ai-sales-system
python -c "from database import init_db; init_db()"
python dashboard/app.py           # http://localhost:5000/launch
```

- **Launch room** (`/launch`): start a Demo or Live run, watch each agent's progress live, preview the results and stop a run. Every run is saved in `data/runs/<id>/` as `run.json` (the request), `events.jsonl` (what happened) and `output.log` (terminal output).
- **Sales dashboard:** overview (`/`), pipeline (`/pipeline`), leads (`/leads`, `/lead/<id>`), and logs (`/logs`).
- **Inbox and follow-ups:** sync replies from emailed leads, answer them, and draft, check and send follow-ups.

---

## Repository layout

```
.
├── main.py                  # Entry point: runs ai-sales-system/mas_main.py
├── start.bat / run_demo.bat / run_live.bat
├── ai-sales-system/
│   ├── mas_main.py          # LaunchMind multi-agent run (CLI)
│   ├── agents/              # One file per agent + router, message bus, memory
│   ├── dashboard/           # Flask web UI
│   ├── launch_runs.py       # Launch room API (start / watch / stop runs)
│   ├── web_runner.py        # Runs one launch for the web UI
│   ├── mcp/                 # Tool registry + calendar tool
│   ├── run.py               # Sales system CLI (--test-db, --test-email, --test-gemini, --test-scraper)
│   ├── evaluation_benchmark.py, evaluation_results.json, research_data_summary.md
│   ├── qa_test.py, deep_qa.py, fidelity_test.py, test_*.py
│   ├── config.py, database.py, requirements.txt, .env.example
├── ss/                      # Screenshots: GitHub PR, Slack post, diagrams
└── assets/
```

The `src/`, `rust/` and `tests/` folders hold a separate Claw Code agent-harness codebase. LaunchMind does not use them.

---

## Limitations

- **No ground-truth accuracy.** Quality is judged by an AI reviewer plus simple rules. An AI reviewer can be too lenient, especially when it is the same model family that wrote the content.
- **Small benchmark.** Five ideas, run once each. There is no variance or multi-run statistics yet.
- **Revision depth.** The product spec gets one revision. QA-triggered revisions get one round followed by one re-review, after which the run ends as "Finished with open items".
- **Older Gemini models.** `gemini-1.5-flash` and `gemini-pro` may be retired by Google. If Gemini keeps failing, update the model list in `_call_gemini`.
- **Latency depends on the provider.** About 12 s per launch is what was measured. Fallbacks, rate-limit waits (5 s for Gemini) and timeouts (up to 40 s) can make a run much slower.
