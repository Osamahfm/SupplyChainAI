const {test}=require('node:test');
const assert=require('node:assert/strict');
const {classify,createBuffer,create,agentRoles,participantLabel}=require('./web/simulation-monitor.js');
test('external customer demand is not an intelligent agent',()=>{
  assert.deepEqual(agentRoles,['Retailer','Coordinator','Supplier','Factory','Warehouse']);
  assert.equal(participantLabel('Customer'),'Customer (external demand)');
  assert.equal(participantLabel('Retailer'),'Retailer');
});
test('plain-English communication labels preserve distinct negotiation outcomes',()=>{
  for(const [raw,expected] of [
    ['REQUEST: Retailer ordered 12 units.','Order request'],['CFP: submit independently priced offers','Request for bids'],
    ['NEW CFP: 10 replacement units','Request for bids'],['PROPOSE: Supplier A offers 10 units','Bid submitted'],
    ['ACCEPT_PROPOSAL: Supplier A','Offer accepted'],['REJECT_PROPOSAL: Supplier B not selected','Offer not selected'],
    ['REFUSE: cannot cover local costs','Offer declined'],['WITHDRAWAL: Supplier A canceled','Exception'],
    ['Demand: 3 x Milk 1 L. Sold 3','Customer purchase'],['Production batch complete','Production complete'],
    ['Dispatched via Carrier A','Shipment dispatched'],['Order fulfilled.','Delivery / restock']
  ]) assert.equal(classify(raw).label,expected);
});
test('session starts after existing ledger events, orders messages and ignores duplicate polls',()=>{
  const b=createBuffer(10);b.add([{seq:12,message:'bid'},{seq:9,message:'existing'},{seq:11,message:'request'}]);
  b.add([{seq:12,message:'duplicate'},{seq:13,message:'award'}]);
  assert.deepEqual(b.records.map(e=>e.seq),[11,12,13]);assert.equal(b.total,3);
});
test('long live sessions retain a bounded timeline while keeping the actual received message count',()=>{
  const b=createBuffer(0,3);b.add([1,2,3,4,5].map(seq=>({seq})));assert.deepEqual(b.records.map(e=>e.seq),[3,4,5]);assert.equal(b.total,5);
});
test('starting or restoring a running simulation keeps a non-modal panel pinned; pause permits hiding',()=>{
  class Element{
    constructor(){this.hidden=false;this.value='';this.dataset={};this.style={};this.listeners={};this.scrollTop=0;this.scrollHeight=0;this.children=[];}
    addEventListener(name,fn){this.listeners[name]=fn;}
    replaceChildren(...children){this.children=children;}
    append(...children){this.children.push(...children);}
  }
  const previous={document:global.document,localStorage:global.localStorage,Option:global.Option};
  const classes=new Set(),preferences=new Map();
  global.document={createElement:()=>new Element(),body:{classList:{add:x=>classes.add(x),remove:x=>classes.delete(x)}}};
  global.localStorage={setItem:(k,v)=>preferences.set(k,v),getItem:k=>preferences.get(k)};
  global.Option=class{constructor(text,value){this.text=text;this.value=value;}};
  function makePanel(){const p=new Element(),nodes=new Map();p.hidden=true;p.querySelector=s=>{if(!nodes.has(s))nodes.set(s,new Element());return nodes.get(s);};return p;}
  try{
    const panel=makePanel(),monitor=create(panel,{onToggle:()=>{}});
    monitor.begin(5);assert.equal(panel.hidden,false);assert.ok(classes.has('sim-monitor-visible'));
    monitor.update({running:true,pending:false});assert.equal(panel.querySelector('#sim-close').hidden,true);
    panel.querySelector('#sim-close').listeners.click();assert.equal(panel.hidden,false);
    monitor.add([{seq:6,sender:'Retailer',recipient:'Coordinator',message:'REQUEST: stock'}]);
    assert.equal(panel.querySelector('#sim-count').textContent,'1');
    assert.equal(panel.querySelector('#sim-volume-bars').children.length,5);
    monitor.add([{seq:7,sender:'Coordinator',recipient:'Retailer',message:'ACCEPT_PROPOSAL: award'},{seq:8,sender:'Supplier',recipient:'Coordinator',message:'PROPOSE: offer'}]);
    const agent=panel.querySelector('#sim-agent-filter'),direction=panel.querySelector('#sim-direction-filter'),history=panel.querySelector('#sim-message-list');
    agent.value='Coordinator';agent.listeners.change();direction.value='sent';direction.listeners.change();
    assert.equal(history.children.length,1);assert.equal(panel.querySelector('#sim-step-status').textContent,'1 of 1');
    direction.value='received';direction.listeners.change();assert.equal(history.children.length,2);
    panel.querySelector('#sim-prev').listeners.click();assert.equal(panel.querySelector('#sim-step-status').textContent,'1 of 2');
    monitor.add([{seq:9,sender:'Factory',recipient:'Coordinator',message:'Production complete'}]);assert.equal(history.children.length,3);
    assert.equal(direction.value,'received');
    const coordinatorRow=panel.querySelector('#sim-volume-bars').children[1];assert.equal(coordinatorRow.children[2].textContent,'1');assert.equal(coordinatorRow.children[3].textContent,'3');assert.equal(coordinatorRow.children[4].textContent,'4');coordinatorRow.listeners.click();assert.equal(agent.value,'Coordinator');assert.equal(direction.value,'both');assert.equal(history.children.length,4);
    agent.value='';agent.listeners.change();assert.equal(direction.value,'both');assert.equal(direction.disabled,true);

    const restored=makePanel(),newMonitor=create(restored,{onToggle:()=>{}});
    newMonitor.update({running:true,recent:[{seq:6,sender:'Retailer',recipient:'Coordinator',message:'REQUEST: stock'}]});
    assert.equal(restored.hidden,false);assert.equal(restored.querySelector('#sim-count').textContent,'1');
    newMonitor.update({running:false,pending:false});assert.equal(restored.querySelector('#sim-close').hidden,false);
    restored.querySelector('#sim-close').listeners.click();assert.equal(restored.hidden,true);assert.equal(classes.has('sim-monitor-visible'),false);
    newMonitor.update({running:false,recent:[]});assert.equal(restored.hidden,true);
  }finally{Object.assign(global,previous);}
});
test('agent direction filters distinguish sent, received and all communication',()=>{
 const {filterMessages}=require('./web/simulation-monitor.js');
 const records=[{seq:1,sender:'Retailer',recipient:'Coordinator'},{seq:2,sender:'Coordinator',recipient:'Supplier'},{seq:3,sender:'Supplier',recipient:'Coordinator'},{seq:4,sender:'Coordinator',recipient:'Retailer'},{seq:5,sender:'Customer',recipient:'Retailer'}];
 for(const agent of ['Retailer','Coordinator','Supplier','Factory','Warehouse']){
  assert.deepEqual(filterMessages(records,agent,'sent'),records.filter(e=>e.sender===agent));
  assert.deepEqual(filterMessages(records,agent,'received'),records.filter(e=>e.recipient===agent));
  assert.deepEqual(filterMessages(records,agent,'both'),records.filter(e=>e.sender===agent||e.recipient===agent));
 }
 assert.deepEqual(filterMessages(records,'','sent'),records);
 assert.deepEqual(filterMessages(records,'Coordinator','received').map(e=>e.seq),[1,3]);
});

