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

assert parse("\ufeffcity,sales\nA,12")[2]==["sales"]
from unittest.mock import patch
for question in ("sales over 30","sales > 10","median sales","sum sales and profit"):
    with patch("main.ask") as model:
        try:
            run(Query(data=data,question=question))
            raise AssertionError(question)
        except HTTPException as err:
            assert err.status_code==422
        model.assert_not_called()

with patch("main.ask") as model:
    d=run(Query(data=data,question="total revenue by city",filter_column="city",filter_value="Pune",fast=True))
    assert d['rows']==[['Pune',17.5]] and d['records']==2 and d['source_records']==3
    assert d['route'].startswith('exact')
    for column,value in [('city','missing'),('bad','x'),('','no column')]:
        try:
            run(Query(data=data,question="count rows",filter_column=column,filter_value=value))
            raise AssertionError()
        except HTTPException as e:
            assert e.status_code==422
    model.assert_not_called()
