// Обряд поверх каменной вершины. Остальные программы карты выключены.
 const cache=new WeakMap()
 function make(c,assets){
 const {PI:pi,sin,cos,hypot,abs,min,max,floor}=Math,TAU=2*pi
 let T=0,p=1,fx=true,play=null,pose,frame,q={},o={},xy={"guard":[616.0,952.0],"pole0":[392.0,952.0],"pole1":[504.0,952.0],"pole2":[728.0,952.0],"pole3":[840.0,952.0],"pole4":[952.0,952.0],"pot":[840.0,504.0],"bucket":[1064.0,728.0],"mom":[840.0,280.0],"kat":[952.0,280.0],"yav":[1064.0,392.0],"w1":[1176.0,616.0],"w2":[1064.0,840.0],"w3":[616.0,840.0],"w4":[504.0,616.0],"w5":[504.0,392.0],"boy1":[1400.0,616.0],"boy2":[280.0,616.0]},images=new Map()
 const mark=id=>xy[id]
 for(let [path,im] of Object.entries(assets))if(/^art\/(field_(pewter|yav)|d8_[^/]+)\.webp$/.test(path))images.set(path.slice(path.indexOf('_')+1,-5),{im})
 const cl=x=>max(0,min(1,x)),s=(a,b,t=p)=>{let x=cl((t-a)/(b-a));return x*x*(3-2*x)},windowAt=(a,b,w=.06,t=p)=>s(a,a+w,t)*(1-s(b-w,b,t)),mix=(x,y,t)=>x+(y-x)*t,hash=n=>{let a=sin(n*427.97+53)*8963.1;return a-floor(a)},log=(what,data={})=>{events.push({ms:Math.round(T*1000),what,...data});if(events.length>1600)events.shift()}
function at(x,y,f,angle=0,sx=1,sy=sx){c.save();c.translate(x,y);if(angle)c.rotate(angle);if(sx!=1||sy!=1)c.scale(sx,sy);f();c.restore()}
function alpha(a,fn){if(a<=0)return;let b=c.globalAlpha;c.globalAlpha=b*cl(a);fn();c.globalAlpha=b}
function pic(k,x,y,w,h,angle=0,flip=false){let im=images.get(k).im;h=h||w*im.height/im.width;at(x,y,()=>c.drawImage(im,-w/2,-h/2,w,h),angle,flip?-1:1,1)}
function grad(x,y,u,v,...colors){let g=c.createLinearGradient(x,y,u,v);colors.forEach((q,i)=>g.addColorStop(i/(colors.length-1),q));return g}
function radial(x,y,r,...colors){let g=c.createRadialGradient(x,y,0,x,y,r);colors.forEach((q,i)=>g.addColorStop(i/(colors.length-1),q));return g}
function stroke(col,w=1){c.strokeStyle=col;c.lineWidth=w;c.stroke()}
function path(a,fill,line,w=1){c.beginPath();c.moveTo(a[0],a[1]);for(let i=2;i<a.length;i+=2)c.lineTo(a[i],a[i+1]);if(fill){c.closePath();c.fillStyle=fill;c.fill()}if(line)stroke(line,w)}
function line(col,w,...a){path(a,null,col,w)}
function silk(col,w,...a){c.beginPath();c.moveTo(a[0],a[1]);for(let i=2;i<a.length;i+=6)c.bezierCurveTo(...a.slice(i,i+6));stroke(col,w)}
function e(x,y,w,h,col,edge,b=1,r=0){c.beginPath();c.ellipse(x,y,max(.1,w),max(.1,h),r,0,TAU);if(col){c.fillStyle=col;c.fill()}if(edge)stroke(edge,b)}
function arc(x,y,r,a,b,col,w){c.beginPath();c.arc(x,y,r,a,b);stroke(col,w)}
let lights=new Map
function glow(x,y,r,col,opacity=1,h=r){
 if(o.noLight&&!['#060711','#080d1f','#170f20','#0c0c15','#090d18','#040711','#171022','#060a13','#05081a','#05101d'].includes(col))return
 if(!lights.has(col)){
 let cn=document.createElement('canvas');cn.width=cn.height=256;let g=cn.getContext('2d',{willReadFrequently:true}),l=g.createRadialGradient(128,128,1,128,128,128)
 for(let [t,a] of [[0,'ff'],[.22,'af'],[.6,'39'],[1,'00']])l.addColorStop(t,col+a)
 g.fillStyle=l;g.fillRect(0,0,256,256);lights.set(col,cn)}
 alpha(opacity,()=>c.drawImage(lights.get(col),x-r,y-h,r*2,h*2))
}
function shadow(x,y,w,h=w){glow(x-6,y+8,w*1.38,'#060711',1,h*1.28);e(x-5,y+6,.45*w,.54*h,'#0c0916b9')}
let dancer
function makeDancer(){
 const im=images.get('yav').im,w=im.width,h=im.height
 function layer(){
  const m=document.createElement('canvas');m.width=w;m.height=h;return m.getContext('2d',{willReadFrequently:true})
 }
 const g=layer()
 // Trim right sleeve and baked utensil. Recover the missing folds from her other side.
 g.save()
 let body=new Path2D('M85 0H359V380H0V329L102 309L93 258L71 205L56 165L81 132L84 102Z')
 g.clip(body);g.drawImage(im,0,0)
 g.save()
 g.clip(new Path2D('M42 150L81 164L94 213L109 233L129 262L121 278L151 331L141 336L110 285L62 313L22 269Z'))
 g.translate(361,0);g.scale(-1,1);g.drawImage(im,0,0);g.restore()
 g.restore()
 const hand=layer()
 hand.clip(new Path2D('M61 251Q68 230 89 237L104 231L113 238L117 252L116 263L120 270L114 282L98 290Q74 299 61 281Z'))
 hand.drawImage(im,0,0)
 const face=layer()
 face.clip(new Path2D('M100 5L290 5L284 147L301 173L262 228L179 287L123 257L104 226L86 190L68 167L83 120Z'))
 face.drawImage(im,0,0)
 return {hand:hand.canvas}
}
const rosters=[
 // Public slot, portrait, apparent extent, shoulder, cloth, mirror and lean
 ['yav','worried',157,-19,-23,'#834635',1,-5,4],
 ['w1','reckon',157,-16,-23,'#814861',1,-28,-3],
 ['w2','bindRite',127,-37,-11,'#303343',1,-29,-29],
 ['w3','huntRite',126,17,-21,'#816247',1,33,-35],
 ['w4','spinRite',157,21,-21,'#396869',1,26,-2],
 ['w5','match',177,12,-17,'#557462',-1,34,7],
 ['mom','mother',156,10,-16,'#24344b',1,-6,-21],
 ['kat','Lkat',124,0,0,'',1,17,-3.4]]
let figures={}
function figure(id,key,w,h){
 if(figures[id])return figures[id]
 let pic=images.get(key).im,tex=document.createElement('canvas');tex.width=pic.width;tex.height=pic.height
 let g=tex.getContext('2d',{willReadFrequently:true})
 g.save();g.scale(pic.width/100,pic.height/100)
 let outline={
  yav:'M0 0H100V100H0V78L10 67L14 57Q21 39 31 37L24 25L0 22Z',
  
  w3:'M0 0H81Q91 30 66 36L66 48L73 61H100V100H0Z',
  mom:'M0 0H100V18Q60 18 59 29Q58 35 48 38L46 41Q53 49 58 61H100V100H0Z',
  w4:'M0 0H100V16Q88 24 74 28L70 30Q77 39 75 51L81 66H100V100H0Z',
  w5:'M0 0H100V100H0V56L24 51L25 46L15 45L15 42L19 41Q17 38 25 38L25 29L0 25Z'
 }[id]
 if(outline)g.clip(new Path2D(outline))
 if(id==='w1'){
  // Keep the entire front hand and its loop of beads. Remove only the far sleeve from the neck down.
  g.save();g.scale(100/337,100/548)
  let edge=new Path2D('M0 0H337V548H0V299L51 294Q47 287 54 273L75 274Q89 268 100 264L131 241L169 216Q171 200 157 186L141 166Q131 150 122 131L101 110L92 104L70 104H0Z')
  g.clip(edge);g.drawImage(pic,0,0);g.restore()
  g.save();g.scale(100/337,100/548)
  // Re-thread the hanging end through the fingers that retain the beads.
  g.beginPath();g.moveTo(29,301);g.quadraticCurveTo(32,282,55,279)
  g.strokeStyle='#2c1815';g.lineWidth=4;g.stroke()
  for(let [x,y] of [[30,296],[33,289],[39,284],[46,281],[53,280]]){
   g.drawImage(pic,25,308,9,8,x-4.5,y-4,9,8)
  }
  g.restore()
  // Fold of the bodice between the braid and the working arm, cut from her own dress.
  g.save();g.scale(100/337,100/548);g.globalCompositeOperation='destination-over'
  g.clip(new Path2D('M125 131Q145 148 140 172Q158 218 185 217L212 132Z'))
  g.drawImage(pic,175,319,76,108,124,123,98,104);g.restore()
 }else
 g.drawImage(pic,0,0,100,100);
 if(id==='w4'){
  g.save()
  g.clip(new Path2D('M62 36Q72 31 76 46L80 60L71 65L63 60Z'))
  g.drawImage(pic,205,395,61,195,61,32,20,35);g.restore()
 }
 if(id==='w2'){
  g.save();g.clip(new Path2D('M15 43L27 50L27 62L13 63Z'))
  g.drawImage(pic,pic.width*.16,pic.height*.64,pic.width*.15,pic.height*.19,13,43,16,20);g.restore()
 }
 g.restore()
 g.globalCompositeOperation='source-atop'
 let sky=g.createLinearGradient(0,0,0,pic.height)
 sky.addColorStop(0,'#bfdeff16');sky.addColorStop(.44,'#19294b1b');sky.addColorStop(1,'#0b162961');g.fillStyle=sky;g.fillRect(0,0,pic.width,pic.height)
 const sil=document.createElement('canvas');sil.width=tex.width;sil.height=tex.height
 let z=sil.getContext('2d',{willReadFrequently:true});z.drawImage(tex,0,0);z.globalCompositeOperation='source-in';z.fillStyle='#050817';z.fillRect(0,0,tex.width,tex.height)
 return figures[id]={tex,sil}
}
function swayingGrass(strength){
 let t=o.env!==false?T:0
 for(let i=0;i<78;i++){
  let a=i*2.4,u=hash(i+71),r=433+115*u
  let x=822+cos(a)*r*1.1,y=516+sin(a)*r*.85
  if(x>477&&x<744&&y>845)continue
  let w=36+51*hash(i+91),h=28+47*u
  let d=(.45+.34*sin(2.8*t+x*.009+y*.017)+.17*sin(t*4.4+y*.03))*strength
  at(x,y,()=>{
   let im=images.get('sedge').im
   c.globalAlpha=.62
   for(let j=0;j<6;j++){
    let v=1-j/6
    c.drawImage(im,0,j*im.height/6,im.width,im.height/6,-w*.5-h*(.24+.39*d)*v*v,-h*v,w,h/6+1.4)
   }
  },sin(a)*.25)
 }
 if(fx)for(let i=0;i<28;i++){
  let k=i*2.4,r=667+54*hash(i)
  glow(778+r*cos(k)+47*cos(t*.34+i),519+r*sin(k)*.76,152+84*hash(i),'#aac6e5',.123,56+38*hash(i+16))
 }
}
// Orthographic blocking, independent of the order of the visible figures.
const stations=[-26,15,62,116,164,211,269],shaft=52
function locate(i,sx,sy){
 let a=stations[i]*Math.PI/180
 return [840+291*Math.cos(a)-sx,504+291*Math.sin(a)-sy]
}
function gesture(person,ms){
 const {sin,cos,hypot,sqrt,max,min,atan2,PI}=Math
 const {x,y,sx,sy,h,i}=person
 const q=(a,b)=>{let t=max(0,min(1,(ms-a)/(b-a)));return t*t*(3-2*t)}
 let a=stations[i]*PI/180,side=[1,1,-1,1,1,-1,-1][i]
 let U=[-cos(a),-sin(a)],V=[-U[1]*side,U[0]*side]
 const plus=([x,y],b,c)=>[x+b*U[0]+c*V[0],y+b*U[1]+c*V[1]]
 const wind=q(0,270)*(1-q(270,460)),strike=q(270,460)*(1-q(498,1000)),recoil=q(498,589)*(1-q(589,940))
 let lean=6*strike-3*wind-1.6*recoil
 let shoulder=plus([x+sx,y+sy],lean,1.3*wind)
 let G=plus(shoulder,21+28*strike-8*wind-10*recoil,13*(1-strike)+10*wind+5*recoil)
 let angle=a+PI+side*(.83*(1-strike)+.72*wind+.27*recoil)
 let edge=[G[0]+shaft*cos(angle),G[1]+shaft*sin(angle)]
 // W1's original forward sleeve starts high behind the braid. Keep the fist clear of her cheek.
 if(i===1){
  shoulder[0]+=2;shoulder[1]-=13
  const rest=[shoulder[0]-37+9*wind+2*recoil,shoulder[1]+4-19*wind+6*recoil]
  G=G.map((v,j)=>mix(rest[j],v,strike))
  angle=a+PI+(.22+.55*wind+.19*recoil)*(1-strike)
  edge=[G[0]+shaft*cos(angle),G[1]+shaft*sin(angle)]
 }
 // Join the green sleeve at the shoulder seam and the brown sleeve under the shawl.
 if(i===4){shoulder[0]-=4;shoulder[1]-=16}
 if(i===5){
  shoulder[0]+=6;shoulder[1]-=19
  // Leave the gift and the supporting fingers visible below the elbow.
  G[0]+=11*(1-strike);G[1]-=6*(1-strike)
  edge=[G[0]+shaft*cos(angle),G[1]+shaft*sin(angle)]
 }
 if(i===6){shoulder[0]-=2;shoulder[1]-=10}
 let rim=plus([840,504],-184,0)
 let dx=G[0]-shoulder[0],dy=G[1]-shoulder[1],L=hypot(dx,dy)
 // Two 31 px bones, elbow flexed out of the picture plane.
 let b=sqrt(max(0,31**2-L**2/4)),k=(i===1?-.53:i===5?.64:.64*side)*b/L
 let elbow=[shoulder[0]+.5*dx-dy*k,shoulder[1]+.5*dy+dx*k]
 return {slot:i+1,shoulder,elbow,elbowZ:b*sqrt(1-(i===1?.53:.64)**2),G,edge,rim,foot:[x,y+h*.44],pivot:angle,extent:shaft,length:shaft,age:(ms-460)/1000,dx:lean*U[0]+1.3*wind*V[0],dy:lean*U[1]+1.3*wind*V[1]}
}
function embers8(){
 const t=o.env!==false?T:0
 glow(840-132,504+156,112,'#ff661c',.5+.03*sin(t*3),56)
 for(let i=0;i<42;i++){
  let a=2.19+i*.011,r=(203+hash(i+21)*17)
  let x=840+r*cos(a),y=504+r*sin(a)
  glow(x,y,6+hash(i+5)*9,'#f75a17',.42,5)
  glow(x,y,2+hash(i)*3.4,'#ffcc66',.59+.3*sin(i+t*3),2.7)
 }
 if(fx)for(let i=0;i<9;i++){
  let k=(t*.57+hash(i))%1
  glow(840-132+14*sin(i)-30*k,504+153+12*cos(i)-56*k,3,'#ffaf51',1-k,2)
 }
}
// Public, visible neighbours only. No pawn, actor shadow, label or selection is baked in.
function supports(cells){
 if(!Array.isArray(cells)||!cells.length)return
 const visible=new Set()
 for(const cell of cells){
  if(!Array.isArray(cell))continue
  const [col,row]=cell
  if(Number.isInteger(row)&&Number.isInteger(col)&&max(abs(col-7),abs(row-4))===1)visible.add(col+14*row)
 }
 if(!visible.size)return
 c.save()
 // Leave a pocket around the actual metal at every strike. Paint the marks and utensils above.
 c.beginPath();c.rect(0,0,1568,1120)
 for(let deg of stations){
  let x=840+184*cos(deg*pi/180),y=504+184*sin(deg*pi/180)
  c.moveTo(x+15,y);c.arc(x,y,15,0,TAU)
 }
 c.clip('evenodd')
 for(const key of [...visible].sort((a,b)=>a-b)){
  const X=(key%14+.5)*112,Y=(floor(key/14)+.5)*112
  at(X,Y,()=>{
   const p=new Path2D('M-56 -27L-46 -46L-27 -56H27L46 -46L56 -27V27L46 46L27 56H-27L-46 46L-56 27Z')
   if(!o.noShadow)glow(-4,6,89,'#060711',.93,79)
   for(let j=5;j>=0;j--){
    c.save();c.translate(0,j);c.fillStyle=j?'#261f21':'#42302b';c.strokeStyle=j?'#100f19':'#a1835b'
    c.lineWidth=1.5;c.fill(p);c.stroke(p);c.restore()
   }
   c.save();c.clip(p)
   for(let r=-3;r<=3;r++){
    let t=r*16-8
    c.fillStyle=grad(0,t,0,t+16,'#a38565','#604d40','#493833','#644932','#261d20')
    c.fillRect(-56,t,112,16)
    for(let j=0;j<52;j++){
     let k=59*r+j+key,b=-56+hash(k+1)*112,q=t+15*hash(k+6)
     line(j%3?'#1d151958':'#ffe6c02f',.35+.75*hash(k+17),b-14,q,b,q+.52,b+22,q-hash(k))
    }
   }
   c.fillStyle=radial(0,-6,72,'#19233811','#15152648','#111323af');c.fillRect(-56,-56,112,112)
   for(let u of [-42,42]){
    c.fillStyle=grad(u-4,0,u+4,0,'#1c1920','#988476','#4a4547','#363039','#17131c')
    c.fillRect(u-4,-56,8,112)
    for(let y of [-38,-15,15,38]){
     e(u,y,2.4,2.4,'#7c5e40','#231717')
     e(u-.5,y-.6,1.3,1.2,'#d7ad75')
    }
   }
   c.restore();c.lineWidth=1;c.strokeStyle='#c2a681a0';c.stroke(p)
   c.scale(.965,.965);c.strokeStyle='#21191d';c.lineWidth=2;c.stroke(p)
  })
 }
 c.restore()
}
function assembly(key){
 let v=pose.visible,phase=pose.art.phase,hit=play?.hit||0,age=(play?.elapsed||0)-.46
 let ms=play.elapsedMs;age=(ms-460)/1000
 let n=hit?hit-Number(age<0):+pose.art.spent||0,stopped=n===7&&phase==='struck'
 const wind=stopped?1-s(0,.24,hit?age:1):1
 const t=o.env!==false?T:0
 frame.art={phase,spent:n,gold:!!pose.art.gold};frame.rigs=[]
 if(v.length&&o.grass!==false)swayingGrass(.6+.4*wind)
 let people=[]
 for(let [i,[id,k,h,sx,sy,ink,flip,dx,dy]] of rosters.entries()){
  if(!v.includes(id))continue

  let [x,y]=mark(id),z=0
  if(i<7)[x,y]=locate(i,sx,sy)
  else{x+=dx;y+=dy}
  let {tex,sil}=figure(id,k),w=h*tex.width/tex.height
  const body={i,id,k,w,h,x,y,sx,sy,ink,flip,tex,sil,z}
  if(i<7)body.arm=gesture(body,hit===i+1?ms:0)
  people.push(body)
 }
 let marks=stations.map(deg=>{let a=deg*pi/180;return {a,x:840+184*cos(a),y:504+184*sin(a)}})
 if(v.includes('pot')){
  mark('pot')
  if(!o.noShadow){glow(824,522,258,'#060a13',1,252);glow(838,511,220,'#05081a',.99,218)}
  if(o.ember!==false){
   c.save();c.beginPath();c.rect(0,0,1568,1120);c.moveTo(995,504);c.arc(840,504,155,0,TAU);c.clip('evenodd')
   embers8();c.restore()
  }
  pic('sacred',840,504,399,402)
  c.save();c.beginPath();c.arc(840,504,155,0,TAU);c.clip();c.globalCompositeOperation='screen';
   for(let j=0;j<7;j++){
    let a=marks[j].a,X=840+123*cos(a),Y=504+123*sin(a)+2.4*wind*sin(3*t+j)
    let w=people.find(p=>p.i===j);if(w)at(X,Y,()=>{
     c.globalAlpha=.23
     for(let r=0;r<21;r++){
      let dy=r*4,dx=wind*2.7*sin(3*t+j+.6*r)
      c.drawImage(w.tex,0,w.tex.height*r/21,w.tex.width,w.tex.height/21,-25+dx,-42+dy,50,4.2)
     }
    },a+pi*.5,w.flip,1)
   }
   for(let i=0;i<6;i++)arc(839,505,95+i*5,3.8+.05*wind*sin(3*t+i),4.63+.13*wind*sin(t+2*i),'#a2cde73f',1.33)
   c.restore()
   glow(842,510,124,'#05101d',.26,82)
  if((hit>0&&age>=0||stopped)&&v.includes(rosters[(hit||7)-1][0])){
   let {x,y,a}=marks[(hit||7)-1],life=hit?age:.84
   let wave=stopped?Math.min(.84,life):life
   c.save();c.beginPath();c.ellipse(840,504,156,156,0,0,TAU);c.clip()
   let u=840+153*cos(a),b=504+153*sin(a)
   for(let j=0;j<4;j++){
    let R=4+wave*294-j*7
    if(R<=1)continue
    alpha((stopped?.76:1-s(.44,.85,life))*(1-j*.22),()=>{
     arc(u,b,R,a+1.64,a+4.72,'#020711ac',5)
     arc(u,b,R+2,a+1.77,a+4.5,'#a8d9eca6',2.2)
    })
   }
   c.restore()
   frame.wave=[u,b,wave]
  }
  supports(o.heroCells)
  for(let [i,{x,y,a}] of marks.entries()){
   at(x,y,()=>{
    let bright=i<n
    glow(0,0,16,'#040711',.96,10)
    for(let j=-1;j<=1;j++){
     let z=j*3.4
     silk(bright?'#ffde9b':'#d9e4e6',j===0?3:1.7,-8,z+1,-5,z,4,z+2,8,z-1)
     silk('#1b1a1f',1.2,-8,z+2,-5,z+1,4,z+3,8,z)
    }
    if(hit===i+1&&v.includes(rosters[i][0])&&age>=0&&age<.22&&!o.noLight){
     glow(0,0,53,'#f7b55c',.84*(1-age/.22));glow(0,0,21,'#fff4ce',1-age/.22)
    }
   },a)
  }

 }
 if(v.includes('bucket')){let [x,y]=mark('bucket');if(!o.noShadow)shadow(x,y,47,36);pic('Lbucket',x,y,66)}
 if(v.includes('kat'))alpha(.34,()=>pic('trace',944,331,44,41,-.08))
 for(let a of people){
  let {id,x,y,w,h,sil,flip}=a
  if(o.noShadow)continue
  if(id==='kat')glow(x,y+h*.44,80,'#080d1f',.94,24)
  else glow(x,y+h*.38,w*.98,'#080d1f',.97,h*.23)
  let kat=id==='kat',progress=hit?(hit-1)+s(hit===1?.13:0,.69,age):n
  let advance=kat?cl(progress/6):0
  let toX=kat?mix(x+108,711,advance):x-124,toY=kat?mix(y-105,123,advance):y-121
  if(kat)frame.shadow=[toX,toY,advance]
  let dx=toX-x,dy=toY-y-h*.44,d=hypot(dx,dy)
  if(!kat){project(a,hit===a.i+1,t,wind,d,Math.atan2(dy,dx)+pi/2);continue}
  at(x,y+h*.44,()=>{c.globalAlpha=.83;c.drawImage(sil,-w*.60,-d,w*1.2,d+9)},Math.atan2(dy,dx)+pi/2,flip,1)
 }
 if(v.includes('mom')&&v.includes('kat')){
  if(!shading&&!o.noShadow)glow(902,285,112,'#171022',.81,22)
  at(896,273,()=>{c.transform(1,.03,0,1,0,0);pic('clothRed',0,0,142,28)},.36)
 }
 for(let a of people){
  frame.cast.push(a.id)
  portrait(a,hit===a.i+1,t,wind)
 }
}
let shading=false,castLayer
function portrait(a,live,t,wind){
 const {x,y,w,h,id,tex,i,flip}=a
 if(i===1)held(a,live)
  at(x,y,()=>{
   if(i===7)c.drawImage(tex,-w/2,-h/2,w,h)
   else{
    // Bend above the hips, no transform below the belt. The bottom hem is pinned.
    const hp=.57,dy=a.arm?.dy||0,dx=(a.arm?.dx||0)*flip
    const ty=h*.07,sh=a.sy-ty
    c.save();c.translate(0,ty);c.transform(1,0,dx/sh,1+dy/sh,0,0)
    c.drawImage(tex,0,0,tex.width,hp*tex.height,-w/2,-h*hp,w,h*hp+.35);c.restore()
    for(let j=0;j<8;j++){
     let m=wind*1.95*sin(t*2.9+x*.02-j*.065)*sin(j*pi/7)**2
     c.drawImage(tex,0,(hp+j*.045)*tex.height,tex.width,.045*tex.height,-w/2+m,h*(.07+j*.045),w,.045*h+.38)
    }
    c.drawImage(tex,0,.93*tex.height,tex.width,.07*tex.height,-w/2,h*.43,w,.07*h)
   }
   if(!shading&&!o.noLight&&i===3)glow(15,-24,69,'#ff9c36',.21,83)
  },0,flip,1)
 if(i!==1&&a.arm)held(a,live)
}
function project(a,live,t,wind,d,theta){
 if(!castLayer){
  let pad=document.createElement('canvas');pad.width=pad.height=336
  castLayer=pad.getContext('2d',{willReadFrequently:true})
 }
 const main=c
 try{
  c=castLayer;shading=true
  c.clearRect(0,0,336,336);c.save();c.translate(168-a.x,168-a.y);portrait(a,live,t,wind);c.restore()
  c.save();c.globalCompositeOperation='source-in';c.fillStyle='#050817';c.fillRect(0,0,336,336);c.restore()
 }finally{shading=false;c=main}
 at(a.x,a.y+a.h*.44,()=>{
  c.globalAlpha=.46
  c.scale(1.2,(d+9)/a.h)
  c.drawImage(castLayer.canvas,-168,-168+a.h*(.5-d/(d+9)))
 },theta)
}
function held(person,live){
 let {arm,ink,i}=person
 let {shoulder:[ox,oy],elbow:[ex,ey],G:[gx,gy],edge:[ux,uy],rim:[tx,ty],pivot,extent}=arm
 let b=Math.atan2(gy-ey,gx-ex)
 function sleeve(x,y,u,v,w,cuff){
  at(x,y,()=>{
   let l=hypot(u-x,v-y)
   if(!shading&&!o.noShadow)glow(l/2,6,l+9,'#0c0c15',.69,w)
   c.beginPath();c.moveTo(-w*.58,-w*.31);c.quadraticCurveTo(-w*.33,-w*1.12,l*.15,-w);c.quadraticCurveTo(l*.7,-w*.8,l+w*.37,-w*.76);c.quadraticCurveTo(l+w*.77,0,l+w*.23,w*.88);c.lineTo(l*.25,w);c.quadraticCurveTo(-w*.93,w*.9,-w*.58,-w*.31)
   c.fillStyle=grad(0,-w,0,w,ink,'#1a1522',ink,'#151928');c.fill()
   c.clip()
   alpha(.41,()=>c.drawImage(person.tex,person.tex.width*.33,person.tex.height*.52,person.tex.width*.29,person.tex.height*.35,-w,-w,l+2*w,2*w))
   if(i===1){
    const fabric=images.get('reckon').im
    c.save();c.globalAlpha*=.92;c.translate(l,0);c.rotate(Math.PI*.5)
    c.drawImage(fabric,99,141,39,58,-w*1.15,-w*.5,w*2.3,l+w*1.5)
    c.restore()
    if(cuff){
     c.save();c.translate(l-7,0);c.rotate(-Math.PI*.5)
     c.drawImage(fabric,81,212,29,25,-w,-2,2*w,9);c.restore()
     line('#d6a165',.7,l-6,-w,l-6,w);line('#613b29',1,l-1,-w,l-1,w)
    }
   }else{
    if(i===4||i===5||i===6){
     c.save();c.globalAlpha*=.68;c.translate(l,0);c.rotate(Math.PI*.5)
     if(i===6){
      c.drawImage(images.get('mother').im,246,251,35,59,-w*1.18,-w*.53,w*2.36,l+w*1.5)
      if(cuff)c.drawImage(images.get('mother').im,289,275,21,33,-w*1.1,1,w*2.2,8)
     }else if(i===5)c.drawImage(images.get('match').im,155,cuff?218:198,34,62,-w*1.13,-w*.53,2.26*w,l+w*1.5)
     else c.drawImage(images.get('spinRite').im,284,168,41,73,-w*1.13,-w*.53,2.26*w,l+w*1.5)
     c.restore()
    }
   }
   if(i!==1&&cuff){c.fillStyle=grad(0,-w,0,w,'#ffe3a1','#64432d','#d19752','#271b15');c.fillRect(l-8,-w,4,2*w)}
  },Math.atan2(v-y,u-x))
 }
 sleeve(ox,oy,ex,ey,i===1||i===5?10:12,false);sleeve(ex,ey,gx,gy,i===1?8:9,true)

 if(!shading&&pose.visible.includes("pot")){
 frame.rigs.push(arm)
 if(live)frame.arm=arm
 if(i===6)frame.threadAnchor=[gx+cos(pivot)*40,gy+sin(pivot)*40]
 }
 if(!shading&&!o.noShadow)glow(gx,gy+6,21,'#170f20',.75,13)
 let metal=images.get('pewter').im
 at(gx,gy,()=>{
   if(!shading&&!o.noShadow)glow(0,-extent+12,16,'#090d18',.73,23)
   c.globalAlpha=live?.86+.14*s(0,270,play.elapsedMs)*(1-s(940,1310,play.elapsedMs)):.86
   c.drawImage(metal,-12.5,-extent-2.25,25,70)
 },pivot+pi/2)
 dancer??=makeDancer()
 at(gx,gy,()=>{c.drawImage(dancer.hand,-93,-261,359,380)},b-.22,.249)
 if(!shading&&o.dots&&live){
  for(let [[X,Y],col,r] of [[arm.foot,'#ffc079',6],[arm.rim,'#fa98a5',9],[arm.edge,'#fff3a7',4],[arm.G,'#69ffe2',6],[arm.elbow,'#9bcaef',3],[arm.shoulder,'#bbadff',4]])e(X,Y,r,r,null,col,1.65)
 }
}
return f=>{
 o=f
 let hit=Math.min(7,Math.max(1,parseInt(f.variant?.slice(6))||1))
 let ageMs=f.still?1310:max(0,min(1310,f.ageMs||0))
 let visible=f.visibleIds??['kat','yav','mom','w1','w2','w3','w4','w5','pot','bucket']
 visible=visible.filter(k=>rosters.some(a=>a[0]===k)||k==='pot'||k==='bucket')
 frame={cast:[],rigs:[],arm:null,threadAnchor:null,rimCenter:visible.includes('pot')?[840,504]:null}
 if(!visible.length)return frame
 if(f.control||f.staticPose||!visible.includes('pot')||!visible.includes(rosters[hit-1][0]))hit=0
 let spent=hit?hit-1:(f.spent||0)
 T=f.particles===false?0:Number.isFinite(f.nowMs)?f.nowMs/1000:hit?spent*1.31+ageMs/1000:0
 fx=f.particles!==false
 pose={art:{phase:hit===7||spent===7?'struck':'ritual',spent},visible}
 play={hit,elapsed:ageMs/1000,elapsedMs:ageMs}
 c.save();c.lineJoin=c.lineCap='round';assembly('');c.restore()
 return frame
}
}
export function draw(c,f){
 let base=f.assets['art/d8_sacred.webp'],r=cache.get(c)
 if(!r||r.base!==base){r={base,paint:make(c,f.assets)};cache.set(c,r)}
 return r.paint(f)
}
