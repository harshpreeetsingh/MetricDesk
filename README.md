# MetricDesk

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
