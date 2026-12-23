"""Network-free API contract checks for continuous integration."""
from unittest.mock import patch
from fastapi.testclient import TestClient
from main import app

client=TestClient(app)
body={'question':'total revenue by city','data':'city,revenue,channel\nDelhi,22,web\nDelhi,5,app','fast':True}
with patch('main.ask') as model:
    result=client.post('/run',json={**body,'filter_column':'channel','filter_value':'web'}).json()
    assert result['rows']==[['Delhi',22]] and result['records']==1
    assert client.post('/run',json={**body,'question':'revenue over 20'}).status_code==422
    assert client.post('/run',json={**body,'filter_column':'unknown'}).status_code==422
    assert client.post('/run',json=body,headers={'Origin':'https://invalid.example'}).status_code==403
    model.assert_not_called()

unexpected=client.post('/run',json={**body,'unexpected':True})
assert unexpected.status_code==422
assert unexpected.headers['cache-control']=='no-store'
assert client.get('/').headers['x-content-type-options']=='nosniff'