test('volume counts persist beyond retained history and exclude external customers',()=>{
 const b=createBuffer(2,2);
 b.add([{seq:3,sender:'Coordinator',recipient:'Supplier'},{seq:4,sender:'Supplier',recipient:'Coordinator'},{seq:5,sender:'Coordinator',recipient:'Retailer'},{seq:6,sender:'Customer',recipient:'Retailer'}]);
 b.add([{seq:5,sender:'Coordinator'}]);
 assert.equal(b.records.length,2);assert.equal(b.sentCounts.Coordinator,2);assert.equal(b.sentCounts.Supplier,1);assert.equal(b.sentCounts.Retailer,0);assert.equal(b.sentCounts.Customer,undefined);
 assert.equal(b.total,4);assert.equal(b.receivedCounts.Coordinator,1);assert.equal(b.receivedCounts.Retailer,1);assert.equal(b.receivedCounts.Supplier,1);
 assert.equal(Object.values(b.sentCounts).reduce((a,b)=>a+b,0),Object.values(b.receivedCounts).reduce((a,b)=>a+b,0));
});

test('internal-only volume excludes external interactions while preserving the message ledger',()=>{
 const b=createBuffer();
 b.add([{seq:1,sender:'Customer',recipient:'Retailer'},{seq:2,sender:'Retailer',recipient:'Coordinator'},{seq:3,sender:'Coordinator',recipient:'Supplier'},{seq:4,sender:'Supplier',recipient:'Coordinator'},{seq:5,sender:'Retailer',recipient:'Operator'}]);
 assert.equal(b.total,5);assert.equal(b.records.length,5);
 assert.equal(b.sentCounts.Retailer,1);assert.equal(b.receivedCounts.Retailer,0);
 assert.equal(b.sentCounts.Coordinator+b.receivedCounts.Coordinator,3);
 assert.equal(b.sentCounts.Supplier+b.receivedCounts.Supplier,2);
});
