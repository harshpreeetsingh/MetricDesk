import csv, io, statistics
from main import Query, run
with open('penguins.tmp') as f:
    data=list(csv.DictReader(f))
rows=[r for r in data if r["body_mass_g"]]
buf=io.StringIO()
writer=csv.writer(buf)
writer.writerow(["species","island","mass"])
writer.writerows((r["species"],r["island"],r["body_mass_g"]) for r in rows)
print(len(data),len(rows))
for op,fn in [('average',statistics.mean),('maximum',max),('minimum',min),('sum',sum),('count',len)]:
    for group in ["species","island"]:
        q=f"{op} mass by {group}"
        result=run(Query(data=buf.getvalue(),question=q))
        expected={k:round(fn([int(r["body_mass_g"]) for r in rows if r[group]==k]),2) for k in {r[group] for r in rows}}
        assert dict(result["rows"])==expected,q
        print(q,"ok")
