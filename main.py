import csv, io, json, re, sqlite3, time, os
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

app = FastAPI()
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import asyncio

from fastapi.exceptions import RequestValidationError
from collections import deque
public = os.getenv("PUBLIC_HOST", "").strip()
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1","testserver"] + ([public] if public else []))
recent = deque()

@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail":"Check the input format and length."},422)

@app.get("/healthz")
def health():
    return {"status":"ok"}

@app.get("/readyz")
async def ready():
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
            r = await client.post("http://127.0.0.1:11434/api/show",
                                  json={"model":os.getenv("MODEL","qwen2.5:0.5b")})
            r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503,"Model unavailable")
    return {"status":"ready"}

@app.middleware("http")
async def observe(request, call_next):
    start = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        return response
    finally:
        print(json.dumps(dict(service="MetricDesk",status=status,
              operation="inference" if request.url.path=="/run" else "other",
              latency_ms=round((time.monotonic()-start)*1000))),flush=True)
slots = asyncio.Semaphore(2)
pending = 0

@app.middleware("http")
async def guard(request, call_next):
    global pending
    if request.method != "POST":
        return await call_next(request)
    origin = request.headers.get("origin")
    if origin and origin != ("https://"+public if public else str(request.base_url).rstrip("/")):
        return JSONResponse({"detail":"Use the app directly."},403)
    if request.headers.get("content-type","").split(";")[0]!="application/json":
        return JSONResponse({"detail":"JSON required."},415)
    length = request.headers.get("content-length","")
    if not length.isdecimal() or len(length)>7 or int(length)>1500000:
        return JSONResponse({"detail":"Invalid or oversized request."},413)
    now=time.monotonic()
    while recent and recent[0] <= now-60:
        recent.popleft()
    if (public and len(recent)>=60) or pending>=8:
        return JSONResponse({"detail":"Busy. Retry in a minute."},429,headers={"Retry-After":"60"})
    if public:
        recent.append(now)
    pending+=1
    try:
        try:
            await asyncio.wait_for(slots.acquire(),timeout=8)
        except asyncio.TimeoutError:
            return JSONResponse({"detail":"Queue full. Retry shortly."},429,headers={"Retry-After":"10"})
        try:
            return await call_next(request)
        finally:
            slots.release()
    finally:
        pending-=1

@app.middleware("http")
async def response_policy(request, call_next):
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    if request.method=="POST":
        response.headers["Cache-Control"]="no-store"
    return response

@app.get("/")
def home():
    return FileResponse("index.html")

def ask(prompt, schema):
    try:
        r = httpx.post("http://127.0.0.1:11434/api/generate", trust_env=False, timeout=90,
            json=dict(model=os.getenv("MODEL","qwen2.5:0.5b"), prompt=prompt,
                      format=schema, stream=False, options=dict(temperature=0,num_predict=120)))
        r.raise_for_status()
        result=json.loads(r.json()["response"])
        if not isinstance(result,dict) or any(result.get(k) not in v["enum"] for k,v in schema["properties"].items()):
            raise HTTPException(502,"Unexpected model response.")
        return result
    except (ValueError, TypeError, KeyError, httpx.HTTPError):
        raise HTTPException(503,"Check Ollama and MODEL, then retry.")

from decimal import Decimal

class Query(BaseModel, extra="forbid"):
    filter_column: str = Field(default="",max_length=40)
    filter_value: str = Field(default="",max_length=200)
    fast: bool = False
    data: str = Field(max_length=500000)
    question: str = Field(min_length=3,max_length=300)

def parse(data):
    try:
        cols,*rows = list(csv.reader(io.StringIO(data.strip().lstrip("\ufeff")),strict=True))
    except (ValueError,csv.Error):
        raise HTTPException(422,"Malformed CSV")
    if not rows or not cols or len(cols)>24 or len(set(c.lower() for c in cols))!=len(cols) or any(
        not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}",c) for c in cols
    ) or any(len(r)!=len(cols) for r in rows):
        raise HTTPException(422,"Use unique simple column names, up to 24 columns and complete rows.")
    numeric = [c for c,values in zip(cols,zip(*rows)) if all(
        re.fullmatch(r"-?\d{1,10}(\.\d{1,2})?",v) for v in values)]
    return cols,rows,numeric

