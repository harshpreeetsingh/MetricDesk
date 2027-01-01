import asyncio
import csv
import io
import json
import os
import re
import sqlite3
import time
from collections import deque
from decimal import Decimal

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

app = FastAPI()
public = os.getenv("PUBLIC_HOST", "").strip()
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["localhost", "127.0.0.1", "testserver"] + ([public] if public else []),
)
recent = deque()
slots = asyncio.Semaphore(2)
pending = 0

OPS = {"sum": "SUM", "average": "AVG", "count": "COUNT", "minimum": "MIN", "maximum": "MAX"}
OP_WORDS = {
    "sum": {"sum", "total"},
    "average": {"average", "avg", "mean"},
    "count": {"count", "many"},
    "minimum": {"minimum", "min", "lowest", "smallest"},
    "maximum": {"maximum", "max", "highest", "largest"},
}
GROUP_MARKERS = {"by", "per", "across", "each"}
STOPWORDS = {
    "a", "an", "the", "of", "all", "please", "show", "me", "what", "is", "give",
    "tell", "get", "find", "calculate", "rows", "row", "records", "record",
    "by", "per", "across", "each", "every", "for", "and", "in", "on", "to",
    "from", "with", "how", "many", "number", "value", "values",
} | {word for words in OP_WORDS.values() for word in words}
FILTER_WORDS = re.compile(
    r"[<>=]|\b(where|only|excluding|except|between|last|above|below|after|"
    r"before|over|under|since|greater|less|median|distinct|without|filter|and)\b",
    re.I,
)
COLUMN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")
NUMBER = re.compile(r"-?\d{1,10}(\.\d{1,2})?")
RESULT_LIMIT = 50


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check the input format and length."}, 422)


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz")
async def ready():
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
            response = await client.post(
                "http://127.0.0.1:11434/api/show",
                json={"model": os.getenv("MODEL", "qwen2.5:0.5b")},
            )
            response.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "Model unavailable")
    return {"status": "ready"}


@app.middleware("http")
async def observe(request, call_next):
    start = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response
    finally:
        print(
            json.dumps(
                dict(
                    service="MetricDesk",
                    status=status,
                    operation="inference" if request.url.path == "/run" else "other",
                    latency_ms=round((time.monotonic() - start) * 1000),
                )
            ),
            flush=True,
        )


@app.middleware("http")
async def guard(request, call_next):
    global pending
    if request.method != "POST":
        return await call_next(request)
    origin = request.headers.get("origin")
    expected = "https://" + public if public else str(request.base_url).rstrip("/")
    if origin and origin != expected:
        return JSONResponse({"detail": "Use the app directly."}, 403)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        return JSONResponse({"detail": "JSON required."}, 415)
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or len(length) > 7 or int(length) > 1500000:
        return JSONResponse({"detail": "Invalid or oversized request."}, 413)
    now = time.monotonic()
    while recent and recent[0] <= now - 60:
        recent.popleft()
    if (public and len(recent) >= 60) or pending >= 8:
        return JSONResponse(
            {"detail": "Busy. Retry in a minute."}, 429, headers={"Retry-After": "60"}
        )
    if public:
        recent.append(now)
    pending += 1
    try:
        try:
            await asyncio.wait_for(slots.acquire(), timeout=8)
        except asyncio.TimeoutError:
            return JSONResponse(
                {"detail": "Queue full. Retry shortly."},
                429,
                headers={"Retry-After": "10"},
            )
        try:
            return await call_next(request)
        finally:
            slots.release()
    finally:
        pending -= 1


@app.get("/")
def home():
    return FileResponse("index.html")


def ask(prompt, schema):
    try:
        response = httpx.post(
            "http://127.0.0.1:11434/api/generate",
            trust_env=False,
            timeout=90,
            json=dict(
                model=os.getenv("MODEL", "qwen2.5:0.5b"),
                prompt=prompt,
                format=schema,
                stream=False,
                options=dict(temperature=0, num_predict=120),
            ),
        )
        response.raise_for_status()
        result = json.loads(response.json()["response"])
        if not isinstance(result, dict) or any(
            result.get(key) not in value["enum"] for key, value in schema["properties"].items()
        ):
            raise HTTPException(502, "Unexpected model response.")
        return {key: result[key] for key in schema["properties"]}
    except HTTPException:
        raise
    except (ValueError, TypeError, KeyError, httpx.HTTPError):
        raise HTTPException(503, "Check Ollama and MODEL, then retry.")


class Query(BaseModel, extra="forbid"):
    filter_column: str = Field(default="", max_length=40)
    filter_value: str = Field(default="", max_length=200)
    fast: bool = False
    data: str = Field(max_length=500000)
    question: str = Field(min_length=3, max_length=300)


