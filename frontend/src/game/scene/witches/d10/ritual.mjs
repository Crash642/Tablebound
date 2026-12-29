// Обряд поверх каменной вершины. Остальные программы карты выключены.
 const cache=new WeakMap()
 function make(c,assets){
 const {PI:pi,sin,cos,hypot,abs,min,max,floor}=Math,TAU=2*pi
 let T=0,p=1,fx=true,play=null,pose,frame,q={},o={},xy={"guard":[616.0,952.0],"pole0":[392.0,952.0],"pole1":[504.0,952.0],"pole2":[728.0,952.0],"pole3":[840.0,952.0],"pole4":[952.0,952.0],"pot":[840.0,504.0],"bucket":[1064.0,728.0],"mom":[840.0,280.0],"kat":[952.0,280.0],"yav":[1064.0,392.0],"w1":[1176.0,616.0],"w2":[1064.0,840.0],"w3":[616.0,840.0],"w4":[504.0,616.0],"w5":[504.0,392.0],"boy1":[1400.0,616.0],"boy2":[280.0,616.0]},images=new Map()
 const mark=id=>xy[id]
 for(let [path,im] of Object.entries(assets))images.set(path.split('_').at(-1).split('.')[0],{im})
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
 if(!lights.has(col)){
 let cn=document.createElement('canvas');cn.width=cn.height=256;let g=cn.getContext('2d',{}),l=g.createRadialGradient(128,128,1,128,128,128)
 for(let [t,a] of [[0,'ff'],[.22,'af'],[.6,'39'],[1,'00']])l.addColorStop(t,col+a)
 g.fillStyle=l;g.fillRect(0,0,256,256);lights.set(col,cn)}
 alpha(opacity,()=>c.drawImage(lights.get(col),x-r,y-h,r*2,h*2))
}
function shadow(x,y,w,h=w){glow(x-6,y+8,w*1.38,'#060711',1,h*1.28);e(x-5,y+6,.45*w,.54*h,'#0c0916b9')}
let dancer
function makeDancer(){
 const im=images.get('yav').im,w=im.width,h=im.height
 function layer(){
  const m=document.createElement('canvas');m.width=w;m.height=h;return m.getContext('2d',{})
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
 return {body:g.canvas,hand:hand.canvas,face:face.canvas}
}
const rosters=[
 // Public slot, portrait, apparent extent, shoulder, cloth, mirror and lean
 ['yav','worried',157,-19,-23,'#834635',1,-5,4],
 ['w1','reckon',157,-13,-18,'#814861',1,-28,-3],
 ['w2','bindRite',127,-19,-13,'#303343',1,-29,-29],
 ['w3','huntRite',126,17,-21,'#816247',1,33,-35],
 ['w4','spinRite',157,21,-21,'#396869',1,26,-2],
 ['w5','match',177,12,-17,'#557462',-1,34,7],
 ['mom','mother',156,10,-16,'#24344b',1,-6,-21],
 ['kat','Lkat',124,0,0,'',1,17,-3.4]]
let figures={}
function figure(id,key,w,h){
 if(figures[id])return figures[id]
 let pic=images.get(key).im,tex=document.createElement('canvas');tex.width=pic.width;tex.height=pic.height
 let g=tex.getContext('2d')
 g.save();g.scale(pic.width/100,pic.height/100)
 let outline={
  yav:'M0 0H100V100H0V70L13 67L20 50L13 39L14 33L0 32Z',
  w1:'M0 0H100V100H26V59L24 54L47 45L57 40L49 32L34 47L0 46Z',
  w3:'M0 0H81Q91 30 66 36L66 48L73 61H100V100H0Z',
  mom:'M0 0H100V21L59 22L56 39L66 55H100V100H0Z',
  w4:'M0 0H100V18Q88 29 73 29L72 38Q80 48 79 59L97 82H100V100H0Z',
  w5:'M0 0H100V100H0V54L20 48L22 41L7 37L0 36Z'
 }[id]
 if(outline)g.clip(new Path2D(outline))
 g.drawImage(pic,0,0,100,100);g.restore()
 g.globalCompositeOperation='source-atop'
 let sky=g.createLinearGradient(0,0,0,pic.height)
 sky.addColorStop(0,'#bfdeff16');sky.addColorStop(.44,'#19294b1b');sky.addColorStop(1,'#0b162961');g.fillStyle=sky;g.fillRect(0,0,pic.width,pic.height)
 const sil=document.createElement('canvas');sil.width=tex.width;sil.height=tex.height
 let z=sil.getContext('2d');z.drawImage(tex,0,0);z.globalCompositeOperation='source-in';z.fillStyle='#050817';z.fillRect(0,0,tex.width,tex.height)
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
const POT9S=.274,clamp9=(v,a,b)=>v<a?a:v>b?b:v
function embers8(){
 const t=o.env!==false?T:0
 glow(800,540,72,'#ff661c',.5+.03*sin(t*3),56)
 for(let i=0;i<42;i++){
  let a=2.19+i*.011,r=(203+hash(i+21)*17)*POT9S
  let x=840+r*cos(a),y=504+r*sin(a)
  glow(x,y,6+hash(i+5)*9,'#f75a17',.42,5)
  glow(x,y,2+hash(i)*3.4,'#ffcc66',.59+.3*sin(i+t*3),2.7)
 }
 if(fx)for(let i=0;i<9;i++){
  let k=(t*.57+hash(i))%1
  glow(800+14*sin(i)-30*k,543+12*cos(i)-56*k,3,'#ffaf51',1-k,2)
 }
}
function assembly(key){
 let v=pose.visible,phase=pose.art.phase,hit=play?.hit||0,age=(play?.elapsed||0)-.46
 let n=hit?hit-Number(age<0):+pose.art.spent||0,stopped=n===7&&phase==='struck'
 const wind=stopped?1-s(0,.24,hit?age:1):1
 const t=o.env!==false?T:0
 frame.art={phase,spent:n,gold:!!pose.art.gold};frame.rigs=[]
 swayingGrass(wind)
 let people=[]
 for(let [i,[id,k,h,sx,sy,ink,flip,dx,dy]] of rosters.entries()){
  if(!v.includes(id))continue
  let [x,y]=mark(id),z=id==='kat'&&q.katLeave!=null?q.katLeave:['mom','yav','kat'].includes(id)?q.leave||0:0
  x=mix(x+dx,791+dx,z);y=mix(y+dy,-146,z)
  if(id==='mom'&&phase==='broken'&&q.fall!==0&&!(q.fall<1)){actor('stillMother',x,y,127,.23,0);continue}
  let {tex,sil}=figure(id,k)
  let w=h*tex.width/tex.height
  let lean9=0;if(hit===i+1){let te=age+.46,far=clamp9(hypot(840-x,504-y)-172,14,58),g9=Math.atan2(504-y,840-x);lean9=s(.05,.43,te)*(1-s(.24,.80,age));x+=far*lean9*cos(g9);y+=far*lean9*sin(g9)}people.push({i,id,k,w,h,x,y,sx,sy,ink,flip,tex,sil,z,lean:lean9*.10*Math.sign(840-x)*(y>560?.55:1)})
 }
 let marks=rosters.slice(0,7).map(([id,k,h,sx,sy,col,f,dx,dy],i)=>{
  let [x,y]=xy[id],a=Math.atan2(y+dy+sy-504,x+dx+sx-840)
  return {a,x:840+184*POT9S*cos(a),y:504+184*POT9S*sin(a)}
 })
 if(v.includes('pot')){
  mark('pot')
  glow(834,514,150,'#060a13',1,142);glow(840,508,118,'#05081a',.99,108)
  if(o.ember!==false)embers8()
  pic('sacred',840,504,399*POT9S,402*POT9S)
  c.save();c.beginPath();c.arc(840,504,42,0,TAU);c.clip();c.globalCompositeOperation='screen'
   for(let j=0;j<7;j++){
    let a=marks[j].a,X=840+30*cos(a),Y=504+30*sin(a)+1.4*sin(3*t+j)
    let w=people[j];if(w)at(X,Y,()=>{c.globalAlpha=.31;c.drawImage(w.tex,-6,-10,12,25)},a+pi*.5)
   }
   for(let i=0;i<6;i++)arc(839,505,22+i*3,3.8+.05*sin(3*t+i),4.63+.13*sin(t+2*i),'#a2cde73f',1.33)
   c.restore()
   glow(842,510,124*POT9S,'#05101d',.6,82*POT9S)
  if(hit>0&&age>=0||stopped){
   let {x,y,a}=marks[(hit||7)-1],life=hit?age:.84
   let wave=stopped?Math.min(.84,life):life
   c.save();c.beginPath();c.ellipse(840,504,156*POT9S,156*POT9S,0,0,TAU);c.clip()
   let u=840+153*POT9S*cos(a),b=504+153*POT9S*sin(a)
   for(let j=0;j<4;j++){
    let R=4+wave*294*POT9S-j*7
    if(R<=1)continue
    alpha((stopped?.76:1-s(.44,.85,life))*(1-j*.22),()=>{
     arc(u,b,R,a+1.64,a+4.72,'#020711ac',5)
     arc(u,b,R+2,a+1.77,a+4.5,'#a8d9eca6',2.2)
    })
   }
   c.restore()
   frame.wave=[u,b,wave]
  }
  for(let [i,{x,y,a}] of marks.entries()){
   at(x,y,()=>{
    let bright=i<n
    glow(0,0,16,'#040711',.96,10)
    for(let j=-1;j<=1;j++){
     let z=j*3.4
     silk(bright?'#ffde9b':'#d9e4e6',j===0?3:1.7,-8,z+1,-5,z,4,z+2,8,z-1)
     silk('#1b1a1f',1.2,-8,z+2,-5,z+1,4,z+3,8,z)
    }
    if(hit===i+1&&age>=0&&age<.22){
     glow(0,0,53,'#f7b55c',.84*(1-age/.22));glow(0,0,21,'#fff4ce',1-age/.22)
    }
   },a)
  }
  if(pose.art.gold)gilt(810,522,878,376,818,509,829,442,1.45)
 }
 if(v.includes('bucket')){let [x,y]=mark('bucket');shadow(x,y,47,36);pic('Lbucket',x,y,66)}
 if(!o.publicOnly||v.includes('kat'))alpha(.41,()=>pic('trace',819,284,52,56,-.08))
 for(let a of people){
  let {id,x,y,w,h,sil,flip}=a
  glow(x,y+h*.38,w*.98,'#080d1f',.97,h*.23)
  if(o.moon===false)continue
  let kat=id==='kat',progress=hit?(hit-1)+s(hit===1?.13:0,.69,age):n
  let advance=kat&&v.includes('mom')?cl(progress/6):0
  let toX=kat?mix(x+108,711,advance):x-124,toY=kat?mix(y-105,123,advance):y-121
  if(kat)frame.shadow=[toX,toY,advance]
  let dx=toX-x,dy=toY-y-h*.44,d=hypot(dx,dy)
  at(x,y+h*.44,()=>{c.globalAlpha=kat?.83:.46;c.drawImage(sil,-w*.60,-d,w*1.2,d+9)},Math.atan2(dy,dx)+pi/2,flip,1)
 }
 if(v.includes('mom')&&v.includes('kat')&&!q.leave){
  glow(902,312,112,'#171022',.81,22)
  at(903,307,()=>{c.transform(1,.03,0,1,0,0);pic('clothRed',0,0,153,36)},-.08)
 }
 for(let a of people){
  const {x,y,w,h,id,tex,i,flip}=a
  frame.cast.push(id)
  let fade=id==='mom'&&q.fall?q.fall:0
  alpha(1-fade,()=>at(x,y,()=>{
   if(i===7)c.drawImage(tex,-w/2,-h/2,w,h)
   else{
    let pivot=.56*tex.height
    c.drawImage(tex,0,0,tex.width,pivot,-w/2,-h/2,w,.56*h)
    for(let j=0;j<7;j++){
     let dx=wind*2.8*sin(t*2.9+x*.02-j*.065)*sin(j*pi/6)**2
     c.drawImage(tex,0,pivot+j*.05*tex.height,tex.width,.051*tex.height,-w/2+dx,h*(.06+j*.05),w,.051*h+.28)
    }
    c.drawImage(tex,0,.91*tex.height,tex.width,.09*tex.height,-w/2,h*.41,w,.09*h)
   }
   if(o.moon===false){c.globalAlpha*=.47;c.drawImage(a.sil,-w/2,-h/2,w,h)}
   
   if(o.ember!==false&&i===3)glow(15,-24,69,'#ff9c36',.21,83)
  },a.lean||0,flip,1))
  if(fade)alpha(fade,()=>pic('stillMother',x,y,123,124,.23))
  if(i<7&&v.includes('pot')&&fade===0)held8(a,marks[i],hit===i+1?age+.46:-1)
 }
}
function held8(person,target,t){
 let {x,y,sx,sy,ink,i,z}=person,ox=x+sx,oy=y+sy
 // Hinged two-link arm in 3D. Only its orthographic projection reaches the board.
 let tx=target.x,ty=target.y
 const S=xy[person.id],home=[x+sx,y+sy]
 const a=Math.atan2(ty-home[1],tx-home[0]),D=hypot(tx-home[0],ty-home[1])
 let reach=min(55,D-49),length=D-reach
 let age=t-.46,prep=s(.01,.275,t),strike=cl((t-.27)/.19)**2,hop=age>0?sin(pi*cl(age/.185)):0
 let push=age<0?strike:1-s(.13,.75,age),windup=prep*(1-push)*(1-s(.46,.53,t))
 let side=[1,1,-1,1,1,-1,-1][i]
 let rest=[-1.1,2.15,2.81,.84,1.08,.78,1.38][i]
 let dx=mix(i===0?-11:18*cos(rest),reach*cos(a),push)+5*hop-10*windup
 let dy=mix(26,reach*sin(a),push)-9*hop-21*windup
 let gx=ox+dx,gy=oy+dy
 let dz=16+22*windup+5*hop,d=hypot(dx,dy,dz),r=Math.sqrt(max(0,34**2-d*d/4))
 let b=Math.atan2(dy,dx)
 let ex=ox+dx/2-side*sin(b)*r*.66,ey=oy+dy/2+side*cos(b)*r*.66
 function sleeve(x,y,u,v,w,cuff){
  at(x,y,()=>{
   let l=hypot(u-x,v-y)
   glow(l/2,6,l+9,'#0c0c15',.69,w)
   c.beginPath();c.roundRect(-w*.61,-w,l+w,2*w,w*.7)
   c.fillStyle=grad(0,-w,0,w,ink,'#1a1522',ink,'#151928');c.fill()
   c.clip()
   alpha(.41,()=>c.drawImage(person.tex,person.tex.width*.33,person.tex.height*.52,person.tex.width*.29,person.tex.height*.35,-w,-w,l+2*w,2*w))
   if(cuff){c.fillStyle=grad(0,-w,0,w,'#ffe3a1','#64432d','#d19752','#271b15');c.fillRect(l-8,-w,4,2*w)}
  },Math.atan2(v-y,u-x))
 }
 sleeve(ox,oy,ex,ey,12,false);sleeve(ex,ey,gx,gy,9,true)
 let pivot=a+Math.atan2(sin(rest-a),cos(rest-a))*(1-push)+side*(.33*windup+.19*hop)
 let extent=mix(min(46,length*.81),length,push)-hop*13-11*windup
 let ux=gx+cos(pivot)*extent,uy=gy+sin(pivot)*extent
 let arm={slot:i+1,G:[gx,gy],edge:[ux,uy],rim:[tx,ty],foot:[x,y+person.h*.46],pivot,extent,age,length}
 frame.rigs.push(arm)
 if(t>=0)frame.arm=arm
 glow(gx,gy+6,21,'#170f20',.75,13)
 let metal=images.get('pewter').im
 at(gx,gy,()=>{
  glow(0,-extent+12,17,'#090d18',.81,25)
  c.fillStyle=grad(-2,0,2,0,'#70452c','#ede0ae','#5c3a2a')
  let b9=1+.42*s(58,104,extent);c.save();c.scale(b9*1.2,1);c.fillRect(-2,-extent+11,4,extent+6);c.restore()
  c.globalAlpha=t<0?.78:1;c.drawImage(metal,0,0,metal.width,metal.height*.47,-11.5*b9,-extent-2.07*b9,23*b9,30.27*b9)
 },pivot+pi/2)
 dancer??=makeDancer()
 at(gx,gy,()=>{c.drawImage(dancer.hand,-93,-261,359,380)},b-.22,.253)
 if(o.dots){
  e(gx,gy,9,9,null,'#85ffe9',1.2);e(ux,uy,4,4,null,'#fcf1a6',1.3);e(tx,ty,3,3,null,'#fa98a5',1.1)
 }
}

 return f=>{
 let hit=Math.min(7,Math.max(1,parseInt(f.variant?.slice(6))||1))
 let age=f.still?1.31:f.ageMs/1000
 T=(hit-1)*1.31+age
 frame={cast:[],rigs:[]}
 pose={art:{phase:hit===7?'struck':'ritual',gold:false,spent:hit-1},visible:['kat','yav','mom','w1','w2','w3','w4','w5','pot','bucket']}
 play={hit,elapsed:age,touch:.46,duration:1.31}
 c.save();c.lineJoin=c.lineCap='round';assembly('');c.restore()
 return frame
 }
 }
 export function draw(c,f){
 let r=cache.get(c)
 if(!r){r=make(c,f.assets);cache.set(c,r)}
 return r(f)
 }
 