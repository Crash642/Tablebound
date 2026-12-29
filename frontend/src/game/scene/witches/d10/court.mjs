// Система координат Lbare. Неподвижная стопа и дуга переноса заданы на доске.
const cache=new WeakMap()
function sheet(im){
 if(cache.has(im))return cache.get(im)
 const cv=()=>{let a=document.createElement('canvas');a.width=a.height=544;return a}
 const body=cv(),shade=cv()
 cache.set(im,{body,shade});return cache.get(im)
}
export function draw(c,f){
 let t=f.still?4200:Math.min(4200,Math.max(0,f.ageMs)),A=f.assets,im=A['art/rooms_Lbare.webp'],sword=A['art/rooms_sabre.webp']
 let {sin,cos,PI,max,min,hypot,floor,atan2}=Math
 const s=(a,b,x=t)=>{let r=max(0,min(1,(x-a)/(b-a)));return r*r*(3-2*r)}
 let u=s(0,2180),give=s(2340,3670),pace=12*u,j=min(11,floor(pace)),r=pace-j
 function route(a){return [504+112*a-18*sin(PI*a),952-224*a]}
 const [x,y]=route(u),w=sin(PI*pace),bob=4*w*w,lean=(1-give)*sin(u*PI)*.1
 let {body,shade}=sheet(im),g=body.getContext('2d'),sh=shade.getContext('2d')
 g.setTransform(2,0,0,2,272,272);g.clearRect(-136,-136,272,272)
 const move=(x,y,a,z,fn)=>{g.save();g.translate(x,y);g.rotate(a);g.scale(z,z);fn();g.restore()}
 const crop=(d)=>{g.save();g.clip(new Path2D(d));g.drawImage(im,0,0);g.restore()}
 function spot(X,Y,rx,ry,p){
 c.save();c.translate(X,Y);c.scale(rx,ry);let k=c.createRadialGradient(0,0,0,0,0,1);k.addColorStop(0,'#100d1c');k.addColorStop(1,'#130b1b00');c.globalAlpha*=p;c.fillStyle=k;c.fillRect(-1,-1,2,2);c.restore()}
 spot(x,y+47,62,20,.62)
 const feet=[]
 function leg(X,Y,U,V,side,lower){
  let d=hypot(U-X,V-Y)
  move(X,Y,atan2(X-U,V-Y),1,()=>{
   let w=lower?9:13
   g.beginPath();g.moveTo(-w*.8,-6);g.quadraticCurveTo(-w*1.52,d*.5,-w*.61,d+4);g.lineTo(w*.68,d+4);g.quadraticCurveTo(w*1.56,d*.42,w*.78,-6);g.closePath();g.clip()
   g.drawImage(im,side<0?108:142,lower?147:126,26,lower?17:31,-w*1.22,-7,w*2.44,d+13)
   let h=g.createLinearGradient(-w,0,w,0)
   ;['#08182fc7','#668eb527','#080c2499'].forEach((col,i)=>h.addColorStop(i*.5,col));g.fillStyle=h;g.fillRect(-17,-8,34,d+16)
   if(lower){g.fillStyle='#172033';g.fillRect(-8,d-3,16,4)}
  })
 }
 for(let k=0;k<2;k++){
  let sign=k?1:-1,plant=j%2===k
  let pin=n=>route(n<=0?0:n>=11?1:(n+.5)/12),a=pin(plant?j:j-1),b=pin(plant?j:j+1)
  let m=s(.01,.99,r),lift=plant?0:sin(m*PI)
  let fx=a[0]+(b[0]-a[0])*m+sign*13,fy=a[1]+(b[1]-a[1])*m+53-sign*2
  feet.push({plant:plant||u===1,x:fx,y:fy})
  spot(fx,fy+2,15,7,.94-.71*lift)
  let X=fx-x+sign*lift*2,Y=fy-y-6*lift,H=sign*10+2*w,K=13-bob
  let nx=H+(X-H)*.53+sign*(2+lift*3),ny=K+(Y-K)*.48-7*lift
  move(X,Y,.05*sign-.44+lift*.41,.59,()=>g.drawImage(im,111,170,23,39,-11,-20,23,39))
  leg(nx,ny,X,Y-6,sign,true);leg(H,K,nx,ny,sign,false)
 }
 const arm=.12*w+.45*give,torso=2*w
 let grip
 move(torso,-bob-2*give,lean,.577,()=>{
  g.translate(-143,-100)
  move(90,38,arm,1,()=>{
    g.translate(-90,-38)
    crop('M24 28L79 0H107L104 57L80 57L68 65L49 75L30 60Z')
    move(53,66,3.54-.89*give-.09*w,1,()=>{
      // A single weapon turns inside the palm. The guard leads the presentation.
      let Y=-137+51*give
      g.drawImage(sword,-15,Y,30,158)
      let M=g.getTransform()
      grip=[x+(M.e-272)/2,y+(M.f-272)/2]
    })
    for(let i=0;i<4;i++){
     g.lineCap='round';g.lineWidth=5;g.strokeStyle='#57291a';g.beginPath();g.moveTo(46+i*3,63);g.lineTo(47+i*3,70);g.stroke()
     g.lineWidth=3.3;g.strokeStyle=i===0?'#ab6132':'#ebb376';g.stroke()
    }
    g.fillStyle='#f0bd85';g.beginPath();g.ellipse(58,62,4,8,-.52,0,2*PI);g.fill()
  })
  crop('M86 0H236V129L202 148L171 138L102 123L86 104L101 68L83 52Z')
 })
 sh.globalCompositeOperation='copy';sh.drawImage(body,0,0);sh.globalCompositeOperation='source-in';sh.fillStyle='#0a1021';sh.fillRect(0,0,544,544)
 c.save();c.translate(x,y+55);c.transform(1,0,f.variant==='dark'?.12:-.15,.42,0,0);c.globalAlpha*=.53;c.drawImage(shade,-136,-191,272,272);c.restore()
 g.globalCompositeOperation='source-atop'
 const warm=f.variant!=='dark',light=g.createLinearGradient(-68,-46,35,43)
 light.addColorStop(0,warm?'#ffcd724d':'#20285989');light.addColorStop(.39,warm?'#eea36409':'#1a245057');light.addColorStop(1,'#12162e63')
 g.fillStyle=light;g.fillRect(-136,-136,272,272);g.globalCompositeOperation='source-over'
 c.drawImage(body,x-136,y-136,272,272)
 return {feet,grip,x,y}
}
