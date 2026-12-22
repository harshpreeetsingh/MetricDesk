const assert=require('node:assert/strict')
const calculate=require('vm').runInNewContext(require('fs').readFileSync('docs/demo.js','utf8')+'\ncalculate')
const data='city,revenue\nDelhi,12.5\nPune,14\nDelhi,6'
assert.equal(calculate({data,question:'total revenue by city'}).rows[0][1],18.5)
assert.throws(()=>calculate({data,question:'sum revenue where city is Delhi'}))
assert.throws(()=>calculate({data:'a,A\n4,5',question:'sum a'}))
