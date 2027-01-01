# MetricDesk

MetricDesk answers one aggregate question about a CSV: sum, average, count, minimum, or maximum, with optional grouping. A model proposes the operation, measure, and group. The app checks that plan against the header and runs the calculation in SQLite or in the browser. Raw model text is never executed as SQL.

[Live Worker demo](https://metricdesk-ai.kindly-snowboard.workers.dev/) · [Browser demo](https://harshpreeetsingh.github.io/MetricDesk/) · [Portfolio](https://harshpreeetsingh.github.io/Fieldwork/portfolio.html) · [Banner](.github/banner.png)

The Worker demo sends the question and CSV to Cloudflare and uses BGE Small for column matching. Use public samples only. The GitHub Pages demo runs MiniLM in the browser. The Python app uses a local Qwen model through Ollama.

On the sample table, **Total revenue by city** should total **48,300** across Delhi **20,200**, Patiala **16,800**, and Pune **11,300**. On the Worker demo, **Total revenue by town** maps town to city. Then set the exact filter to channel `web`.

![Worked example: total revenue by town](.github/demo.svg)

## Why this exists

A spreadsheet question is easy to answer incorrectly if the model writes SQL or arithmetic directly. MetricDesk keeps the model on a small plan, then uses deterministic code for parsing, filtering, and aggregation. The UI shows the chosen columns, the row counts, and the SQL equivalent so the result can be checked.

## Quickstart

Python 3.12 and Ollama:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen2.5:0.5b
python test_demo.py
python test_query.py
uvicorn main:app --port 8721
```

Open http://127.0.0.1:8721. The API schema is at `/docs`. This is a single-user local demo; keep it on loopback.

For a no-install check, use the [browser demo](https://harshpreeetsingh.github.io/MetricDesk/). The first MiniLM load is about 35 MB from Hugging Face and jsDelivr.

## Data flow

1. The client sends a question, CSV text, and an optional exact filter.
2. The parser accepts a header plus complete rows, unique simple column names, and numeric cells with at most two decimal places. Blank lines and surrounding cell spaces are ignored.
3. If a filter column and value are set, rows are reduced before any aggregation. Filters written into the question are rejected.
4. The Python fast path can skip the model when the question is an exact `operation column by group` match. Otherwise Qwen returns a constrained plan, or the browser/Worker maps words to headers with embeddings.
5. The plan is checked: the operation must be supported, the measure must be numeric, and the group must be a real column or `(all)`. Unknown or ambiguous column names are rejected.
6. SQLite, or the browser calculator, computes the aggregate. Numeric values are stored as integer hundredths. At most 50 groups are returned, sorted by value.

## Design decisions

- The model chooses among known columns. It does not see row values in the Python path, and it cannot emit SQL.
- Identifiers are quoted only after they match the parsed header. Cell values are bound as parameters.
- The optional equality filter is applied in application code, independently of the model.
- Explicit words in the question override a conflicting model plan when the named column exists.
- The Worker and Pages demos use cosine similarity when the question does not use the exact header. Scores below 0.22, or a gap below 0.035, ask for clarification. Check the displayed mapping: a near synonym can still select the wrong column.
- `/healthz` reports process liveness. `/readyz` checks that the configured Ollama model is present. Logs include status, operation, and latency, not request bodies.

## Limits

- One aggregate, one optional grouping column, and one exact filter.
- Joins, time windows, medians, and question-level filters are unsupported.
- Python headers must match `[A-Za-z][A-Za-z0-9_]{0,39}`. The local API accepts 500,000 characters. The browser accepts up to 2,000,000 characters, 50,000 rows, and 24 columns.
- Groups beyond the top 50 are omitted; the response sets `truncated` when that happens.
- Embedding matches can be wrong even when the score gap looks comfortable.

The hosted Worker measures the full JSON body. A 62,413-byte CSV with 7,800 data rows became 70,260 bytes after the question was added and exceeded the 65,536-byte limit, which returns HTTP 413. Use a smaller sample on the Worker, or the browser demo for a larger local file.

## Hosting and monitoring

```sh
docker build -t demo .
```

Set `PUBLIC_HOST` to the external hostname, terminate HTTPS at the host, and publish the web port (7860 by default). The image bundles Qwen and starts Ollama on loopback. One worker admits two active requests and six queued requests for up to eight seconds. Hosted mode also caps a process at 60 requests per minute. Put a per-client limit at the edge if you need one. Use synthetic or public data only.

The hourly Availability workflow probes GitHub Pages. Set the repository variable `INFERENCE_URL` to the HTTPS origin to also check `/readyz`.

`python load_test.py PORT` targets a local server without `PUBLIC_HOST`. On a Mac with two local services sharing Ollama, three-row queries completed 12/12 at concurrency two (p95 457 ms) and 24/24 at concurrency eight (p95 1744 ms). Those short warm runs exclude the public quota.

## Benchmark

Ten aggregate checks against Python statistics passed on Palmer Penguins. Of 344 rows, 342 had mass readings. These questions also hit deterministic overrides, so the run measures end-to-end results, not model accuracy. [Source data](https://github.com/mwaskom/seaborn-data/blob/master/penguins.csv).

```sh
curl -fL https://raw.githubusercontent.com/mwaskom/seaborn-data/master/penguins.csv -o penguins.tmp
python benchmark.py
```

## Cloudflare Worker

From the repository root, on a Workers AI account:

```sh
npx wrangler deploy -c edge/wrangler.jsonc
```

The Worker serves the server-backed demo and accepts `POST /run`. The free AI quota is shared across the account. A per-instance request limit is best effort. Cross-origin browser posts are rejected. Keep Pages for on-device inference and the Python app for Ollama.

## Community

[Discord](https://discord.gg/yzRuSd8bgT): mention **MetricDesk** in **#app-support**. Use GitHub Issues for reproducible bugs, and report security concerns privately.
