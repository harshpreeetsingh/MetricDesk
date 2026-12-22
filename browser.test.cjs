const assert=require('node:assert/strict')
const csv=require('vm').runInNewContext(require('fs').readFileSync('docs/demo.js','utf8')+'\nparseCSV')
const calculate=require('vm').runInNewContext(require('fs').readFileSync('docs/demo.js','utf8')+'\ncalculate')
const data='city,revenue\nDelhi,12.5\nPune,14\nDelhi,6'
assert.equal(calculate({data,question:'total revenue by city'}).rows[0][1],18.5)
assert.throws(()=>calculate({data,question:'sum revenue where city is Delhi'}))
assert.throws(()=>calculate({data:'a,A\n4,5',question:'sum a'}))

const infer=require('vm').runInNewContext(require('fs').readFileSync('docs/inference.js','utf8')+
  '\nembed=async texts=>texts.map(t=>/city|town|card/.test(t)?[1,0]:[0,1]); infer',{calculate,parseCSV:csv})
;(async()=>{
  const result=await infer({data,question:'highest sales by town'})
  assert.equal(result.plan.group,'city')
  assert.equal(result.plan.measure,'revenue')
  assert.equal(result.rows[0][1],14)
  await assert.rejects(infer({data,question:'total revenue where city is Delhi'}))
})()
const quoted='\ufeffcity,revenue,channel\r\n"New, Delhi",1.25,app\r\n"New, Delhi",2,web\r\n"Text ""A""",3,app'
const filtered=calculate({data:quoted,question:'total revenue by city',filter_column:'channel',filter_value:'app'})
assert.equal(filtered.records,2)
assert.equal(filtered.source_records,3)
assert.equal(filtered.rows[0][0],'Text "A"')
assert.equal(filtered.rows[1][0],'New, Delhi')
assert.throws(()=>calculate({data:'x,y\n"broken,1',question:'count rows'}))
assert.throws(()=>calculate({data,question:'count rows',filter_column:'city',filter_value:'missing'}))
;(async()=>{
  const exact=await infer({data,question:'sum revenue by city'})
  assert.equal(exact.mapping.length,0)
  await assert.rejects(infer({data:'city,town,revenue\nx,x,1',question:'sum revenue by city_location'}))
})()
