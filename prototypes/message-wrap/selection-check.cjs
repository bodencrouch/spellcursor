const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(require('node:path').join(__dirname, 'index.html'), 'utf8');
const source = html.split('// MODEL START:')[1].split('\n').slice(1).join('\n').split('// MODEL END')[0];
vm.runInThisContext(source);
let s = {selected: [], anchor: 0, cursor: 0};
s = choose(s, 3);
s = choose(s, 6, {toggle: true});
assert.deepEqual(s, {selected: [3,6], anchor: 6, cursor: 6});
s = choose(s, 3, {toggle: true});
assert.deepEqual(s.selected, [6]);
s = choose(s, 2, {shift: true});
assert.deepEqual(s.selected, [2,3]);
assert.equal(s.anchor, 3);
s = choose(s, 0, {shift: true});
assert.deepEqual(s.selected, [0,1,2,3]);
s = choose(s, 2, {shift: true});
assert.deepEqual(s.selected, [2,3]);
s = choose(s, 7, {toggle: true});
s = choose(s, 5, {toggle: true, shift: true});
assert.deepEqual(s.selected, [2,3,5,6,7]);
assert.equal(s.anchor, 7);
assert.deepEqual(groups(s.selected), [[2,3],[5,6,7]]);
const before = snapshot(s, {x:20,y:150}, true, true);
s = choose(s, 0, {focusOnly: true});
assert.equal(s.cursor, 0);
assert.equal(s.anchor, 7);
assert.deepEqual(s.selected, before.state.selected);
s = {...s, selected: range(0,7)};
assert.deepEqual(s.selected, [0,1,2,3,4,5,6,7]);
s = choose(s, 1);
s = before.state;
assert.deepEqual(s, {selected:[2,3,5,6,7],anchor:7,cursor:5});
assert.deepEqual(before.rest, {x:20,y:150});
assert.equal(before.large, true);
assert.equal(before.reading, true);
console.log('Selection checks passed: toggle, reverse/shrink, additive, focus-only, all, runs, snapshot restoration.');
const samples=Array.from({length:2000},(_,id)=>({id,author:id===3?'=SUM(A1)':'Synthetic author',time:'10:42 AM',text:id===3?'Quotes " and commas,\n<script>alert(1)</script> & Ω':'Sample '+id}));
let captured=captureSelection([1999,3,1000],samples,new Map());
assert.deepEqual([...captured.keys()],[3,1000,1999]);
const retained=captured.get(3);samples[3]={...samples[3],text:'changed after capture'};
captured=captureSelection([3,1000,1999],samples,captured);
assert.equal(captured.get(3),retained);
const exact=[...captured.values()];
assert.deepEqual(JSON.parse(exportRecords(exact,'json')).messages,exact);
assert.equal(exportRecords(exact,'txt'),exact.map(r=>r.text).join('\n\n'));
const htmlExport=exportRecords(exact,'html');
assert.ok(htmlExport.includes('&lt;script&gt;alert(1)&lt;/script&gt; &amp; Ω'));
assert.ok(!htmlExport.includes('<script>'));
const csv=exportRecords(exact,'csv');
assert.ok(csv.includes('"\'=SUM(A1)"'));assert.ok(csv.includes('Quotes "" and commas,'));
assert.equal(csvCell(' \t@SUM(A1)'), '"\' \t@SUM(A1)"');
assert.equal(csvCell('plain Ω'),'"plain Ω"');
assert.equal(captureSelection(range(0,1999),samples,captured).size,2000);
assert.deepEqual(choose({selected:[3],anchor:3,cursor:1999},1997,{shift:true}).selected,range(3,1997));
assert.equal(captureSelection([1999],samples,captured).has(3),false);
new vm.Script(html.split('<script>')[1].split('</script>')[0]);
console.log('Logical selection/export checks passed: stable captured IDs/content, 2,000-item logical ranges, exact TXT/JSON, escaped HTML, quoted/formula-protected CSV.');

assert.ok(exportRecords(exact,'html').includes('10:42 AM'));
assert.equal(cachedHeight(3,false,{3:82},{3:140}),82);
assert.equal(cachedHeight(3,true,{3:82},{3:140}),140);
assert.equal(cachedHeight(3,false,{}, {3:140}),125);
assert.equal(cachedHeight(3,true,{3:82},{}),180);
console.log('State-specific height-cache checks passed: normal/enlarged measurements never cross states.');

const Journal=require('./journal.js');
let serial=0;
const row={conversation:Journal.conversation,messageId:'0',author:'Maya',sourceTime:'10:42 AM',text:'A'};
let journal=Journal.empty();
const observe=(state,rows,ms)=>Journal.observe(state,rows,new Date(ms).toISOString(),()=>String(++serial));
journal=observe(journal,[row],1);
journal=observe(journal,[row],2);
assert.equal(journal.versions.length,1);
journal=observe(journal,[{...row,text:'B'}],3);
journal=observe(journal,[row],4);
assert.deepEqual(journal.versions.map(v=>v.text),['A','B','A']);
journal=observe(journal,[{...row,conversation:'other'}],5);
assert.equal(journal.versions.length,4);
assert.equal(new Set(journal.versions.map(v=>v.versionId)).size,4);
const archive=JSON.stringify({schema:Journal.schema,versions:journal.versions});
const parsed=Journal.validate(archive);
assert.deepEqual(Journal.merge(Journal.empty(),parsed).versions,journal.versions);
assert.deepEqual(Journal.merge(journal,parsed).versions,journal.versions);
assert.throws(()=>Journal.merge(journal,[{...parsed[0],text:'conflict'}]),/Conflicting/);
assert.equal(journal.versions[0].text,'A');
for(const invalid of [null,{}, {schema:'unknown',versions:[]},{schema:Journal.schema,versions:[{...parsed[0],text:2}]},{schema:Journal.schema,versions:[{...parsed[0],observedAt:'yesterday'}]},{schema:Journal.schema,versions:[parsed[0],parsed[0]]}])assert.throws(()=>Journal.validate(JSON.stringify(invalid)));
assert.throws(()=>Journal.validate('x'.repeat(10*1024*1024+1)),/10 MB/);
assert.deepEqual(Journal.empty().versions,[]);
assert.equal(Journal.empty().enabled,false);
console.log('Journal checks passed: explicit off default, unchanged dedup, A/B/A history, conversation scopes, exact archive roundtrip, idempotent merge, conflicts and invalid import rejection.');