ops = {"sum":"SUM","average":"AVG","count":"COUNT","minimum":"MIN","maximum":"MAX"}

def execute(data,p):
    cols,rows,numeric = parse(data)
    op,c,g = p["operation"],p["measure"],p["group"]
    if op not in ops or (op!="count" and c not in numeric) or g not in cols+["(all)"]:
        raise HTTPException(422,"Unsupported plan. Try total revenue by city.")
    def ident(name):
        return '"'+name+'"'
    field = "*" if op=="count" else ident(c)
    group = ident(g) if g!="(all)" else "'All'"
    sql = f"SELECT {group}, {ops[op]}({field}) FROM records GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 50"
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE records("+",".join(map(ident,cols))+")")
        db.executemany("INSERT INTO records VALUES ("+",".join("?"*len(cols))+")",
            [[int(Decimal(v)*100) if k in numeric else v for k,v in zip(cols,row)] for row in rows])
        db.execute("PRAGMA query_only=ON")
        result = [[str(key/100 if g in numeric else key),value if op=="count" else round(value/100,2)]
                  for key,value in db.execute(sql)]
    finally:
        db.close()
    return dict(numeric=numeric,columns=cols,rows=result,sql=sql,records=len(rows),plan=p)

@app.post("/run")
def run(q:Query):
    if re.search(r"[<>=]|\b(where|only|excluding|except|between|last|above|below|after|before|for|over|under|since|greater|less|median|distinct|without|filter|and)\b",q.question,re.I):
        raise HTTPException(422,"Use a single aggregate without filters.")
    cols,source_rows,nums=parse(q.data)
    if q.filter_column:
        if q.filter_column not in cols:
            raise HTTPException(422,"Unknown filter column.")
        position=cols.index(q.filter_column)
        selected=[row for row in source_rows if row[position]==q.filter_value]
        if not selected:
            raise HTTPException(422,"No rows match this exact value.")
        stream=io.StringIO()
        writer=csv.writer(stream)
        writer.writerow(cols)
        writer.writerows(selected)
        data=stream.getvalue()
    else:
        if q.filter_value:
            raise HTTPException(422,"Choose a filter column.")
        data=q.data
    def finish(plan,route):
        result=execute(data,plan)
        result.update(route=route,source_records=len(source_rows),filter_column=q.filter_column,filter_value=q.filter_value)
        return result
    match=re.fullmatch(r"(sum|total|average|mean|avg|count|min|minimum|max|maximum) +(\w+)(?: +by +(\w+))?\??",q.question.strip(),re.I)
    if q.fast and match:
        action,field,group=match.groups()
        operation={"total":"sum","mean":"average","avg":"average","min":"minimum","max":"maximum"}.get(action.lower(),action.lower())
        lookup={c.lower():c for c in cols}
        field=lookup.get(field.lower(),field)
        group=lookup.get(group.lower()) if group else "(all)"
        if group and (field in nums or operation=="count" and (field=="rows" or field in cols)):
            return finish(dict(operation=operation,measure="*" if operation=="count" else field,group=group),"exact · no model call")
    enum=lambda values:dict(type="string",enum=values)
    props=dict(operation=enum(list(ops)+["unsupported"]),measure=enum(nums or ["*"]),group=enum(cols+["(all)"]))
    p=ask("Choose an aggregate for ALL rows. No filtering or joins. Use unsupported for filters. "
          "Use (all) for no grouping. Columns "+str(cols)+" numeric "+str(nums)+" Question "+q.question,
          dict(type="object",properties=props,required=list(props)))
    words=re.findall(r"\w+",q.question.lower())
    if set(words)&set("where only excluding except between last above below after before for".split()):
        raise HTTPException(422,"Filters are unsupported. This tool aggregates all rows.")
    for op,synonyms in zip(ops,["total sum","average avg mean","count many","lowest minimum min","highest maximum max"]):
        if set(words)&set(synonyms.split()):
            p["operation"]=op
            break
    if "by" in words:
        label=words[words.index("by")+1:]
        p["group"]=next((c for c in cols if c.lower() in label),"")
    elif not {"per","each","across"}&set(words):
        p["group"]="(all)"
    named=[c for c in nums if c.lower() in words and c!=p["group"]]
    if len(named)==1:
        p["measure"]=named[0]
    if p["operation"]=="count":
        p["measure"]="*"
    return finish(p,"Ollama · validated plan")
