const assert=require('node:assert/strict'), vm=require('node:vm');
function harness(){
 let now=0,next=1,timers=new Map(),focused=true;
 const target=()=>{const listeners=new Map();return{addEventListener(k,fn){if(!listeners.has(k))listeners.set(k,new Set());listeners.get(k).add(fn)},removeEventListener(k,fn){listeners.get(k)?.delete(fn)},emit(k){listeners.get(k)?.forEach(fn=>fn({type:k}));},count(){return [...listeners.values()].reduce((a,s)=>a+s.size,0)}}};
 const document={...target(),hidden:false,hasFocus:()=>focused},window=target();
 const c=vm.createContext({document,window,Date:{now:()=>now},setTimeout(fn,delay){const id=next++;timers.set(id,{fn,at:now+delay});return id},clearTimeout(id){timers.delete(id)},console,DOMException,Intl});
 async function tick(ms){let end=now+ms;while(true){let due=[...timers].filter(([id,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;now=due[1].at;timers.delete(due[0]);due[1].fn();for(let i=0;i<12;i++)await Promise.resolve();}now=end;}
 const hide=()=>{document.hidden=true;document.emit('visibilitychange')};const show=()=>{document.hidden=false;document.emit('visibilitychange')};const blur=()=>{focused=false;window.emit('blur')};const focus=()=>{focused=true;window.emit('focus')};
 return {c,document,window,hide,show,blur,focus,tick,pending:()=>timers.size,advance:ms=>{now+=ms}};
}
function testDw(source){
 const h=harness();vm.runInContext(source.replaceAll('export ',''),h.c);let wake=0;h.c.callback=()=>wake++;vm.runInContext('onForeground(callback)',h.c);
 assert.equal(vm.runInContext('isForeground()',h.c),true);h.hide();assert.equal(vm.runInContext('isForeground()',h.c),false);h.show();h.focus();assert.equal(wake,1);
 h.blur();assert.equal(vm.runInContext('isForeground()',h.c),false);h.focus();assert.equal(wake,2);h.advance(60000);assert.equal(vm.runInContext('isForeground()',h.c),false);h.document.emit('keydown');assert.equal(wake,3);h.document.emit('pointerdown');assert.equal(wake,3);assert.equal(h.pending(),0);
 console.log('PASS DealWatch activity gate: hidden/blur/idle pause, one wake per transition, no polling timer');
}
async function testDwWatch(gate,source){
 const h=harness();const calls=[],elements=new Map();
 const element=()=>({value:'',textContent:'',hidden:false,disabled:false,replaceChildren(){},append(){},setAttribute(){},addEventListener(){},querySelector(){return element()},reset(){}});
 h.document.getElementById=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id)};h.document.createElement=element;
 h.c.fetch=async(path,opts)=>{calls.push(path);return {ok:true,status:200,json:async()=>[]}};
 vm.runInContext(gate.replaceAll('export ','')+'\n'+source.replace(/^import .*;\n/gm,'').replaceAll('export ',''),h.c);
 const flush=async()=>{for(let i=0;i<25;i++)await Promise.resolve()};
 h.hide();vm.runInContext("watchlist.connect(async()=> 'test-token','user1')",h.c);await flush();assert.equal(calls.length,0);
 h.show();h.focus();await flush();assert.deepEqual(calls,['/api/watches','/api/alerts']);
 h.document.emit('pointerdown');h.window.emit('focus');await flush();assert.equal(calls.length,2);
 h.blur();h.focus();await flush();assert.equal(calls.length,4);
 h.advance(60000);h.document.emit('keydown');await flush();assert.equal(calls.length,6);
 h.hide();vm.runInContext("watchlist.disconnect()",h.c);h.show();await flush();assert.equal(calls.length,6);
 console.log('PASS DealWatch watchlist: hidden connect defers reads, focus/idle resume refresh once, signed-out no API');
}

const fs=require('node:fs'), root=__dirname+'/../dealwatch/static/';
(async()=>{const gate=fs.readFileSync(root+'foreground.js','utf8'), watch=fs.readFileSync(root+'watchlist.js','utf8');testDw(gate);await testDwWatch(gate,watch);new Function(fs.readFileSync(root+'sign_in.js','utf8').replace(/^import .*;\n/gm,''));console.log('PASS app auth module syntax');})().catch(e=>{console.error(e);process.exitCode=1});
