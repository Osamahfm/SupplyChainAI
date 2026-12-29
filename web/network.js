/* Live order messages between the three operational roles. */
function drawNetwork(canvas, message = null, progress = 0) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width || !height) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== Math.round(width * ratio)) canvas.width = Math.round(width * ratio);
  if (canvas.height !== Math.round(height * ratio)) canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(1,0,0,1,0,0);
  ctx.clearRect(0,0,canvas.width,canvas.height);
  const scale = Math.min(width / 600, height / 270);
  ctx.setTransform(ratio * scale, 0, 0, ratio * scale,
    ratio * (width - 600 * scale) / 2, ratio * (height - 270 * scale) / 2);
  const nodes = {
    Retailer: [100, 65, "Cost & stockouts"],
    Coordinator: [300, 65, "Award contracts"],
    Supplier: [500, 65, "Sales revenue"],
    Factory: [100, 200, "Production profit"],
    Warehouse: [300, 200, "Storage cost"],
    Carrier: [500, 200, "Transport profit"]
  };
  for (const [from, to] of [["Retailer","Coordinator"], ["Coordinator","Supplier"], ["Factory","Coordinator"], ["Coordinator","Warehouse"], ["Coordinator","Carrier"], ["Factory","Warehouse"], ["Warehouse","Carrier"]]) {
    const [x,y] = nodes[from], [tx,ty] = nodes[to];
    ctx.beginPath();
    ctx.moveTo(x,y);
    ctx.lineTo(tx,ty);
    ctx.strokeStyle = "#56766a";
    ctx.stroke();
  }
  for (const [name,[x,y,task]] of Object.entries(nodes)) {
    ctx.save();
    ctx.translate(x,y);
    ctx.strokeStyle = message?.recipient === name ? "#b5ffda" : "#80aa9b";
    ctx.lineWidth = 1;
    function face(points, color) {
      ctx.beginPath();
      points.forEach(([px,py],i) => i ? ctx.lineTo(px,py) : ctx.moveTo(px,py));
      ctx.closePath();
      ctx.fillStyle = color;
      ctx.fill();
      ctx.stroke();
    }
    if (name === "Retailer") {
      face([[-28,-22],[28,-22],[28,10],[-28,10]], "#546e64");
      ctx.fillStyle="#b9decf"; ctx.fillRect(-22,-10,25,15); ctx.fillRect(10,-10,12,20);
      for(let i=0;i<8;i++){
        ctx.fillStyle=i%2?"#eed9a5":"#bc7254";
        ctx.fillRect(-32+i*8,-24,8,11);
      }
    } else if (name === "Coordinator") {
      // A glass office tower with a setback roof and lit windows.
      face([[-19,-38],[12,-38],[12,10],[-19,10]], "#355c60");
      face([[12,-38],[24,-45],[24,3],[12,10]], "#244249");
      face([[-19,-38],[-7,-45],[24,-45],[12,-38]], "#82a9a2");
      ctx.fillStyle = "#afdccd";
      for(let row=0;row<5;row++) for(let col=0;col<3;col++)
        ctx.fillRect(-15+col*9,-33+row*8,5,4);
    } else if (name === "Factory") {
      face([[16,-39],[23,-39],[25,-8],[14,-8]], "#a27764");
      face([[-35,-7],[-19,-20],[-19,-9],[-2,-21],[-2,-10],[15,-21],[15,-8],[30,-8],[30,10],[-35,10]], "#44645a");
      face([[30,-8],[39,-14],[39,4],[30,10]], "#293e39");
      ctx.fillStyle = "#ffcf8a";
      for(let i=0;i<5;i++) ctx.fillRect(-29+i*11,-3,6,5);
    } else {
      face([[-33,-13],[-8,-28],[18,-13],[18,10],[-33,10]], "#54786b");
      face([[18,-13],[36,-23],[36,0],[18,10]], "#304e45");
      face([[-8,-28],[10,-38],[36,-23],[18,-13]], "#84a79a");
      ctx.fillStyle = "#1a332d";
      ctx.fillRect(-25,-9,32,19);
      ctx.fillStyle = "#83a899";
      for(let i=0;i<4;i++) ctx.fillRect(-24,-7+i*4,30,1);
    }
    ctx.restore();
    ctx.textAlign = "center";
    ctx.font = "bold 17px Segoe UI, sans-serif";
    ctx.fillStyle = "#e1f8ed";
    ctx.strokeStyle = "#10221d";
    ctx.lineWidth = 4;
    ctx.strokeText(name,x,y+29);
    ctx.fillText(name,x,y+29);
    ctx.font = "13px Segoe UI, sans-serif";
    ctx.strokeText(task,x,y+45);
    ctx.fillText(task,x,y+45);
  }
  const end = nodes[message?.recipient];
  // A customer purchase enters the map at the storefront.
  const start = message?.sender==="Customer" && message.recipient==="Retailer"
    ? [nodes.Retailer[0]-85,nodes.Retailer[1]] : nodes[message?.sender];
  if (!start || !end) return;
  ctx.fillStyle = "#a1edff";
  ctx.beginPath();
  ctx.arc(start[0]+(end[0]-start[0])*progress,start[1]+(end[1]-start[1])*progress,4,0,Math.PI*2);
  ctx.fill();
}
