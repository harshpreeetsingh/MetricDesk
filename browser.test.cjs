const assert=require('node:assert/strict')
const calculate=require('vm').runInNewContext(require('fs').readFileSync('docs/demo.js','utf8')+'\ncalculate')
const data='city,revenue\nDelhi,12.5\nPune,14\nDelhi,6'
assert.equal(calculate({data,question:'total revenue by city'}).rows[0][1],18.5)
assert.throws(()=>calculate({data,question:'sum revenue where city is Delhi'}))
assert.throws(()=>calculate({data:'a,A\n4,5',question:'sum a'}))

const infer=require('vm').runInNewContext(require('fs').readFileSync('docs/inference.js','utf8')+
  '\nembed=async texts=>texts.map(t=>/city|town|card/.test(t)?[1,0]:[0,1]); infer',{calculate})
;(async()=>{
  const result=await infer({data,question:'highest sales by town'})
  assert.equal(result.plan.group,'city')
  assert.equal(result.plan.measure,'revenue')
  assert.equal(result.rows[0][1],14)
  await assert.rejects(infer({data,question:'total revenue where city is Delhi'}))
})()
