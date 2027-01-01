import html from '../docs/index.html'
const model='@cf/baai/bge-small-en-v1.5'
const headers={'cache-control':'no-store','x-content-type-options':'nosniff','referrer-policy':'no-referrer'}
const page=html.replace('Total sales by town','Total revenue by town').replace('<script src="inference.js"></script><script src="demo.js"></script>',`<script>
async function infer(input) {
 const response=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input)})
 const result=await response.json()
 if(!response.ok)throw Error(result.error || 'Please retry later.')
 return result
}
</script>`).replace('Running MiniLM · first download ~35 MB…','Running server AI…')
.replace('MiniLM matches words to columns locally.', 'BGE matches words to columns on the server.')
.replaceAll('MiniLM','BGE Small').replace('<form id=panel>','<form id=panel><p>Cloud inference · Use public samples only. Inputs are sent to Cloudflare. Maximum 64 KB.</p>')
const buckets=new Map()
export default {async fetch(req,env){
 const path=new URL(req.url).pathname
 const reply=(obj,status=200)=>Response.json(obj,{status,headers})
 if(req.method==='GET'&&path==='/')return new Response(page,{headers:{...headers,'content-type':'text/html; charset=utf-8'}})
 if(req.method==='GET'&&path==='/healthz')return reply({model})
 if(req.method!=='POST'||path!=='/run')return reply({error:'Not found'},404)
 const origin=req.headers.get('origin')
 if(origin && origin!==new URL(req.url).origin)return reply({error:'Use the app directly.'},403)
 if(req.headers.get('content-type')?.split(';')[0]!=='application/json')return reply({error:'Expected JSON'},415)
 if(!req.body||Number(req.headers.get('content-length'))>65536)return reply({error:'Limit 64 KB'},413)
 const minute=Math.floor(Date.now()/60000)
 const ip=req.headers.get('cf-connecting-ip')||'local'
 if(buckets.size>3000)buckets.clear()
 const prev=buckets.get(ip)
 const count=prev?.minute===minute?prev.count+1:1
 buckets.set(ip,{minute,count})
 if(count>12)return reply({error:'Try again in a minute.'},429)
 async function embed(texts){
  const result=await env.AI.run(model,{text:texts})
  if(result.data.length!==texts.length)throw Error('Inference incomplete')
  return result.data.map(v=>{const n=Math.hypot(...v);return v.map(x=>x/n)})
 }
 try{
  const reader=req.body.getReader(), decoder=new TextDecoder()
  let body='',size=0
  while(true){
   const {value,done}=await reader.read()
   if(done)break
   size+=value.length
   if(size>65536)return reply({error:'Limit 64 KB'},413)
   body+=decoder.decode(value,{stream:true})
  }
  const input=JSON.parse(body+decoder.decode())
  const allowed=["question", "data", "filter_column", "filter_value"]
  if(!input||!allowed.slice(0,2).every(k=>typeof input[k]==='string')||Object.keys(input).some(k=>!allowed.includes(k)||typeof input[k]!=='string'&&!(k==='threshold'&&typeof input[k]==='number')))return reply({error:'Check input fields'},400)
  const result=await infer(input)
  return reply({...result,provider:model})
 }catch(e){
  if(e.message?.startsWith('Unclear match'))return reply({error:e.message},422)
  return reply({error:'Unable to run. Check the input and try again.'},422)
 }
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

async function infer({question,data,filter_column,filter_value}){
  const cols=parseCSV(data)[0]
  const parts=question.trim().replace(/\?$/,'').split(/\s+(?:by|per|for each|grouped by)\s+/i)
  if(cols.length>24 || !cols.every(x=>/^[a-z]\w{0,49}$/i.test(x)) ||
    question.length>160 || parts.length>2 || /\b(where|only|excluding|except|since|before|after|and|over|under|filter|greater|less|median|distinct)\b|[<>=]/i.test(question))
    throw Error('Use one aggregate and optional grouping. No filters.')
  const match=parts[0].match(/^(?:show me |what is the |show |give me )?(total|sum|average|avg|mean|minimum|min|maximum|max|count|highest|lowest|largest|smallest)\s+(?:of )?(.+)$/i)
  if(!match)throw Error('Try “total sales by town”.')
  const op=match[1].toLowerCase(), key=match[2]
  const exact=term=>cols.find(c=>c.toLowerCase()===term.toLowerCase())
  const needModel=(op!=='count'&&!exact(key))||(parts[1]&&!exact(parts[1]))
  const mapping=[]
  const vectors=needModel&&await embed([...cols,key,parts[1]||key].map(x=>x.replaceAll('_',' ')))
  function resolve(term,i){
    if(exact(term))return exact(term)
    const ranking=cols.map((column,j)=>({column,score:vectors[i].reduce((s,v,k)=>s+v*vectors[j][k],0)})).sort((a,b)=>b.score-a.score)
    const best=ranking[0]
    if(best.score<0.22||best.score-(ranking[1]?.score??-1)<0.035)
      throw Error('Unclear match for “'+term+'”. Try an exact column: '+ranking.slice(0,3).map(x=>x.column).join(', '))
    mapping.push({term,...best})
    return best.column
  }
  const metric=op==='count'?'rows':resolve(key,cols.length)
  const group=parts[1]?' by '+resolve(parts[1],cols.length+1):''
  const operation=({highest:'max',largest:'max',lowest:'min',smallest:'min'})[op]||op
  const result=calculate({data,filter_column,filter_value,question:operation+' '+metric+group})
  return {...result,model:needModel?'BGE Small':'Exact match · no inference',mapping,question}
}

}}
