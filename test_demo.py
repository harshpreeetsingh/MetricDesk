from main import *
data = "city,revenue,orders\nPune,12.50,4\nDelhi,16,2\nPune,5,1"
for q, expected in [("Total revenue by city",17.5),("Average revenue",11.17),("Count rows",3),("Maximum orders",4),("Sum orders by city",5)]:
    result=run(Query(data=data, question=q))
    print(q,result["rows"])
    assert result["rows"][0][1]==expected
for bad in ["city,city\na,b","x,y\na","x;drop\n1"]:
    try:
        parse(bad)
        raise AssertionError()
    except HTTPException:
        pass
