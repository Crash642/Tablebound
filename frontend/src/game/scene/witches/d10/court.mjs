// Система координат Lbare. Неподвижная стопа и дуга переноса заданы на доске.
const cache=new WeakMap()
function sheet(im){
 if(cache.has(im))return cache.get(im)
 const cv=()=>{let a=document.createElement('canvas');a.width=a.height=544;return a}
 const body=cv(),shade=cv()
 cache.set(im,{body,shade});return cache.get(im)
}
export function draw(c,f){
 const halt=f.variant==='halt'||f.variant==='halt-dark',dark=f.variant==='dark'||f.variant==='halt-dark'
 let t=halt?2200:f.still?(f.ageMs<=2200?2200:4200):Math.min(4200,Math.max(0,f.ageMs)),A=f.assets,im=A['art/rooms_Lbare.webp'],sword=A['art/rooms_sabre.webp']
 let {sin,cos,PI,max,min,hypot,floor,atan2}=Math
 const s=(a,b,x=t)=>{let r=max(0,min(1,(x-a)/(b-a)));return r*r*(3-2*r)}
 const entering=t<2180
 let u=s(0,2180),give=s(2340,3670)
 // Board Y at the boundaries of the strides. Shorter steps in the turn and into the halt.
 const lane=[1130,1100,1070,1040,1010,980,950,920,890,860,832,808,786,765,745,736,728]
 function route(Y){
  const z=min(1,max(0,(860-Y)/132))
  return [506+110*z*z*(2-z),Y]
 }
 const [x,y]=route(1130-402*u)
 let j=0
 while(j<15&&y<=lane[j+1])j++
 let r=(lane[j]-y)/(lane[j]-lane[j+1])
 const pace=entering?j+r:12
 function pin(n){
  if(n<0)return route(lane[0])
  if(n>=15)return route(728)
  return route((lane[n]+lane[n+1])*.5)
 }
 const w=sin(PI*pace),bob=4*w*w,lean=(1-give)*sin(u*PI)*.1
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
  let a=pin(plant?j:j-1),b=pin(plant?j:j+1)
  let m=s(.01,.99,r),lift=plant?0:sin(m*PI)
  let fx=a[0]+(b[0]-a[0])*m+sign*13,fy=a[1]+(b[1]-a[1])*m+53-sign*2
  feet.push({plant:plant||u===1,x:fx,y:fy})
  spot(fx,fy+2,15,7,.94-.71*lift)
  let X=fx-x+sign*lift*2,Y=fy-y-6*lift,H=sign*10+2*w,K=13-bob
  let nx=H+(X-H)*.53+sign*(2+lift*3),ny=K+(Y-K)*.48-7*lift
  move(X,Y,.05*sign-.44+lift*.41,.59,()=>g.drawImage(im,111,170,23,39,-11,-20,23,39))
  leg(nx,ny,X,Y-6,sign,true);leg(H,K,nx,ny,sign,false)
 }
 const roll=s(2340,3310),arm=.12*w-.53*roll,torso=2*w
 let grip,guard,pommel,blade,open=s(2640,2980)*(1-s(3360,3570))
 move(torso,-bob-2*give,lean,.577,()=>{
  g.translate(-143,-100)
  move(90,38,arm,1,()=>{
    g.translate(-90,-38)
    crop('M43 40L68 16L84 10L107 8L104 57L78 57L64 51L60 57L47 54Z')
    // Wrist rolls under the guard. Fingers unlock before it passes to the far side.
    const flip=s(2460,3540),hold=s(2960,3320),off=16*sin(PI*hold)
    move(54+9*roll,62-4*(1-roll),.21*flip-.09*w,1,()=>{
     let skin=g.createLinearGradient(-7,1,9,13)
     skin.addColorStop(0,'#ffdea2');skin.addColorStop(.46,'#cb884c');skin.addColorStop(.88,'#84502b');skin.addColorStop(1,'#563721')
     function brush(X,Y,x1,y1,x2,y2,weight,color){
       g.lineCap='round';g.beginPath();g.moveTo(X,Y);g.quadraticCurveTo(x1,y1,x2,y2)
       g.lineWidth=weight+1.35;g.strokeStyle='#4b2d1f';g.stroke()
       g.lineWidth=weight;g.strokeStyle=color;g.stroke()
     }
     brush(0,-5,-1,7,off*.73,11,14,skin)
     let angle=3.54-.71*flip+.53*roll
     move(off*.67,9,angle,1,()=>{
       const h=143-45*hold
       let M=g.getTransform()
       function world(u,v){return [x+(M.a*u+M.c*v+M.e-272)*.5,y+(M.b*u+M.d*v+M.f-272)*.5]}
       blade=[world(0,-h),world(0,124-h)];grip=world(0,0);guard=world(0,129-h);pommel=world(0,155-h)
       // Thumb opposes the palm, handle stays rigid while fingers fan outward.
       brush(-6,-5,-14,2,-6,9,5,skin)
       if(open>.01)for(let i=0;i<4;i++){
         let v=i*3.3-5
         brush(-4,v,-10,v*.94,-6-open*(9-Math.abs(i-1.4)*2),v*(1+open*.83),3.7,skin)
       }
       g.drawImage(sword,-15,-h,30,158)
       for(let i=0;i<4;i++){
        let v=i*3.4-5,fold=1-open
        if(fold>.01){
         g.save();g.globalAlpha*=fold
         brush(-6,v,-2,v-2,4.6-open*8,v+.75,3.8,skin);g.restore()
        }
       }
       brush(6,5,8,2,2+open*4,-3,4.7,skin)
     })
    })
  })
  crop('M86 0H236V129L202 148L171 138L102 123L86 104L101 68L83 52Z')
 })
 sh.globalCompositeOperation='copy';sh.drawImage(body,0,0);sh.globalCompositeOperation='source-in';sh.fillStyle='#0a1021';sh.fillRect(0,0,544,544)
 if(!f.noShadow){c.save();c.translate(x,y+55);c.transform(1,0,dark?.12:-.15,.42,0,0);c.globalAlpha*=.53;c.drawImage(shade,-136,-191,272,272);c.restore()}
 g.globalCompositeOperation='source-atop'
 const warm=!dark,light=g.createLinearGradient(-68,-46,35,43)
 light.addColorStop(0,warm?'#ffcd724d':'#20285989');light.addColorStop(.39,warm?'#eea36409':'#1a245057');light.addColorStop(1,'#12162e63')
 g.fillStyle=light;g.fillRect(-136,-136,272,272);g.globalCompositeOperation='source-over'
 c.drawImage(body,x-136,y-136,272,272)
 return {feet,grip,guard,pommel,blade,open,x,y,phase:t<=2200?"halt":"offer"}
}
