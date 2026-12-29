// Одна связка. Исходные мазки D4.1 и D5.1 разбиты по плоскостям кистей и металла.
const mats=new WeakMap()
export function draw(c,f){
 const kind="direct",A=f.assets
 const {sin,cos,min,max,PI,exp}=Math
 const at=(x,y,r,z,fn)=>{c.save();c.translate(x,y);c.rotate(r);c.scale(z,z);fn();c.restore()}
 const alpha=(a,fn)=>{if(a>0){c.save();c.globalAlpha*=a;fn();c.restore()}}
 const clip=(d,fn)=>{c.save();c.clip(new Path2D(d));fn();c.restore()}
 const field=k=>A['art/field9_'+k+'.webp'],room=k=>A['art/rooms_'+k+'.webp']
 const im=(k,x,y,w)=>{let a=field(k),h=w*a.height/a.width;c.drawImage(a,x-w/2,y-h/2,w,h)}
 const grad=(x,y,u,v,...colors)=>{let h=c.createLinearGradient(x,y,u,v);colors.forEach((v,i)=>h.addColorStop(i/(colors.length-1),v));return h}
 function haze(x,y,w,h,col,a){
  at(x,y,0,1,()=>{let m=c.createRadialGradient(0,0,0,0,0,1);m.addColorStop(0,col);m.addColorStop(.6,col+'85');m.addColorStop(1,col+'00');c.scale(w,h);c.fillStyle=m;c.globalAlpha*=a;c.fillRect(-1,-1,2,2)})
 }
 function plate(){
  const k=room('Lgate')
  if(!mats.has(k)){
   let cv=document.createElement('canvas');cv.width=1568;cv.height=1120;let g=cv.getContext('2d')
   g.fillStyle='#0a1a1f';g.fillRect(0,0,1568,1120)
   g.globalAlpha=.44;g.drawImage(k,0,0,1568,1120)
   g.globalAlpha=1;let p=g.createLinearGradient(0,0,0,1120)
   p.addColorStop(0,'#05151fb2');p.addColorStop(.47,'#1817206a');p.addColorStop(1,'#021018fa')
   g.fillStyle=p;g.fillRect(0,0,1568,1120)
   mats.set(k,cv)
  }
  c.drawImage(mats.get(k),0,0)
 }
 function green(x,y,dir,front,open){
  at(x,y,-.09,1.52,()=>{
   c.scale(dir,1);c.translate(-277,-234)
   const src=()=>c.drawImage(field('keys'),0,0,550,550)
   if(!front){
    // Wet sleeve extends behind the wrist towards the upper edge.
    at(424,75,-.89,1,()=>{
      let shape='M-42 -19Q-44 -52 -13 -57L500 -139L506 124L-3 49Q-44 42 -42 -19'
      c.fillStyle=grad(5,-66,10,69,'#3b4341','#a2a27b','#656947','#353f3d','#12222b','#122025')
      c.fill(new Path2D(shape))
      clip(shape,()=>{for(let j=0;j<52;j++){let y=110*sin(j*77);c.lineWidth=1+j%4;c.strokeStyle=j%3?'#1723194f':'#e0db983a';c.beginPath();c.moveTo(-26,y*.49);c.bezierCurveTo(45,34*sin(j)+y*.71,192,y,430,y*1.24);c.stroke()}})
    })
    clip("M234 218 L204 191 Q195 183 204 171 L258 113 Q266 96 298 88 L372 56 Q435 -4 468 34 L497 105 Q466 121 426 137 L394 165 L344 165 Q327 127 290 136 L258 157 L245 183 L229 185Z",src)
    clip("M245 208Q253 209 286 203Q313 199 309 219L302 249L283 254L246 233Z",src)
    at(376,157,-open*.29,1,()=>{c.translate(-376,-157);clip("M363 136L428 98L404 163L383 210L365 268Q349 272 343 254L340 214Z",src)})
    for(let i=0;i<5;i++){
     let X=429+13*i,Y=101+7*i,u=55+15*sin(i*7)+26*i
     c.strokeStyle=i%2?'#8aa39b67':'#14282cbd';c.lineWidth=7-i*.7;c.beginPath();c.moveTo(X,Y);c.bezierCurveTo(X+8,Y+37,X-9,Y+u*.48,X-2,Y+u);c.stroke()
    }
   }else at(244,161,open*.34,1,()=>{c.translate(-244,-161);clip("M227 166 Q233 151 254 143 Q274 150 264 182 Q291 190 283 238 L276 249 Q248 216 242 194Z",src)})
  })
 }
 function kat(x,y,front,p){
  at(x,y,-.35,1.52,()=>{
   c.scale(-1,1);c.translate(-84,-123)
   const src=()=>c.drawImage(room('grasp'),0,0,430,320)
   if(!front){
    c.drawImage(room('grasp'),568,46,71,419,384,32,475,281)
    at(137,53,p*.26,1,()=>{c.translate(-137,-53);clip('M-3 -3H222V61L140 62L95 122L88 168H0Z',src)})
    clip('M95 22L158 0H436V321H227L206 129L116 98L86 74Z',src)
   }else at(153,68,-p*.51,1,()=>{c.translate(-153,-68);clip('M107 83Q144 71 158 45L186 64L166 93L123 105L70 121Q50 112 66 98Z',src)})
  })
 }
 function fed(x,y,front,p){
  at(x,y,.04,2.38,()=>{
    c.translate(-387,-461)
    const src=()=>c.drawImage(room('offer'),0,0,622,613)
    if(!front){
     let sleeve='M500 452 Q580 327 613 324L900 356V490Q640 519 539 529Z'
     c.fillStyle=grad(566,326,623,536,'#564234','#d5ae79','#8a6e4d','#553f2a','#352315');c.fill(new Path2D(sleeve))
     clip(sleeve,()=>{let m=room('offer');alpha(.67,()=>c.drawImage(m,m.width*.832,m.height*.68,m.width*.081,m.height*.16,495,317,268,220))})
     
     clip('M441 437L474 427Q513 387 575 344L613 328V481Q566 552 493 537L448 509L383 519L335 503L313 480Q313 458 331 465L363 485L392 480Z',src)
    }else{
     at(442,475,-p*.17,1,()=>{c.translate(-442,-475);clip('M397 445Q399 423 424 426L449 439L463 478L434 492L401 504L361 503L329 491L325 478L357 482L391 471L412 455Z',src)})
    }
  })
 }
 function lock(turn,pull){
  at(1060,533,0,1,()=>{
   haze(0,19,360,439,'#06070a',.91)
   c.fillStyle=grad(-143,0,143,0,'#1c1716','#936535','#312820','#493726','#171313')
   c.strokeStyle='#c58846';c.lineWidth=3
   c.beginPath();c.roundRect(-137,-248,274,496,37);c.fill();c.stroke()
   c.drawImage(room('Lgate'),0,0,62,81,-115,-196,230,392)
   c.fillStyle='#251f1ddc';c.fillRect(-116,-197,232,394)
   for(let j of [-1,1])for(let i of [-1,1]){
    let x=j*103,y=i*212;c.fillStyle=grad(x-6,y-9,x+6,y+9,'#eec585','#986438','#110f0d')
    c.beginPath();c.arc(x,y,11,0,7);c.fill()
   }
   c.fillStyle=grad(-120,0,125,0,'#130d0a','#b28d5c','#664328','#bba672','#281d17')
   c.fillRect(-221+118*pull,-158,413,58);c.fillStyle='#130d0a';c.fillRect(-215+118*pull,-148,388,8)
   at(0,0,turn*1.35,1,()=>{
    c.fillStyle=grad(-74,-61,64,81,'#fbd08b','#37241b','#b49768','#261814')
    c.beginPath();c.arc(0,0,92,0,7);c.fill()
    c.strokeStyle='#211c16';c.lineWidth=5;c.stroke()
    c.fillStyle='#090909';c.beginPath();c.arc(0,0,25,0,7);c.fill()
    c.fill(new Path2D('M-11 0L-19 66H19L11 0Z'))
   })
  })
 }
 const duration={first:4500,direct:3900,via:5600,door:4200}[kind]||4500,t=(f.still?duration:f.ageMs)/1000
 const mix=(a,b,u)=>a+(b-a)*u,s=(a,b)=>{let u=max(0,min(1,(t-a)/(b-a)));return u*u*(3-2*u)}
 let kx=592,ky=497,fx=1880,fy=710,gx=875,gy=-470,ko=0,fo=0,go=0,X=kx,Y=ky,angle=0,turn=0,pull=0,hang=0
 if(kind==='first'){
  let a=s(.16,2.06),b=s(2.12,2.54),d=s(2.55,3.98)
  X=mix(873,kx,a);Y=mix(292,ky,a)-54*sin(a*PI)
  gx=X+410*d;gy=Y-890*d;go=b
  kx-=498*(1-s(.26,1.91));ky+=173*(1-a)
  ko=1-b;angle=.09*sin(a*PI*2)
 }else if(kind==='direct'){
  let z=s(.27,1.23),drop=max(0,min(1,(t-1.42)/.45)),take=s(1.91,3.44)
  kx+=155*z-226*take;ky-=84*z-67*take
  fx-=1133*s(.02,1.36)-267*take;fy-=113*z+82*take
  ko=s(1.24,1.51);fo=1-s(1.87,2.13)
  X=592+155*z+267*take;Y=497-84*z+184*drop*drop-82*take+8*sin(PI*take)
  angle=-.23*sin(drop*PI)+.17*exp(-5*take)*sin(21*take)
 }else if(kind==='via'){
  let a=s(.07,1.25),b=s(1.59,3.51),d=s(3.92,5.48)
  fx=1630-581*s(2,3.39);fy=632-121*s(2,3.42)
  X=592+457*b;Y=497-221*sin(b*PI)+14*b
  gx=X+476*(1-a)+287*d;gy=Y-875*(1-a)-144*d
  kx-=492*s(1.72,2.99);ky+=261*s(1.72,2.99)
  ko=s(1.44,1.67);go=1-s(1.24,1.53)+s(3.62,3.95);fo=1-s(3.57,3.83)
  angle=-.23*sin(2*PI*b)
 }else{
  let a=s(.34,2.02)
  turn=s(2.06,2.93);pull=s(2.72,3.25)
  X=kx=592+205*a;Y=ky=497-26*a+71*turn
  angle=-.08*sin(a*PI);hang=a
 }
 c.save();plate()
 haze(178,336,798,858,'#824419',.54);haze(1363,807,671,790,'#235469',.31)
 if(kind==='door')lock(turn,pull)
 else {
  alpha(.79,()=>im('katAir',313,282,557))
  let breathe=kind==='first'?s(2.12,2.86):1
  alpha(.81*(1-breathe),()=>im('fedAir',1286,288,571))
  alpha(.81*breathe,()=>im('fedEase',1286,288,571))
 }
 for(let i=0;i<8;i++){let x=i*217+51;alpha(.24,()=>im('caustic',x,1091+23*sin(t*2+i),281+37*sin(t+i)))}
 let greenHere=kind==='via'||kind==='first',fedHere=kind==='via'||kind==='direct'
 let gd=1
 if(greenHere)green(gx,gy,gd,false,go)
 if(fedHere)fed(fx,fy,false,fo)
 kat(kx,ky,false,ko)
 // Contact shade shortens as the metal lands.
 let dist=min(Math.hypot(X-kx,Y-ky),Math.hypot(X-fx,Y-fy),Math.hypot(X-gx,Y-gy))
 haze(X+10,Y+39+dist*.2,169,121,'#130e10',.65*(1-min(1,dist/131)))
 at(X,Y,angle,1,()=>{
   let torque=kind==='door'?turn:0
   c.shadowColor='#080812bd';c.shadowOffsetX=8;c.shadowOffsetY=10;c.shadowBlur=5
   im('keyring',0,0,223)
   for(let i of [-1,1,0]){
    let a=.34*i+.062*sin(t*6+i)*sin(PI*t*1000/duration)
    if(i===-1&&kind==='door')a+=1.53*hang
    let x=i*55,y=i?54:78
    if(i===-1&&kind==='door'){x=79*sin(1.13*hang-.0+turn*.47)-55*(1-hang);y=54*(1-hang)+79*cos(1.13*hang+turn*.47)*hang}
    if(i===-1&&kind==="door")a=mix(a,Math.atan2(1060-X-x,533-Y-y),hang);at(x,y,-a,1,()=>{
     let W=116,H=280
     if(i===-1&&kind==='door'){let vx=1060-X-x,vy=533-Y-y;H+=(Math.hypot(vx,vy)+18-H)*hang;W*=1-.56*turn}
     c.drawImage(field('ward'),-W*.5,-16,W,H)
    })
   }
 })
 if(greenHere)green(gx,gy,gd,true,go)
 kat(kx,ky,true,ko)
 if(fedHere)fed(fx,fy,true,fo)
 let m=c.createRadialGradient(784,542,421,784,542,918)
 m.addColorStop(0,'#08101e00');m.addColorStop(.67,'#07101b21');m.addColorStop(1,'#060b15bd')
 c.fillStyle=m;c.fillRect(0,0,1568,1120);c.restore()
 return {ring:[X,Y],kat:[kx,ky],green:[gx,gy],fed:[fx,fy],dist}
}