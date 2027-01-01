(function(root){
  'use strict';
  const labels=[
    [/^ACCEPT_PROPOSAL:/i,'Offer accepted','success'],
    [/^REJECT_PROPOSAL:/i,'Offer not selected','neutral'],
    [/^REFUSE:/i,'Offer declined','neutral'],
    [/^(NEW CFP:|CFP\b)/i,'Request for bids','request'],
    [/^PROPOSE:/i,'Bid submitted','bid'],
    [/^REQUEST:/i,'Order request','request'],
    [/^WITHDRAWAL:|recovery timed out|unfulfilled/i,'Exception','warning'],
    [/^Demand:/i,'Customer purchase','request'],
    [/reorder point.*ordered/i,'Replenishment order','request'],
    [/no additional order/i,'Stock check','neutral'],
    [/order fulfilled|restocked|delivery confirmed/i,'Delivery / restock','success'],
    [/dispatched/i,'Shipment dispatched','success'],
    [/production batch complete/i,'Production complete','success'],
    [/committed|route selected|replacement commitment/i,'Commitment','success'],
    [/shortage|recovery pending|waiting|sourcing pending/i,'Waiting / recovery','warning'],
    [/reserved|received|receipt|stock/i,'Inventory update','neutral']
  ];
  function classify(message){const match=labels.find(([pattern])=>pattern.test(message));return {label:match?.[1]||'Agent update',tone:match?.[2]||'neutral'};}
  const roleColors={'Customer':'customer','Retailer':'retailer','Coordinator':'coordinator','Supplier':'supplier','Factory':'factory','Warehouse':'warehouse'};
  const roleClass=role=>roleColors[role]||'other';
  const agentRoles=['Retailer','Coordinator','Supplier','Factory','Warehouse'];
  function participantLabel(name){return name==='Customer'?'Customer (external demand)':name;}
  function filterMessages(records,agent='',direction='both'){
    if(!agent)return records.slice();
    return records.filter(e=>direction==='sent'?e.sender===agent:direction==='received'?e.recipient===agent:e.sender===agent||e.recipient===agent);
  }
  function createBuffer(after=0,limit=400){
    let cursor=after,total=0,records=[];const counts=Object.fromEntries(agentRoles.map(role=>[role,0])),received=Object.fromEntries(agentRoles.map(role=>[role,0]));
    return {add(events){let added=0;for(const event of [...events].sort((a,b)=>a.seq-b.seq)){
      if(!Number.isSafeInteger(event.seq)||event.seq<=cursor)continue;
      cursor=event.seq;records.push(event);total++;added++;if(Object.hasOwn(counts,event.sender)&&Object.hasOwn(received,event.recipient)){counts[event.sender]++;received[event.recipient]++;}
    }if(records.length>limit)records=records.slice(-limit);return added;},get records(){return records.slice();},get total(){return total;},get sentCounts(){return {...counts};},get receivedCounts(){return {...received};}};
  }
  function create(panel,{onToggle}){
    const q=s=>panel.querySelector(s),list=q('#sim-message-list'),latest=q('#sim-latest'),filter=q('#sim-agent-filter'),direction=q('#sim-direction-filter');
    const pinKey='supplychain-monitor-pinned';
    function pinned(){try{return localStorage.getItem(pinKey)==='true';}catch{return false;}}
    function remember(value){try{localStorage.setItem(pinKey,String(value));}catch{}}
    let buffer=null, running=false, online=true, pending=false, error='',selectedSeq=null,internalOnly=false,context='Live workspace messages since you started this simulation.';
    const element=(tag,cls,text)=>{const el=document.createElement(tag);if(cls)el.className=cls;if(text!==undefined)el.textContent=text;return el;};
    function role(name){return element('span','sim-role sim-role--'+roleClass(name),participantLabel(name));}
    function flow(e){const line=element('div','sim-flow');line.append(role(e.sender),element('span','sim-arrow','→'),role(e.recipient));return line;}
    function card(e,featured=false){
      const kind=classify(e.message),article=element('article','sim-message'+(featured?' sim-message-featured':''));
      const meta=element('div','sim-message-meta'),stamp=new Date(e.at);meta.append(element('span','sim-kind sim-kind--'+kind.tone,kind.label),element('span','sim-time',`#${e.seq} · ${Number.isNaN(stamp.getTime())?'':stamp.toLocaleTimeString()}${e.order_id?' · '+e.order_id:' · Market / workspace'}`));
      article.append(meta,flow(e),element('p','sim-message-text',e.message));return article;
    }
    function status(){
      q('#sim-status').textContent=pending?'Updating…':!online?'Disconnected':running?'Simulation running':'Simulation paused';
      q('#sim-status').dataset.state=!online?'offline':running?'running':'paused';
      q('#sim-toggle').textContent=running?'Pause simulation':'Resume simulation';q('#sim-toggle').disabled=pending||!online;
      // While the simulation is running, the communication panel stays docked.
      q('#sim-close').hidden=running||pending;
      q('#sim-error').textContent=error;q('#sim-error').hidden=!error;
    }
    function matchingRecords(records){
      const source=internalOnly?records.filter(e=>agentRoles.includes(e.sender)&&agentRoles.includes(e.recipient)):records;
      return filterMessages(source,filter.value,direction.value);
    }
    function renderVolume(){
      const sent=buffer?.sentCounts||{},received=buffer?.receivedCounts||{};
      const largest=Math.max(1,...agentRoles.map(role=>(sent[role]||0)+(received[role]||0)));
      q('#sim-volume-bars').replaceChildren(...agentRoles.map(name=>{
        const outgoing=sent[name]||0,incoming=received[name]||0,n=outgoing+incoming;
        const row=element('button','sim-volume-row'),track=element('span','sim-volume-track');
        const sendBar=element('span','sim-volume-fill sim-volume-sent'),receiveBar=element('span','sim-volume-fill sim-volume-received');
        row.type='button';row.title=name+': '+outgoing+' sent, '+incoming+' received, '+n+' internal messages. Show internal messages.';
        sendBar.style.width=(100*outgoing/largest)+'%';receiveBar.style.width=(100*incoming/largest)+'%';track.append(sendBar,receiveBar);
        row.append(element('span','sim-volume-name',name),track,element('span','sim-volume-number sim-volume-sent-number',outgoing.toLocaleString()),element('span','sim-volume-number sim-volume-received-number',incoming.toLocaleString()),element('b','sim-volume-count',n.toLocaleString()));
        row.addEventListener('click',()=>{filter.value=name;direction.value='both';internalOnly=true;selectedSeq=null;list.scrollTop=0;render();});
        return row;
      }));
    }
    function render(){
      if(panel.hidden)return;
      const records=buffer?.records||[],total=buffer?.total||0;
      const names=[...new Set([...agentRoles,...records.flatMap(e=>[e.sender,e.recipient]).filter(n=>n==='Customer')])].sort();
      const selected=filter.value;filter.replaceChildren(new Option('All communication',''),...names.map(n=>new Option(participantLabel(n),n)));filter.value=names.includes(selected)?selected:'';
      direction.disabled=!filter.value;if(!filter.value)direction.value='both';
      const visible=matchingRecords(records);
      q('#sim-filter-caption').textContent=filter.value?visible.length.toLocaleString()+(internalOnly?' internal messages':' matching messages')+' · Newest first':'Newest first · Select an agent to filter by direction.';
      renderVolume();
      q('#sim-count').textContent=total.toLocaleString();q('#sim-orders').textContent=new Set(records.map(e=>e.order_id).filter(Boolean)).size.toLocaleString();
      q('#sim-context').textContent=context+(total>records.length?` Showing the latest ${records.length} messages.`:'');
      let index=selectedSeq===null?visible.length-1:visible.findIndex(e=>e.seq===selectedSeq);
      if(index<0&&visible.length){selectedSeq=null;index=visible.length-1;}
      q('#sim-feature-title').textContent=selectedSeq===null?'Latest message':'Reviewing message';
      q('#sim-step-status').textContent=visible.length?`${index+1} of ${visible.length}`:'No messages';
      q('#sim-prev').disabled=index<=0;q('#sim-next').disabled=index<0||index>=visible.length-1;q('#sim-follow').disabled=selectedSeq===null;
      latest.replaceChildren(visible.length?card(visible[index],true):element('p','sim-empty',filter.value?'No matching message yet.':running?'Waiting for the next real agent message…':'Start or resume the simulation to receive messages.'));
      const atTop=list.scrollTop<25,oldHeight=list.scrollHeight,oldTop=list.scrollTop;
      list.replaceChildren(...visible.slice().reverse().map(e=>card(e)));
      if(!visible.length)list.append(element('p','sim-empty',filter.value?'No matching messages for this filter yet.':'New messages will appear here automatically.'));
      list.scrollTop=atTop?0:Math.max(0,oldTop+list.scrollHeight-oldHeight);
      status();
    }
    function open(){panel.hidden=false;document.body.classList.add('sim-monitor-visible');remember(true);render();}
    function showRecent(recent=[]){if(!buffer){buffer=createBuffer();buffer.add(recent);context='Recent workspace messages and new live communication.';}open();}
    q('#sim-close').addEventListener('click',()=>{if(running||pending)return;panel.hidden=true;document.body.classList.remove('sim-monitor-visible');remember(false);});
    function step(delta){const visible=matchingRecords(buffer?.records||[]);const index=selectedSeq===null?visible.length-1:visible.findIndex(e=>e.seq===selectedSeq);const next=visible[index+delta];if(next){selectedSeq=next.seq;render();}}
    q('#sim-prev').addEventListener('click',()=>step(-1));q('#sim-next').addEventListener('click',()=>step(1));q('#sim-follow').addEventListener('click',()=>{selectedSeq=null;render();});
    filter.addEventListener('change',()=>{internalOnly=false;selectedSeq=null;list.scrollTop=0;render();});
    direction.addEventListener('change',()=>{selectedSeq=null;list.scrollTop=0;render();});
    q('#sim-toggle').addEventListener('click',()=>onToggle(!running));
    return {
      begin(after){buffer=createBuffer(after);selectedSeq=null;context='Live workspace messages since you started this simulation.';error='';pending=true;list.scrollTop=0;open();},
      open:showRecent,
      add(events){if(buffer?.add(events))render();},
      update(state){if(typeof state.running==='boolean')running=state.running;if(typeof state.online==='boolean')online=state.online;if(typeof state.pending==='boolean')pending=state.pending;if(state.error!==undefined)error=state.error;
        if(panel.hidden&&(running||pinned())&&Array.isArray(state.recent))showRecent(state.recent);
        if(!panel.hidden){status();if(!buffer?.total)render();}}
    };
  }
  const api={classify,createBuffer,create,agentRoles,participantLabel,filterMessages};if(typeof module==='object'&&module.exports)module.exports=api;else root.SimulationMonitor=api;
})(typeof globalThis!=='undefined'?globalThis:this);