def parse(data):
    if "\x00" in data:
        raise HTTPException(422, "Malformed CSV")
    try:
        rows = list(
            csv.reader(io.StringIO(data.lstrip("\ufeff").strip()), strict=True)
        )
    except (ValueError, csv.Error):
        raise HTTPException(422, "Malformed CSV")
    rows = [[cell.strip() for cell in row] for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        raise HTTPException(422, "Malformed CSV")
    cols, *body = rows
    if (
        not body
        or not cols
        or len(cols) > 24
        or len(set(col.lower() for col in cols)) != len(cols)
        or any(not COLUMN_NAME.fullmatch(col) for col in cols)
        or any(len(row) != len(cols) for row in body)
    ):
        raise HTTPException(
            422, "Use unique simple column names, up to 24 columns and complete rows."
        )
    numeric = [
        col
        for col, values in zip(cols, zip(*body))
        if all(NUMBER.fullmatch(value) for value in values)
    ]
    return cols, body, numeric


def quote_ident(name, allowed):
    if name not in allowed:
        raise HTTPException(422, "Unsupported plan. Try total revenue by city.")
    return '"' + name.replace('"', '""') + '"'


def format_group(key, numeric_group):
    if not numeric_group:
        return str(key)
    value = Decimal(key) / Decimal(100)
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def execute(data, plan):
    cols, rows, numeric = parse(data)
    operation, measure, group = plan["operation"], plan["measure"], plan["group"]
    if (
        operation not in OPS
        or (operation != "count" and measure not in numeric)
        or group not in cols + ["(all)"]
        or (operation == "count" and measure not in {"*", *cols})
    ):
        raise HTTPException(422, "Unsupported plan. Try total revenue by city.")
    field = "*" if operation == "count" else quote_ident(measure, numeric)
    group_sql = quote_ident(group, cols) if group != "(all)" else "'All'"
    sql = (
        f"SELECT {group_sql}, {OPS[operation]}({field}) FROM records "
        f"GROUP BY 1 ORDER BY 2 DESC, 1"
    )
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE records(" + ",".join(quote_ident(col, cols) for col in cols) + ")")
        db.executemany(
            "INSERT INTO records VALUES (" + ",".join("?" * len(cols)) + ")",
            [
                [int(Decimal(value) * 100) if col in numeric else value for col, value in zip(cols, row)]
                for row in rows
            ],
        )
        db.execute("PRAGMA query_only=ON")
        grouped = list(db.execute(sql))
    finally:
        db.close()
    numeric_group = group in numeric
    result = []
    for key, value in grouped[:RESULT_LIMIT]:
        if value is None:
            raise HTTPException(422, "The aggregate could not be calculated.")
        shown = value if operation == "count" else round(value / 100, 2)
        result.append([format_group(key, numeric_group) if group != "(all)" else "All", shown])
    return dict(
        numeric=numeric,
        columns=cols,
        rows=result,
        sql=sql + f" LIMIT {RESULT_LIMIT}",
        records=len(rows),
        plan=dict(operation=operation, measure="*" if operation == "count" else measure, group=group),
        group_count=len(grouped),
        truncated=len(grouped) > RESULT_LIMIT,
    )


def resolve_column(name, cols):
    lookup = {col.lower(): col for col in cols}
    return lookup.get(name.strip().lower())


def apply_filter(data, cols, rows, filter_column, filter_value):
    column = filter_column.strip()
    value = filter_value.strip()
    if not column:
        if value:
            raise HTTPException(422, "Choose a filter column.")
        return data, rows
    resolved = resolve_column(column, cols)
    if not resolved:
        raise HTTPException(422, "Unknown filter column.")
    position = cols.index(resolved)
    selected = [row for row in rows if row[position] == value]
    if not selected:
        raise HTTPException(422, "No rows match this exact value.")
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(cols)
    writer.writerows(selected)
    return stream.getvalue(), selected


def question_words(question):
    return re.findall(r"[A-Za-z][A-Za-z0-9_]*", question.lower())


def reject_unsupported_question(question):
    cleaned = re.sub(r"\bfor each\b|\bfor every\b", " ", question, flags=re.I)
    if FILTER_WORDS.search(cleaned) or re.search(r"\bfor\b", cleaned, re.I):
        raise HTTPException(422, "Use a single aggregate without filters.")


def mentioned_columns(words, cols):
    lookup = {col.lower(): col for col in cols}
    return [lookup[word] for word in words if word in lookup]


def group_from_question(words, cols):
    lookup = {col.lower(): col for col in cols}
    found = []
    for index, word in enumerate(words):
        if word not in GROUP_MARKERS:
            continue
        nxt = words[index + 1] if index + 1 < len(words) else ""
        if nxt in {"each", "every"}:
            nxt = words[index + 2] if index + 2 < len(words) else ""
        if not nxt:
            raise HTTPException(422, "Name the grouping column after by, per, or each.")
        if nxt not in lookup:
            raise HTTPException(422, f"Unknown grouping column '{nxt}'.")
        found.append(lookup[nxt])
    if len(set(found)) > 1:
        raise HTTPException(422, "Use one grouping column.")
    return found[0] if found else None


def require_clear_measure(question, cols, numeric):
    words = question_words(question)
    operation = next((op for op, synonyms in OP_WORDS.items() if set(words) & synonyms), None)
    if operation == "count":
        return
    group = group_from_question(words, cols)
    named_numeric = [
        col for col in mentioned_columns(words, cols) if col in numeric and col != group
    ]
    if len(set(named_numeric)) > 1:
        raise HTTPException(422, "Name one numeric column.")
    if len(numeric) > 1 and not named_numeric:
        raise HTTPException(422, "Name the numeric column to aggregate.")


def validate_question(question, cols, numeric, plan):
    words = question_words(question)
    named = mentioned_columns(words, cols)
    group = group_from_question(words, cols)
    if group:
        plan["group"] = group
    elif not any(word in GROUP_MARKERS for word in words):
        plan["group"] = "(all)"
    elif plan.get("group") not in cols:
        raise HTTPException(422, "Name a grouping column from the CSV header.")
    named_numeric = [col for col in named if col in numeric and col != plan.get("group")]

    unknown = [
        word
        for word in words
        if word not in STOPWORDS and word not in {col.lower() for col in cols}
    ]
    if unknown:
        raise HTTPException(422, f"Unknown column '{unknown[0]}'. Use a header from the CSV.")

    if plan["operation"] != "count":
        if len(set(named_numeric)) > 1:
            raise HTTPException(422, "Name one numeric column.")
        if len(set(named_numeric)) == 1:
            plan["measure"] = named_numeric[0]
        elif len(numeric) == 1:
            plan["measure"] = numeric[0]
        elif plan.get("measure") not in numeric:
            raise HTTPException(422, "Name the numeric column to aggregate.")
        elif len(numeric) > 1 and not named_numeric:
            raise HTTPException(422, "Name the numeric column to aggregate.")
    else:
        plan["measure"] = "*"
    if plan["group"] not in cols + ["(all)"]:
        raise HTTPException(422, "Unsupported plan. Try total revenue by city.")
    return plan


def fast_plan(question, cols, numeric):
    match = re.fullmatch(
        r"(sum|total|average|mean|avg|count|min|minimum|max|maximum)"
        r" +(\w+)(?: +(?:by|per|across|each|for each|for every) +(\w+))?\??",
        question.strip(),
        re.I,
    )
    if not match:
        return None
    action, field, group = match.groups()
    operation = {
        "total": "sum",
        "mean": "average",
        "avg": "average",
        "min": "minimum",
        "max": "maximum",
    }.get(action.lower(), action.lower())
    lookup = {col.lower(): col for col in cols}
    field = lookup.get(field.lower(), field)
    group = lookup.get(group.lower()) if group else "(all)"
    if not group:
        return None
    if field in numeric or (
        operation == "count" and (field.lower() == "rows" or field in cols)
    ):
        return dict(
            operation=operation,
            measure="*" if operation == "count" else field,
            group=group,
        )
    return None


@app.post("/run")
def run(query: Query):
    reject_unsupported_question(query.question)
    cols, source_rows, numeric = parse(query.data)
    data, _selected = apply_filter(
        query.data, cols, source_rows, query.filter_column, query.filter_value
    )
    group_from_question(question_words(query.question), cols)
    unknown = [
        word
        for word in question_words(query.question)
        if word not in STOPWORDS and word not in {col.lower() for col in cols}
    ]
    if unknown:
        raise HTTPException(422, f"Unknown column '{unknown[0]}'. Use a header from the CSV.")
    require_clear_measure(query.question, cols, numeric)

    def finish(plan, route):
        plan = validate_question(query.question, cols, numeric, dict(plan))
        result = execute(data, plan)
        result.update(
            route=route,
            source_records=len(source_rows),
            filter_column=query.filter_column.strip(),
            filter_value=query.filter_value.strip(),
        )
        return result

    if query.fast:
        plan = fast_plan(query.question, cols, numeric)
        if plan:
            return finish(plan, "exact · no model call")

    enum = lambda values: dict(type="string", enum=values)
    properties = dict(
        operation=enum(list(OPS) + ["unsupported"]),
        measure=enum((numeric or ["*"]) + ["*"]),
        group=enum(cols + ["(all)"]),
    )
    plan = ask(
        "Choose an aggregate for ALL rows. No filtering or joins. Use unsupported for filters. "
        "Use (all) for no grouping. Columns "
        + str(cols)
        + " numeric "
        + str(numeric)
        + " Question "
        + query.question,
        dict(type="object", properties=properties, required=list(properties)),
    )
    words = question_words(query.question)
    for operation, synonyms in OP_WORDS.items():
        if set(words) & synonyms:
            plan["operation"] = operation
            break
    if plan["operation"] == "unsupported":
        raise HTTPException(422, "Use a single aggregate without filters.")
    return finish(plan, "Ollama · validated plan")
