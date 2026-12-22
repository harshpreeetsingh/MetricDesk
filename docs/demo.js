function calculate({question,data}){
  if(data.length>500000 || data.includes('"')) throw Error('Use a simple unquoted CSV up to 500 KB.')
  const [cols,...rows]=data.trim().split(/\r?\n/).map(s=>s.split(',').map(v=>v.trim()))
  if(!rows.length || cols.length>24 || cols.some(c=>!/^[a-z]\w*$/i.test(c)) ||
    new Set(cols.map(c=>c.toLowerCase())).size!==cols.length || rows.some(r=>r.length!==cols.length))
    throw Error('Check the header and row lengths.')
  const match=question.trim().toLowerCase().match(/^(sum|total|count|average|avg|mean|minimum|min|maximum|max) (\w+)(?: by (\w+))?\??$/)
  if(!match)throw Error('Try “total revenue by city” or “count rows”. Filters are unsupported.')
  const [,op,key,group]=match
  const operation=({total:'sum',average:'avg',mean:'avg',minimum:'min',maximum:'max'})[op]||op
  const find=name=>cols.findIndex(c=>c.toLowerCase()===name)
  const g=find(group),m=find(key)
  if((group && g<0)||(m<0 && !(op==='count' && key==='rows')))throw Error('Use exact column names.')
  const buckets=new Map()
  for(const row of rows){
    const label=group?row[g]:'All'
    if(op!=='count' && !/^-?\d{1,10}(\.\d{1,2})?$/.test(row[m]))throw Error('Use numeric values with up to two decimals.')
    const value=op==='count'?1:Math.round(Number(row[m])*100)
    const bucket=buckets.get(label)||{sum:0,min:Infinity,max:-Infinity,count:0}
    bucket.sum+=value
    if(!Number.isSafeInteger(bucket.sum))throw Error('Total exceeds precision limit.')
    bucket.min=Math.min(bucket.min,value)
    bucket.max=Math.max(bucket.max,value)
    bucket.count++
    bucket.avg=bucket.sum/bucket.count
    buckets.set(label,bucket)
  }
  const result=Array.from(buckets,([k,b])=>[k,op==='count'?b.count:b[operation]/100])
  result.sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]))
  return {plan:{operation,measure:key,group:group||'All'},rows:result.slice(0,50),records:rows.length,
    sql:'SELECT '+(group?'"'+group+'"':"'All'")+', '+operation+'('+(op==='count'?'*':'"'+key+'"')+') FROM records GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 50'}
}
