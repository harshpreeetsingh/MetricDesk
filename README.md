# MetricDesk

## Hosting and monitoring

Build with `docker build -t demo .`. Set PUBLIC_HOST to the external hostname, terminate HTTPS at the host, and route only the web port (7860 by default). The image bundles Qwen and starts Ollama on loopback. A single worker admits two active requests plus six queued for up to eight seconds. Hosted mode caps admissions at 60 per minute per process. Use an edge rate limit for per-client quotas. Only use synthetic or public demo data.

The hourly Availability workflow probes Pages. Set the repository variable INFERENCE_URL to the HTTPS origin to also check /readyz. Failures appear in Actions. /healthz reports process availability and /readyz checks model presence. The app logs status, operation and latency without request bodies.

Run `python load_test.py PORT` against a local server without PUBLIC_HOST. With two local services sharing Ollama on a Mac, three-row queries completed 12/12 at concurrency two (p95 457 ms) and 24/24 at eight (p95 1744 ms). Short warm runs exclude the public quota. Measure again on deployment hardware.

[Launch the browser demo](https://harshpreeetsingh.github.io/MetricDesk/)

MiniLM matches metric and grouping terms to CSV headers. Aggregation uses JavaScript. Review the selected columns, especially with ambiguous wording. Use simple unquoted CSV and one aggregate without filters. Both demos run inference in your browser using Transformers.js and Xenova/all-MiniLM-L6-v2. Allow roughly 35 MB for the first download from Hugging Face and jsDelivr. Inputs stay in the browser. The Docker instructions describe an optional self-hosted Qwen backend.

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

Use simple unique headers and complete CSV rows. Numeric values support two decimal places and are stored as integer hundredths. The chart shows magnitudes of up to 50 groups. All rows participate. Filters, joins and time windows are unsupported and some unsupported phrasing can still produce a misleading plan. Always check the displayed operation and grouping.

Compare model-only results with the explicit cue overrides on unseen questions. Measure answer accuracy, not SQL string similarity. Demonstrate a failure by asking for a subset and explain how a typed filter with bound parameters could support it.

## Run locally

Use Python 3.9+ and start Ollama. From this directory run

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:0.5b
python test_demo.py
uvicorn main:app --port 8721
```

Open http://127.0.0.1:8721 and see /docs for the API. Single-user local demo. Keep it on loopback. Reports contain results and group labels. Use sample data when sharing.
