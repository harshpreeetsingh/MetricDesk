# MetricDesk

[Live AI demo](https://metricdesk-ai.kindly-snowboard.workers.dev/) · [Run in your browser](https://harshpreeetsingh.github.io/MetricDesk/)

The live demo sends inputs to Cloudflare Workers AI for BGE Small inference. Use public samples only. The browser version runs MiniLM on your device.

Try **Total revenue by town**, then expand the filter and set channel to web. The browser displays the selected columns, cosine similarities, matched row count, ranked bars and SQL equivalent. Values stay in the browser. The SQL is explanatory only.

![Example showing how to total revenue by town](.github/demo.svg)

In the live demo, keep the sample data and clear all filters. Ask **Total revenue by town**. Check the generated grouping against the city column. The three totals should add up to **48,300**.

[Project banner](.github/banner.png) · [Portfolio](https://harshpreeetsingh.github.io/Fieldwork/portfolio.html)

### Why does a small CSV return HTTP 413?

The hosted demo measures the full JSON request, including the question, filters and escaped line breaks. A 62,413-byte CSV with 7,800 data rows grew to 70,260 bytes when encoded with a question, exceeding the 65,536-byte limit.

For a quick test, keep the header and a few rows. For totals over the full file, use [browser inference](https://harshpreeetsingh.github.io/MetricDesk/) with a file up to 2,000,000 bytes. The browser downloads the model and processes the CSV locally.

### How routing works

Exact browser matches skip inference. Otherwise MiniLM ranks headers. Scores below 0.22 or gaps below 0.035 ask for clarification. These heuristics can still select a wrong column. Check the mapping. The browser accepts quoted CSV, escaped quotes and embedded newlines (up to 2 million characters, 50,000 rows and 24 simple headers). Input cells are trimmed.

The local Python version uses constrained Ollama output and SQLite. Turn on the exact fast path to skip inference for recognised aggregate and column combinations. The optional equality filter runs before grouping, independently of model output. Keep filters out of the question. Use the explicit column and value fields. The local API accepts 500,000 characters. Limit numeric values to two decimals. The displayed top 50 groups may omit smaller groups.

## Hosting and monitoring

Build with `docker build -t demo .`. Set PUBLIC_HOST to the external hostname, terminate HTTPS at the host, and route only the web port (7860 by default). The image bundles Qwen and starts Ollama on loopback. A single worker admits two active requests plus six queued for up to eight seconds. Hosted mode caps admissions at 60 per minute per process. Use an edge rate limit for per-client quotas. Only use synthetic or public demo data.

The hourly Availability workflow probes Pages. Set the repository variable INFERENCE_URL to the HTTPS origin to also check /readyz. Failures appear in Actions. /healthz reports process availability and /readyz checks model presence. The app logs status, operation and latency without request bodies.

Run `python load_test.py PORT` against a local server without PUBLIC_HOST. With two local services sharing Ollama on a Mac, three-row queries completed 12/12 at concurrency two (p95 457 ms) and 24/24 at eight (p95 1744 ms). Short warm runs exclude the public quota. Measure again on deployment hardware.

MiniLM matches metric and grouping terms to CSV headers. Aggregation uses JavaScript. Review the selected columns, especially with ambiguous wording. Use one aggregate and an optional exact filter. Semantic matches run in your browser using Transformers.js and Xenova/all-MiniLM-L6-v2. Allow roughly 35 MB for the first download from Hugging Face and jsDelivr. Inputs stay in the browser. The Docker instructions describe an optional self-hosted Qwen backend.

## Public data benchmark

Ten aggregate checks against Python statistics passed on the Palmer Penguins dataset. Of 344 rows, 342 had mass readings. These straightforward questions also exercise deterministic overrides, so this measures end-to-end results, not model accuracy. [Source data](https://github.com/mwaskom/seaborn-data/blob/master/penguins.csv).

After setup, reproduce with

```sh
curl -fL https://raw.githubusercontent.com/mwaskom/seaborn-data/master/penguins.csv -o penguins.tmp
python benchmark.py
```

Turn a plain-English question into a grouped CSV calculation, inspect the generated SQL, and export a JSON report.

## How it works

Local Qwen receives column names, numeric field names and the question. Row data stays in memory in Python and SQLite. The model produces a constrained plan. Explicit operation and column cues override model guesses. A compiler validates identifiers and emits one read-only aggregate query. Raw model text never executes as SQL.

Try Total revenue by city. Delhi should lead with 20,200. Then ask Average orders by channel. Change one row and predict the new result. The tests include five live questions and three malformed inputs.

## Limits and interview exercise

Use simple unique headers and complete CSV rows. Numeric values support two decimal places and are stored as integer hundredths. The chart shows magnitudes of up to 50 groups. All rows participate unless the explicit equality filter is set. Filters embedded in the question, joins and time windows are unsupported. Some phrasing can still produce a misleading plan. Always check the displayed operation and grouping.

Compare model-only results with the explicit cue overrides on unseen questions. Measure answer accuracy, not SQL string similarity. Explain why filtering before aggregation changes the result and how you would test it.

## Run locally

Use Python 3.12 and start Ollama. From this directory run

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:0.5b
python test_demo.py
uvicorn main:app --port 8721
```

Open http://127.0.0.1:8721 and see /docs for the API. Single-user local demo. Keep it on loopback. Reports contain results and group labels. Use sample data when sharing.

## Server inference on Cloudflare

Run `npx wrangler deploy -c edge/wrangler.jsonc` from the repository root on a Workers AI account. The Worker serves a separate server-backed demo at its root. POST JSON to /run. Use public samples only, since this sends inputs to the Worker and text to Cloudflare's BGE Small embedding model. The Worker accepts up to 65,536 bytes for the entire UTF-8 JSON request. A per-instance request limit is best effort. The free AI quota is shared across the account. Keep the GitHub Pages version for local browser inference and use Python for Ollama.

## Community

[Join the Discord](https://discord.gg/yzRuSd8bgT) for setup help, troubleshooting and ideas. Mention **MetricDesk** in **#app-support**. Use GitHub Issues for reproducible bugs and report security concerns privately.
