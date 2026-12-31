import {createCanvas, loadImage, GlobalFonts, Path2D} from '@napi-rs/canvas'
import {once} from 'node:events'
import fs from 'node:fs'
const W=1920,H=1080, canvas=createCanvas(W,H), c=canvas.getContext('2d')
const src={}
for(const n of ['overview','search','log','table','links','tasks','report']) src[n]=await loadImage('screens/'+n+'.png')
for(const [key,f] of Object.entries({title:'Supplemental/Arial Bold.ttf',mono:'SFNSMono.ttf',big:'Supplemental/DIN Condensed Bold.ttf'}))
 if(!GlobalFonts.registerFromPath('/System/Library/Fonts/'+f,key))throw Error(f)
const fg='#f1f6f5',mint='#9be4c9',gray='#a0b2b7',amber='#ffb675',bg='#0a1014'
const poses=fs.readFileSync('poses.txt','utf8').trim().split('\n').map(row=>row.split(' ').map(Number))
if(poses.length!==648 || poses.some(p=>p.length!==7 || !p.every(Number.isFinite))) throw Error('Bloodshot poses')
function rect(x,y,w,h,col,r=0,stroke=0){
 c.beginPath();c.roundRect(x,y,w,h,r)
 if(stroke){c.lineWidth=stroke;c.strokeStyle=col;c.stroke()}else{c.fillStyle=col;c.fill()}
}
function text(s,x,y,px,col=fg,font='title',align='left',space=0){
 c.fillStyle=col;c.font=px+'px '+font;c.textAlign=align;c.letterSpacing=space+'px';c.fillText(s,x,y)
}
function logo(x,y,size){
 c.save();c.translate(x,y);c.scale(size/24,size/24);c.lineWidth=1.65;c.lineCap='round';c.strokeStyle=mint
 for(const d of ['M12 3a12 12 0 0 0 8.5 3a12 12 0 0 1 -8.5 15a12 12 0 0 1 -8.5 -15a12 12 0 0 0 8.5 -3','M11 11a1 1 0 1 0 2 0a1 1 0 1 0 -2 0','M12 12l0 2.5']) c.stroke(new Path2D(d))
 c.restore()
}
function layer(alpha,fn){c.save();c.globalAlpha*=alpha;fn();c.restore()}
function panel(name,x,y,w,h,sx,sy,sw,base=600){
 const im=src[name],z=im.width/base
 c.save();rect(x,y,w,h,'#10171c',23);c.clip()
 c.drawImage(im,sx*z,sy*z,sw*z,sw*z*h/w,x,y,w,h)
 c.restore();rect(x,y,w,h,'#45605e',23,2)
}
const gradient=c.createRadialGradient(1450,450,30,1450,450,1120)
gradient.addColorStop(0,'#18352f');gradient.addColorStop(1,bg)
const names=['','LOCAL VAULT','SEARCH','DOCUMENTS','INTELLIGENCE BOARD','MISSIONS','DOSSIERS']
const titles=['','Research offline on your Mac.','Find the original reading.','Compare the disputed readings.','See how the records connect.','Track the missing printout.','Cite the records in your report.']
function frame(i){
 const [id,a,b,m,q,u,e]=poses[i]
 c.fillStyle=gradient;c.fillRect(0,0,W,H)
 for(let x=0;x<W+40;x+=40)for(let y=0;y<H;y+=40)c.fillStyle='#9be4c91c',c.fillRect(x-u*40,y,2,2)
 if(id!==7){
 logo(86,47,54);text('CITADEL',158,86,34,fg,'title','left',6)
 text(id?'0'+id+'   /   '+names[id]:'MERIDIAN   /   DEMO CASE',1828,86,25,mint,'mono','right',2)
 rect(92,124,1736,2,'#31514b')
 }
 if(id===0){
  text('Two records. Two readings.',960,295,91,fg,'title','center',-3)
  for(const [x,num,label,color,progress] of [[557,'42','FIELD LOG',mint,a],[1363,'51','DISPATCH SHEET',amber,b]]){
   const y=752+58*(1-progress)
   text(num,x,y,449,color,'big','center',-9)
   rect(x-227,795,454*progress,3,color)
   text(label,x,860,30,fg,'mono','center',4)
  }
  layer(q,()=>{text('Which reading can you verify?',960,989+20*(1-q),49,fg,'title','center',-1)})
 }else if(id===7){
  logo(850,139+(1-a)*36,220)
  text('CITADEL',962,534+45*(1-a),187,fg,'title','center',18)
  layer(b,()=>{text('Try the case yourself.',960,656,65,mint,'title','center',-2)
   text('github.com/robertdevore/citadel',960,801,48,fg,'mono','center')
   text('v0.1.0   /   INTEL MAC   /   STANDARD + OCR   /   UNSIGNED',960,945,26,gray,'mono','center',2)})
 }else{
  text(titles[id],90,245+(1-a)*35,86,fg,'title','left',-3)
  const y=303+65*(1-a)
  if(id===1)panel('overview',92,y,1736,678,0,0,600-57*m)
  if(id===2){
   panel('search',92,y,1736,678,89,45,394-30*m)
   layer(q,()=>panel('log',92,y,1736,678,94,94+11*m,384-14*m))
  }
  if(id===3){
   panel('table',92,y,1116,678,96,25+31*m,298-42*m)
   const zoom=1116/(298-42*m)
   layer(q,()=>rect(92+(110-96)*zoom,y+(160-25-31*m)*zoom,138*zoom,19*zoom,amber,5,3))
   layer(b,()=>{text('MERIDIAN',1300,465,31,gray,'mono','left',4)
    text('42',1294,657,174,mint,'big');text('units',1478,654,45,fg)
    layer(q,()=>{text('51',1294,838,174,amber,'big');text('units',1478,835,45,fg)})
    text('Both marked disputed',1300,931,32,gray,'mono')})
  }
  if(id===4){
   const sx=9+9*m, sy=2+15*m, span=598-12*m, k=1736/span
   panel('links',92,y,1736,678,sx,sy,span,640)
   // Follow the actual board edges from the claim to each cited record.
   for (const [x1,x2,p] of [[248,145,b],[361,428,q]]){
    const x=92+k*(x1+(x2-x1)*p-sx),cy=y+k*(87+44*p-sy)
    layer(Math.sin(Math.PI*p),()=>{rect(x-16,cy-16,32,32,mint,16,3);rect(x-7,cy-7,14,14,mint,7)})
   }
   layer(q,()=>rect(92+(147-sx)*k,y+(155-sy)*k-2,276*k*q,4,amber))
  }
  if(id===5)panel('tasks',92,y,1736,678,96,99+44*m,437-37*m)
  if(id===6)panel('report',92,y,1736,678,97,168+28*m,450-33*m)
  rect(92,1029,1736,3,'#324644');rect(92,1029,1736*((id-1+u)/6),3,mint)
 }
 if(id!==7 && e>0){rect(0,0,W,H*e,bg);rect(0,H*e-8,W,8,mint)}
 if(id>0 && a<1){const top=H*(1-(1-a)**3);rect(0,top,W,H,bg);rect(0,top,W,8,mint)}
}
if(process.argv.length>2){
 for(const i of process.argv.slice(2)){frame(Number(i));fs.writeFileSync(i+'.jpg',canvas.toBuffer('image/jpeg',91))}
}else for(let i=0;i<poses.length;i++){
 frame(i);if(!process.stdout.write(canvas.data()))await once(process.stdout,'drain')
}
