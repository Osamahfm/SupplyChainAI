"use strict";
let networkCanvas, frame, flight, latestMessage, flightQueue=[];
let feedOnline=false, polling=false;
const reducedMotion=matchMedia("(prefers-reduced-motion: reduce)");
function storeEvents(events){
  const ids=new Set(myOrders().map(order=>order.id));
  return events.filter(e=>ids.has(e.order_id) ||
    (sameStore("Freshway Market") && !e.order_id && e.sender==="Customer" && e.recipient==="Retailer"));
}
function paintFeed(){
  if(!networkCanvas?.isConnected)return;
  const event=flight?.event || latestMessage;
  const status=document.querySelector("#feed-status");
  const caption=document.querySelector("#feed-caption");
  status.textContent=!feedOnline?"Connecting":flight?"● Transmitting":"● Listening";
  status.classList.toggle("transmitting",!!flight);
  if(event){
    const line=document.createElement("strong");
    line.textContent=event.sender+" → "+event.recipient;
    const meta=document.createElement("span");
    meta.textContent=(flight?"Live message":"Last message")+" · #"+event.seq+" · "+new Date(event.at).toLocaleTimeString();
    const text=document.createElement("p");text.textContent=event.message;
    caption.replaceChildren(meta,line,text);
    if(event.order_id){
      const link=document.createElement("a");link.className="link";link.href="#orders/"+encodeURIComponent(event.order_id);
      link.textContent=event.order_id;caption.append(link);
    }
  }else caption.textContent="Listening for agent messages. Start the simulation or order products manually.";
}
function animateFeed(timestamp){
  if(!networkCanvas?.isConnected){frame=null;return;}
  if(!flight && flightQueue.length){
    flight={event:flightQueue.shift(),start:timestamp};
    paintFeed();
  }
  if(!flight){drawNetwork(networkCanvas);frame=null;return;}
  const duration=flightQueue.length>8?420:1250;
  const progress=Math.min(1,(timestamp-flight.start)/duration);
  drawNetwork(networkCanvas,flight.event,reducedMotion.matches?1:progress);
  if(progress>=1){latestMessage=flight.event;flight=null;paintFeed();}
  frame=requestAnimationFrame(animateFeed);
}
function attachNetwork(canvas){
  networkCanvas=canvas;
  if(!flight && !flightQueue.length)latestMessage=storeEvents(db.events)[0] || null;
  paintFeed();
  resizeMap=new ResizeObserver(()=>{if(!frame)drawNetwork(canvas);});
  resizeMap.observe(canvas);
  drawNetwork(canvas,flight?.event,1);
  if(!frame && (flight||flightQueue.length))frame=requestAnimationFrame(animateFeed);
}
function queueMessages(events){
  if(document.hidden || !networkCanvas?.isConnected){
    flightQueue=[];flight=null;latestMessage=events.at(-1);return;
  }
  flightQueue.push(...events);
  if(!frame)frame=requestAnimationFrame(animateFeed);
}
async function pollFeed(){
  if(polling||document.hidden)return;
  if(feedCursor===null){await refresh();return;}
  polling=true;
  try{
    const response=await request("/api/feed?after="+feedCursor);
    feedOnline=true;signal(true);
    if(response.events.length){
      feedCursor=response.events.at(-1).seq;
      await refresh();
      const relevant=storeEvents(response.events);
      if(relevant.length)queueMessages(relevant);
    }else if(!flight)paintFeed();
  }catch(error){feedOnline=false;signal(false);paintFeed();}
  finally{polling=false;}
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden)pollFeed();});
window.addEventListener("DOMContentLoaded",()=>{setInterval(pollFeed,750);});
