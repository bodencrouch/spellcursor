// Plain data helpers shared by the browser and the runnable Node check.
const Journal={
 schema:'lens-observed-v1', conversation:'synthetic:weekend-build:v1',
 empty(){return {schema:this.schema,enabled:false,versions:[],sources:{},heads:{}}},
 key(v){return JSON.stringify([v.conversation,v.messageId])},
 same(a,b){return a.author===b.author&&a.sourceTime===b.sourceTime&&a.text===b.text},
 latest(state){
  const latest=new Map(state.versions.map(v=>[this.key(v),v])),byId=new Map(state.versions.map(v=>[v.versionId,v]));
  for(const [key,id] of Object.entries(state.heads||{}))if(byId.has(id))latest.set(key,byId.get(id));
  return latest;
 },
 observe(state,rows,at,uuid){
  const versions=[...state.versions],heads={...state.heads},latest=this.latest(state);
  for(const r of rows){const key=this.key(r),last=latest.get(key);if(!last||!this.same(last,r)){const v={...r,versionId:uuid(),observedAt:at};versions.push(v);latest.set(key,v)}heads[key]=latest.get(key).versionId}
  return {...state,versions,heads};
 },
 validate(text){
  if(typeof text!=='string'||new TextEncoder().encode(text).length>10*1024*1024)throw Error('Archive must be at most 10 MB.');
  const data=JSON.parse(text);if(!data||data.schema!==this.schema||!Array.isArray(data.versions)||data.versions.length>30000)throw Error('Unsupported archive schema or version count.');
  const ids=new Set();const versions=data.versions.map(v=>{
   if(!v||typeof v!=='object')throw Error('Invalid version.');
   for(const key of ['conversation','messageId','versionId','author','sourceTime','text','observedAt'])if(typeof v[key]!=='string'||v[key].length>(key==='text'?100000:500))throw Error('Invalid '+key+'.');
   if(!v.conversation||!v.messageId||!v.versionId||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(v.observedAt)||!Number.isFinite(Date.parse(v.observedAt))||ids.has(v.versionId))throw Error('Invalid or duplicate version identity/time.');
   ids.add(v.versionId);return Object.fromEntries(['conversation','messageId','versionId','author','sourceTime','text','observedAt'].map(k=>[k,v[k]]));
  });return versions;
 },
 parts(versions){
  const prefix=JSON.stringify({schema:this.schema}).slice(0,-1)+',"versions":[',suffix=']}',encode=new TextEncoder(),limit=10*1024*1024;
  const parts=[];let rows=[],bytes=encode.encode(prefix+suffix).length;
  for(const version of versions){const row=JSON.stringify(version),size=encode.encode(row).length;
   if(rows.length&&(rows.length===30000||bytes+1+size>limit)){parts.push(prefix+rows.join(',')+suffix);rows=[];bytes=encode.encode(prefix+suffix).length}
   if(bytes+size>limit)throw Error('A single version exceeds the archive part limit.');
   bytes+=size+(rows.length?1:0);rows.push(row);
  }
  if(rows.length||!parts.length)parts.push(prefix+rows.join(',')+suffix);return parts;
 },
 rejectedImport(op,error){return op.kind==='import'&&error?.code==='ARCHIVE_CONFLICT'},
 merge(state,versions){
  const known=new Map(state.versions.map(v=>[v.versionId,v]));
  for(const v of versions){const old=known.get(v.versionId);if(old&&['conversation','messageId','versionId','author','sourceTime','text','observedAt'].some(k=>old[k]!==v[k]))throw Object.assign(Error('Conflicting version ID; archive was not imported.'),{code:'ARCHIVE_CONFLICT'});known.set(v.versionId,v)}
  return {...state,versions:[...known.values()].sort((a,b)=>a.observedAt.localeCompare(b.observedAt))};
 }
};
if(typeof module!=='undefined')module.exports=Journal;