const bigVersions=Array.from({length:105},(_,i)=>({...parsed[0],versionId:'big-'+i,text:'Ω'.repeat(100000)}));
const parts=Journal.parts(bigVersions);
assert.ok(parts.length>1);
let restored=Journal.empty();
for(const part of parts){assert.ok(Buffer.byteLength(part)<=10*1024*1024);restored=Journal.merge(restored,Journal.validate(part))}
assert.deepEqual(restored.versions,bigVersions);
assert.equal(new Set(restored.versions.map(v=>v.versionId)).size,105);
const many=Array.from({length:30001},(_,i)=>({...parsed[0],versionId:'count-'+i}));
assert.deepEqual(Journal.parts(many).map(p=>Journal.validate(p).length),[30000,1]);
assert.deepEqual(Journal.validate(Journal.parts([])[0]),[]);
console.log('Archive partition checks passed: UTF-8 byte limit, count limit, all parts validate and union restores every original version exactly once.');

// Execute the actual browser queue controller against an asynchronous transaction stub.
(async()=>{
 const queue=[{kind:'import',versions:[parsed[0]]},{kind:'import',versions:[{...parsed[0],text:'conflicting queued import'}]},{kind:'toggle',enabled:true}];
 let stored=Journal.empty();const notices={textContent:''};
 const context={Journal,crypto:require('node:crypto').webcrypto,journalBusy:false,journalReady:true,journalError:'',pendingJournal:queue,journalState:stored,backupUI(){},observeViewport(){},document:{querySelector(){return notices}},journalDB:{transaction(){
  const tx={error:null,objectStore(){return {get(){const request={};queueMicrotask(()=>{request.result=stored;request.onsuccess()});return request},put(value){queueMicrotask(()=>{stored=value;tx.oncomplete()})}}},abort(){queueMicrotask(()=>tx.onabort())}};return tx;
 }}};
 vm.createContext(context);
 vm.runInContext(html.slice(html.indexOf('function applyJournal('),html.indexOf('\nfunction observeViewport('))+'\nflushJournal();',context);
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(queue.length,0);assert.equal(context.journalError,'');assert.equal(stored.enabled,true);assert.deepEqual(stored.versions,[parsed[0]]);assert.match(notices.textContent,/Import rejected/);
 console.log('Actual queue controller check passed: conflicting queued import is rejected alone, subsequent settings commit, prior archive remains intact.');
})().catch(error=>{console.error(error);process.exitCode=1});

const future={...row,text:'Imported future',versionId:'future',observedAt:'2099-01-01T00:00:00.000Z'};
const live=observe(Journal.empty(),[row],100);
const imported=Journal.merge(live,[future]);
assert.equal(observe(imported,[row],101).versions.length,2);
console.log('Imported future history cannot displace a live observation head.');

const visibleRect={top:0,bottom:100,left:0,right:100};
const viewportCheck={Journal,journalReady:true,journalState:{...imported,enabled:true},document:{hidden:false},
 conversation:{getBoundingClientRect:()=>visibleRect},messages:new Map([[0,{getBoundingClientRect:()=>visibleRect}]]),
 records:[{author:row.author,time:row.sourceTime,text:row.text}],innerHeight:100,innerWidth:100,
 pendingJournal:[],lastObservation:0,queueJournal(op){viewportCheck.pendingJournal.push(op)}};
vm.createContext(viewportCheck);
vm.runInContext(html.slice(html.indexOf('function observeViewport('),html.indexOf('\nbackupToggle.addEventListener'))+'\nobserveViewport();',viewportCheck);
assert.equal(viewportCheck.pendingJournal.length,0);
viewportCheck.records[0].text=future.text;
vm.runInContext('observeViewport()',viewportCheck);
assert.equal(viewportCheck.pendingJournal.length,1);
assert.equal(viewportCheck.pendingJournal[0].rows[0].text,future.text);
console.log('Actual viewport observer follows live heads after future imports.');

// Deliver a delayed IndexedDB response after an edit has already been queued.
let opening, reading;
const editedRecord={id:0,author:'Maya',time:'10:42 AM',text:'New queued edit'};
const startup={Journal,records:[editedRecord],pendingJournal:[{kind:'source',id:0,record:editedRecord}],
 messages:new Map(),journalReady:false,journalDB:null,journalState:Journal.empty(),journalError:'',
 backupUI(){},render(){},flushJournal(){},indexedDB:{open(){opening={};return opening}}};
vm.createContext(startup);
vm.runInContext(html.slice(html.indexOf("try{const request=indexedDB.open("),html.indexOf("\nwindow.addEventListener('beforeunload'")),startup);
opening.result={transaction(){return {objectStore(){return {get(){reading={};return reading}}}}}};
opening.onsuccess();
reading.result={...Journal.empty(),sources:{0:{...editedRecord,text:'Old persisted edit'}}};
reading.onsuccess();
assert.equal(startup.records[0].text,'New queued edit');
assert.equal(startup.journalReady,true);
console.log('Delayed storage startup preserves pending source edits.');
