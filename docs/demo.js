function parseCSV(data){
  if(data.length>2000000)throw Error('Use a CSV up to 2 million characters.')
  if(data.includes('\0'))throw Error('Malformed CSV.')
  const records=[]
  let row=[],cell='',quoted=false,closed=false
  data=data.replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n')
  for(let i=0;i<=data.length;i++){
    const ch=i===data.length?'\n':data[i]
    if(quoted){
      if(ch!=='"')cell+=ch
      else if(data[i+1]==='"'){cell+='"';i++}
      else {quoted=false;closed=true}
    }else if(ch===','||ch==='\n'){
      if(ch==='\n'&&!row.length&&!cell&&!closed)continue
      row.push(cell.trim());cell='';closed=false
      if(row.length>24)throw Error('Use up to 24 columns.')
      if(ch==='\n'){
        records.push(row);row=[]
        if(records.length>50001)throw Error('Use up to 50,000 rows.')
      }
    }else if(ch==='"'&&!cell&&!closed)quoted=true
    else if(closed||ch==='"')throw Error('Malformed CSV quoting.')
    else cell+=ch
  }
  if(quoted||records.length<2)throw Error('Check quotes and include at least one data row.')
  return records
}
function ident(name){
  return '"'+String(name).replaceAll('"','""')+'"'
}
function groupLabel(value,numeric){
  if(!numeric)return value
  const number=Number(value)
  return Number.isFinite(number)?String(number):value
}
function calculate({question,data,filter_column='',filter_value=''}){
  const [cols,...all]=parseCSV(data)
  let rows=all
  if(!rows.length || cols.length>24 || cols.some(c=>!/^[a-z]\w*$/i.test(c)) ||
    new Set(cols.map(c=>c.toLowerCase())).size!==cols.length || rows.some(r=>r.length!==cols.length))
    throw Error('Check the header and row lengths.')
  const find=name=>cols.findIndex(c=>c.toLowerCase()===String(name||'').trim().toLowerCase())
  if(filter_column){
    const index=find(filter_column)
    if(index<0)throw Error('Use an exact filter column name.')
    rows=all.filter(row=>row[index]===filter_value.trim())
    if(!rows.length)throw Error('No matching rows.')
  }else if(filter_value)throw Error('Enter a filter column.')
  const match=question.trim().toLowerCase().match(/^(sum|total|count|average|avg|mean|minimum|min|maximum|max) (\w+)(?: by (\w+))?\??$/)
  if(!match)throw Error('Try “total revenue by city” or “count rows”. Filters are unsupported.')
  const [,op,key,group]=match
  const operation=({total:'sum',average:'avg',mean:'avg',minimum:'min',maximum:'max'})[op]||op
  const g=find(group),m=find(key)
  if((group && g<0)||(m<0 && !(op==='count' && key==='rows')))throw Error('Use exact column names.')
  const numericGroup=group && rows.every(row=>/^-?\d{1,10}(\.\d{1,2})?$/.test(row[g]))
  const buckets=new Map()
  for(const row of rows){
    const label=group?groupLabel(row[g],numericGroup):'All'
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
  const result=Array.from(buckets,([k,b])=>{
    const raw=op==='count'?b.count:b[operation]/100
    return [k,op==='count'?raw:Math.round(raw*100)/100]
  })
  result.sort((a,b)=>b[1]-a[1]||String(a[0]).localeCompare(String(b[0])))
  const groupSql=group?ident(cols[g]):"'All'"
  const measureSql=op==='count'?'*':ident(cols[m])
  const filterSql=filter_column?' WHERE '+ident(cols[find(filter_column)])+' = ?':''
  return {plan:{operation,measure:op==='count'?'rows':cols[m],group:group?cols[g]:'All'},rows:result.slice(0,50),
    records:rows.length,source_records:all.length,group_count:result.length,truncated:result.length>50,
    parameters:filter_column?[filter_value.trim()]:[],
    sql:'SELECT '+groupSql+', '+operation+'('+measureSql+') FROM records'+filterSql+' GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 50'}
}
