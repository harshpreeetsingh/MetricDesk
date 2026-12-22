let encoder
async function embed(texts){
  if(!encoder){
    const {pipeline,env}=await import('https://cdn.jsdelivr.net/npm/@xenova/transformers@2.17.2/dist/transformers.min.js')
    env.allowLocalModels=false
    env.backends.onnx.wasm.numThreads=1
    encoder=await pipeline('feature-extraction','Xenova/all-MiniLM-L6-v2')
  }
  const vectors=[]
  for(let i=0;i<texts.length;i+=8){
    const batch=await encoder(texts.slice(i,i+8),{pooling:'mean',normalize:true})
    vectors.push(...batch.tolist())
  }
  return vectors
}
function nearest(query,choices){
  const scores=choices.map(v=>v.reduce((s,x,i)=>s+x*query[i],0))
  return scores.indexOf(Math.max(...scores))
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
  return {...result,model:needModel?'MiniLM':'Exact match · no inference',mapping,question}
}
