function fair9(canvas,B){
 const c=canvas.getContext('2d'),{sin,cos,PI,abs,max,min}=Math
 const tau=PI*2, sat=x=>min(1,max(0,x)),ease=x=>sat(x)**2*(3-2*sat(x)),lerp=(x,y,u)=>x+(y-x)*u
 const sil={},art={};let only=false
 function dupe(im){let f=document.createElement('canvas');f.width=im.width;f.height=im.height;return f}
 let day=dupe(B.noon),g=day.getContext('2d')
 g.filter='saturate(62%) brightness(99%)';g.drawImage(B.noon,0,0);g.filter='none'
 g.globalCompositeOperation='soft-light';g.fillStyle='#669ad1';g.fillRect(0,0,day.width,day.height)
 // B5.2: what the gates of the wedding stand on. The post and the rail are cut out of this very painting; the post is set upright.
 const cutting=(w,h,f)=>{let m=document.createElement('canvas');m.width=w;m.height=h;let g=m.getContext('2d');f(g);return m}
 B=Object.assign(Object.create(B),{post9:cutting(34,88,g=>{g.beginPath();g.moveTo(5.5,84);g.lineTo(5.5,33);g.quadraticCurveTo(-.5,27,-.5,14);g.ellipse(13.4,14.2,13.9,13.8,0,PI,0);g.quadraticCurveTo(27.8,24,28.6,34);g.lineTo(29.4,84);g.quadraticCurveTo(17,89,5.5,84);g.closePath();g.clip()
  g.transform(1,0,-.278,1,17-353.2+.278*1044,-1030);g.drawImage(B.noon,0,0,1568,1120)}),
  rail9:cutting(78,13,g=>{g.beginPath();g.roundRect(0,0,78,13,4);g.clip();g.drawImage(B.noon,-1122,-1055,1568,1120)})})
 function shadow(k){
 if(sil[k])return sil[k]
 let m=dupe(B[k]),g=m.getContext('2d');g.drawImage(B[k],0,0)
 g.globalCompositeOperation='source-in';g.fillStyle='#100d21';g.fillRect(0,0,m.width,m.height)
 return sil[k]=m
 }
 function lit(k,n){
 if(!n)return B[k]
 let v=k+n;if(art[v])return art[v];let b=B[k],f=dupe(b),g=f.getContext('2d')
 g.drawImage(b,0,0);g.globalCompositeOperation='source-atop'
 let a=g.createLinearGradient(n>0?0:b.width,0,n>0?b.width:0,b.height*.57)
 a.addColorStop(0,'#ffbb5a8a');a.addColorStop(.35,'#ff90431b');a.addColorStop(.8,'#07123157');a.addColorStop(1,'#16102e82')
 g.fillStyle=a;g.fillRect(0,0,b.width,b.height);return art[v]=f
 }
 const move=(x,y,r,f,sx=1,sy=sx)=>{c.save();c.translate(x,y);if(r)c.rotate(r);c.scale(sx,sy);f();c.restore()}
 function oval(x,y,w,h,col,ang=0){if(only)return;c.beginPath();c.ellipse(x,y,max(.01,w),max(.01,h),ang,0,tau);c.fillStyle=col;c.fill()}
 function haze(x,y,w,h,color){if(only)return;move(x,y,0,()=>{let a=c.createRadialGradient(0,0,0,0,0,1);a.addColorStop(0,color);a.addColorStop(1,color.slice(0,7)+'00');c.fillStyle=a;c.fillRect(-1,-1,2,2)},w,h)}
 function stroke(x,y,X,Y,color,w){if(only)return;c.strokeStyle=color;c.lineWidth=w;c.beginPath();c.moveTo(x,y);c.lineTo(X,Y);c.stroke()}
 function grad(x,y,X,Y,...cols){let a=c.createLinearGradient(x,y,X,Y);cols.forEach((v,i)=>a.addColorStop(i/(cols.length-1),v));return a}
 const alpha=(a,f)=>{if(a>.001){c.save();c.globalAlpha*=sat(a);f();c.restore()}}
 function barrel(x,y){
 move(x,y,0,()=>{
 haze(20,59,109,51,'#22121bdc')
 for(let j=50;j>=0;j-=2){let d=65+4*sin(j*.062)
 oval(0,j,d,47,j===46||j===9?grad(-62,0,61,0,'#442018','#d6ad7b','#635243','#332320'):grad(-62,0,61,0,'#552510','#b8733c','#763b1f','#2c170e'))}
 for(let j=0;j<13;j++){let a=j*.255;stroke(63*cos(a),47*sin(a),65*cos(a),47*sin(a)+47,'#24140f8a',1.7)}
 oval(0,0,67,48,'#482a1a');oval(0,-2,66,47,'#eac598');oval(0,-2,60,42,grad(-55,-23,30,44,'#955129','#ce9150','#8a522d'))
 for(let j=-3;j<4;j++){let x=16*j,h=42*Math.sqrt(1-(x/61)**2);stroke(x,-2-h,x,h-2,'#4f301bba',2);stroke(x+1,-2-h,x+1,h-4,'#ffdfa780',1)}
 })
 }
 return (e,t,o)=>{
 let k=e.id,a=o.env?(e.id==='sunset'?t*(1-ease((t-2.27)/.38)):t):0,h=e.d,p=t/h,u=(s,d,t1=t)=>ease((t1-s)/(d-s)),win=(x,y,z)=>u(x,y)*(1-u(y,z)),bump=(x,r)=>max(0,1-abs(t-x)/r)
 only=!!o.castOnly;let post=e.post, dusk=k==='sunset'?u(0,2.65):Number(e.night||post||false),N=post?1-u(.1,2.4):dusk
 const m={people:[],pins:{},phase:dusk,drop:null}
 c.save();c.lineCap='round';c.lineJoin='round'
 if(!o.noFloor){c.drawImage(day,0,0,1568,1120);alpha(dusk,()=>c.drawImage(B.eve,0,0,1568,1120));if(o.light)alpha(N*(.86+.024*sin(8*a)),()=>c.drawImage(B.feast,0,0,1568,1120))
 if(!o.light)alpha(.32*(1-dusk),()=>{c.fillStyle='#203650';c.fillRect(0,0,1568,1120)})
}
 function obj(key,x,y,size,ang=0,actor=false,dz=0,walk=0,mirror=1){if(c.globalAlpha<.002)return;if(o.castOnly&&!actor)return;
 let im=B[key],s=size/max(im.width,im.height),w=im.width*s,h=im.height*s
 if(key==='gate')h*=.34
 // B5.2: whoever walks past the middle of the yard is lit from the other side by degrees, and so turns the shadow
 let side=actor?max(-1,min(1,(769-x)/110)):x<769?1:-1,z=actor?h*.39:h*.21
 if(actor&&o.noCast)return; if(actor)m.people.push({k:key,x,y,size,opacity:c.globalAlpha})
 if(!o.noShadow)haze(x+3,y+z,w*.77,h*(actor?.22:.56),'#190e19dc')
 let dx=o.light?lerp(-.23,side*.22,dusk)*size:0
 if(!o.noShadow)move(x,y+z,ang,()=>{c.transform(mirror,0,-dx/(h*.65),.57,0,0);alpha((o.light?.54:.32)*(1-dz/220),()=>c.drawImage(shadow(key),-w/2,-h*.89,w,h))})
 let f=sin(t*14)*walk
 move(x+2*f,y-dz-2*abs(f),ang+.027*f,()=>{
 const body=i=>{
 if(!actor)c.drawImage(i,-w/2,-h/2,w,h)
 else{
 let v=.79,hi=i.height*v
 c.drawImage(i,0,0,i.width,hi,-w/2,-h/2,w,h*v+.3)
 for(let j of [0,1]){let lift=max(0,f*(2*j-1))*6;c.drawImage(i,j*i.width/2,hi,i.width/2,i.height-hi,(j-1)*w/2,h*(v-.5),w/2+.15,h*(1-v)-lift)}
 }}
 // B5.2: the lamps take the figures over by degrees, not all of them in one frame
 let warm=o.light?ease((N-.4)/.24):0,near=side<0?-1:1,far=.5-abs(side)/2
 if(warm<1)body(B[key])
 if(warm)alpha(warm,()=>body(lit(key,near)))
 if(warm&&far>.01)alpha(warm*far,()=>body(lit(key,-near)))
 },mirror,1)
 }
 const allowed=k=>e.ids.has(k)
 const taken=(x,y)=>e.busy.some(([i,j])=>abs(112*i+56-x)<89.6&&abs(112*j+56-y)<89.6)
 let man=(key,x,y,s=119,ang=0,dz=0,step=0,z=1,tag=null)=>{
   if(tag?!allowed(tag):taken(x,y))return
   obj(key,x,y,s,ang,true,dz,step,z)
 }
 const deep=.94                              // how much of a step to the north is seen from above
 // a thing of wood: the day of the board, then its lamps; `f` draws one picture of it; `dark`: it goes dark with the fence it leads to
 const timber=(k,x,f,dark=0)=>{f(B[k]);let n=o.light&&!dark?x<769?1:-1:0,a=n?ease((N-.4)/.24):0;if(a)alpha(a,()=>f(lit(k,n)));if(!n&&N)alpha((dark||.3)*N,()=>f(shadow(k)))}
 const skew=()=>o.light?lerp(-.23,.22,dusk):-.05
 function pillar(x,y,h=92){const w=h*34/88
  haze(x+2,y-1,w*.95,h*.13,'#140c18e6')
  if(!o.noShadow)alpha(o.light?.5:.3,()=>{c.save();c.translate(x,y-2);c.transform(1,0,-skew()*1.6,.6,0,0);c.drawImage(shadow('post9'),-w/2,-h,w,h);c.restore()})
  timber('post9',x,m=>c.drawImage(m,-w/2+x,y-h,w,h))}
 function rail(x,y,X,Y,h=12){const l=Math.hypot(X-x,Y-y),r=Math.atan2(Y-y,X-x),n=max(1,Math.round(l/84))
  if(!o.noShadow)alpha(.34,()=>move(x-4,y+15,r,()=>{for(let j=0;j<n;j++)c.drawImage(shadow('rail9'),j*l/n,-h*.3,l/n+.5,h*.7)}))
  timber('rail9',x,m=>move(x,y,r,()=>{for(let j=0;j<n;j++)c.drawImage(m,j*l/n,-h/2,l/n+.5,h)}),.56)}
 // Two boards between two posts. `v`: 0 = shut, 1 = open into the yard. A board turns on the post it hangs on; its foot goes round
 // on the ground, its height stays its height, and the edge of the wood is seen when it comes round.
 function gatePair(x,y,r,W,v){
  const im=B.gate,h=W*im.height/im.width*.34,w=W/2,th=1.24*v,X=x+W*cos(r),Y=y+W*sin(r),iw=im.width/2
  const boards=[[x,y,r-th,0],[X,Y,PI+r+th,1]].map(([x,y,f,i])=>({x,y,i,a:cos(f)*(i?-1:1),b:deep*sin(f)*(i?-1:1),nx:-sin(f),ny:deep*cos(f)}))
  const face=({x,y,i,a,b},m,dx=0,dy=0,sk=0,fl=1,top=-h/2)=>{c.save();c.translate(x+dx,y+dy);c.transform(a,b,sk,fl,0,0);c.drawImage(m,i*iw,0,iw,im.height,i?-w-.5:0,top,w+.5,h);c.restore()}
  for(let q of boards){haze(q.x+(q.i?-1:1)*q.a*w*.5,q.y+(q.i?-1:1)*q.b*w*.5+h*.42,abs(q.a)*w*.62+15,h*.3+abs(q.b)*w*.5,'#190e19c4')
   if(!o.noShadow)alpha(o.light?.5:.3,()=>face(q,shadow('gate'),0,h*.42,-skew()*1.6,.57,-h))}
  for(let q of boards){const s=(q.i?-1:1)*(q.ny>0?-1:1)
   for(let j=th>.05?4:0;j>=0;j--)timber('gate',x,m=>{const dx=j*q.nx*s,dy=j*q.ny*s;face(q,m,dx,dy);if(j)alpha(.55,()=>face(q,shadow('gate'),dx,dy))})
   if(th)alpha(.26*sin(th),()=>face(q,shadow('gate')))}
  const foot=h*.5+5
  pillar(x-7,y+foot);pillar(X+7,Y+foot)
 }
 // the fence goes on from the posts to the painted one; the way between the two gates is the way the guests come in by
 const gates=v=>{if(o.castOnly)return;rail(452,944,356,1040);rail(451,968,358,1066);rail(1090,948,1108,1040);rail(856,944,861,1052)
  gatePair(462,936,-.12,237,v);gatePair(863.7,925.5,.06,217,0)}
 // The lad stands behind the left board with his hands on it and goes round with it: always on the same side, never through it.
 const keeper=v=>{const f=-.12-1.24*v;man('holdDoor',462+72*cos(f)+31*sin(f),936+deep*(72*sin(f)-31*cos(f)),118,.03*v,0,.5*sin(PI*min(1,v)),-1)}
 const lamps=[[235,218],[669,155],[930,155],[1361,205],[1442,688],[894,901],[280,840]]
 for(let [j,[x,y]]of lamps.entries()){
 let l=o.light?sat(2.4*N-.2*(j%5)):0
 stroke(x+3,y+14,x+5,y+67,'#3c2017',8);stroke(x,y+11,x+2,y+66,'#ac7443',2)
 haze(x,y+63,44,12,'#1a0d1ba8')
 if(l)alpha(l,()=>haze(x,y,123,115,'#ff932fdd'))
 obj('lamp',x,y,49);alpha(l,()=>{oval(x,y+5,7,10+sin(7*a+x),'#fff1a7');haze(x,y+4,39,42,'#ffbc39c9')})
 }
 let kn=k==='rim',jump=k==='jump',go=k==='gate',landed=k==='sunset'||go||e.dog||['greet','ost','call'].includes(k)
 let swing=go?win(.17,.62,1.86):kn?.03*bump(1.409,.16):0
 if(!post)alpha(1-u(.18,1.3,k==='sunset'?t:dusk*3),()=>keeper(swing))
 gates(swing)
 obj('feastTable',1260,268,313,.058)
 obj('clothRed',358,352,186,-.08);obj('breadDish',347,354,68,.18)
 obj('Lshop',325,564,193,-.078);obj('rolls',317,555,100,-.06)
 obj('produce',1397,519,131,.12)
 let spill=jump?sin(max(t-.856,0)*18)*(1-u(.9,1.73)):0
 haze(726,663,92,29,'#1d0c18dc');obj('barrel',728,611,137);oval(728,557,39,12,grad(701,558,765,558,'#94592f','#d1a568','#81502b'));for(let i=-2;i<=2;i++)stroke(728+11*i,549,728+11*i,566,'#63371d',1);obj('apples',812+8*spill,654,68,.21*spill)
 if(!post){
 if(allowed('yav'))obj('worried',392,499,151,-.11,true);if(allowed('hor'))obj('horp',1176,604,116,.07,true)
 man('ostap',504,280,122,0,0,0,1,'ost')
 if(k==='ost'||k==='call'){
 let bone=k==='call',h=win(.23,1,2.56)
 obj(bone?'whistle':'bootSolo',552,320-49*h,bone?42:61,.42-.75*h)
 if(!bone){oval(566,302-49*h,9,11,'#693117');oval(566,300-49*h,8,9,'#f4ac49');oval(566,300-49*h,5,6,'#4b2112')}
 }
 let carry=5*sin(a*1.78),v=9*sin(a*.82)

 // One travelling character per role. At dusk only the unpaired extras go out.
 let change=k==='sunset',P=change?u(.03,2.60):dusk,W=4*P*(1-P)
 let slide=(key,x,y,endX,endY,r1,r2,z,endAngle,bend,tilt,b2,t2,mirror=1)=>{
   let q=sin(PI*P)
   obj(key,lerp(x,endX,P)+q*bend+sin(2*PI*P)*b2,lerp(y,endY,P)+q*tilt+sin(2*PI*P)*t2,lerp(r1,r2,P),lerp(z,endAngle,P)+.04*W*sin(a*8),true,0,.87*W,mirror)
 }
 // Keep the original shot if no map state was passed. With a map, draw in
 // the order of the incoming evening so the two full boards dissolve cleanly.
 const match=()=>slide('match',1151,393,508,739,159,159,0.09,0.05,-47,-98,18,38),
       helper=()=>slide('helper',187,806,512,838,111,113,-0.18,0.08,-20,26,-9,13),
       lute=()=>slide('lute',1079,699,1249,862,118,115,-0.14,-0.12,-18,22,-1,-21),
       fiddle=()=>slide('fiddle',1200,747,1123,854,121,122,0.18,0.08,23,-91,2,-1),
       red=()=>slide('guestRed',1068,281,1017,399,119,120,0.07,0,-56,46,22,-17),
       blue=()=>slide('guestBlue',1384,376,1352,696,118,117,-0.15,-0.12,-54,-8,-6,-1),
       partner=()=>slide('guestBlue',540,762,1102,385,120,119,-0.08,0,-11,-221,-26,9,-1),
       guest=()=>slide('guestRed',1341,806,384,826,116,122,-0.14,0.12,0,14,0,17,-1),
       fedor=()=>slide('calm',732,723,1288,392,120,121,0.1,-0.17,75,-70,33,-26)
 if(change&&e.legacy){
  match();helper();lute();fiddle();red();blue();partner();guest()
 }
 if(!change&&!dusk){
  man('helper',187+v,806,111,-.18,0,.22)
  man('guestBlue',540,762,120,-.08,0,0,-1)
  man('guestRed',1068,281,119,.07)
  man('guestBlue',1384,376,118,-.15)
  man('match',1151,393,159,.09)
  man('lute',1079,699,118,-.14)
  man('fiddle',1200,747,121,.18)
  man('guestRed',1341,806,116,-.14,0,0,-1)
 }
 alpha(1-u(.18,1.3,change?t:dusk*3),()=>{
 man('carryBench',298+v,815+carry*.14,128,.017,0,.3)
 obj('Lplank',235+v,818+carry*.12,188,.061);for(let x of [209,260,322])oval(x+v,816+carry*.12,6,4,'#d48644',.22)
 obj('breadDish',1130,277+4*sin(a),62)
 })
  let d=jump?u(.21,.92):landed?1:0,b=jump?win(0,.23,.49):0
 let rise=jump?127*sin(PI*d):0,lean=jump?win(1.02,1.41,2.64):0
 let n=kn?max(bump(.43,.17),bump(.694,.17)):0 // two blows 264 ms apart, his heel 715 ms after the second
 let x=728+4*d+74*sin(PI*d),y=529+194*d+9*b
 alpha(change?1:1-dusk,()=>{
 if(change&&e.legacy)fedor();else if(!change)man(d===1?'calm':jump&&d>0?'pledge':'fed',x,y,d===0?126:120,.1*d-.19*b+.051*n,rise)
 if(kn){let A=-.52+n*.52,X=672-9*cos(A)+26*n,Y=542+16*sin(-A)+8*n
 move(X-4,Y,-.89,()=>c.drawImage(B.grasp,0,-11,71,45),-1,1)
 oval(X,Y,8,6,'#f4cb92')
 if(n>.88)haze(X,Y,29,19,'#fff196e7')
 let h=bump(1.409,.21);if(t>.84)obj('bootSolo',754,573-18*win(.87,1.2,1.409),29,.08-.21*h);if(h>.64)haze(748,574,45,19,'#ffe5adcb')}
 if((jump||go)&&!o.heroes){let h=jump?u(.76,1.42)*(1-u(2.18,2.77)):0
 man('Lcossack',646+20*h,791-37*h,114,-.03+.19*h,0,0,-1)
 if(h>.45){move(737,704,-.35,()=>c.drawImage(B.grasp,-9,-6,58,42),-1,1)}
 }
 })
 if(e.dog==='ser2')man('ser',1064,840,73,-.11,0,0,1,e.dog)
 else if(e.dog==='ser1')man('curled',840,747,73,-.11,0,0,1,e.dog)
 else if(e.dog==='ser3')man('curled',616,842,73,.1,0,0,1,e.dog)
 obj('Lshop',869,710,162,.057)
 if(k==='pet'){let f=win(.15,.73,2.58);alpha(f,()=>obj('grasp',1095,914-56*f+4*sin(t*15)*f,70,1.37))}
 if(k==='whistle'){let f=win(.04,.44,1.63);move(704,719-32*f,.32,()=>c.drawImage(B.grasp,0,-9,40,28));if(f>.43)haze(706,696,25,15,'#f8dc9c91')}
 if(change&&!e.legacy){
  if(allowed('fed')&&!allowed('fed2'))alpha(1-dusk,()=>man('calm',732,723,120,.1,0,0,1,'fed'))
  if(allowed('fed2'))fedor()
  if(allowed('swa')){
   fiddle()
   lute()
  }
  if(allowed('dance')){
   red()
   partner()
  }
  if(allowed('gil'))blue()
 }
 alpha(dusk,()=>{
 let dance=k==='dance',song=k==='sing',sprig=k==='branch',v=sin(t*6),r=dance?v:0
 if(!change)man('calm',1288,392,121,-.17)
 if(!change){man('fiddle',1123,854,122,.08+(song?.095*v:0))
 man('lute',1249,862-(song?abs(v)*7:0),115,-.12,song?5*abs(v):0,song?.8:0)
 man('guestRed',1017+14*r,399-14*r,120,.09*r,0,dance?.97:0)
 man('guestBlue',1102+14*r,385+16*r,119,-.13*r,0,dance?.97:0,-1)
 if(dance){stroke(1047+r*14,393,1077+r*14,387,'#522a21',9);stroke(1048+r*14,390,1077+r*14,384,'#f2c083',5)}
 man('guestBlue',1352,696,117,-.12);}obj('branch',1400,641-(sprig?39*u(.15,1.06):0),102,sprig?.77*sin(4*t):.5)
 if(!change)man('guestRed',384,826,122,.12,0,0,-1)
 if(!change||e.legacy)man('taras',278,837,134,-.06)
 if(!change)man('match',508,739,159,.05)
 if(!change)man('helper',512,838,113,.08)
 if(k.startsWith('spar')){
 let w=k==='sparEnd'?1-u(.24,2.42):k==='spar'?u(.03,1):1,l=k==='sparIdle'?0:win(.16,.86,1.27)
 for(let j of [-1,1]){
 let lose=k===(j<0?'sparLoss':'sparWin'),bend=lose?u(1,1.59):0
 let x=531+j*(139-55*w-11*l),y=574+19*bend
 man(j<0?'Lrubaka':'Lcossack',x,y,116,-.11*j*l+.41*j*bend,0,.39*l,-j)
 let v=y-41+69*bend
 stroke(x-19*j,y,x-72*j,v,'#381912',10);stroke(x-19*j,y-1,x-72*j,v-2,'#d69b59',6)
 }
 }
 let table=k==='table'||k==='honey'||k==='warning'
 if(table){
 man('mother',1180,192,146,.14);man('LstepKat',1269,171,118,-.09)
 obj('clothRed',1232,258,124,.06)
 if(k==='honey'&&!o.detail)honey(1242,235,1.28)
 }
 })
 if(change&&!e.legacy){
  if(!taken(384,826))guest()
  alpha(dusk,()=>man('taras',278,837,134,-.06,0,0,1,'mate'))
  if(!taken(508,739))match()
  if(!taken(512,838))helper()
 }
 }else{
 for(let j=0;j<15;j++){let x=353+41*j,y=745+76*sin(j*4.1);obj(j%3?'Lleaf':'cup',x,y,j%3?31:36,j*.72)}
 obj('clothRed',1227,319,157,.4);obj('Lshop',867,708,157,.09)
 }
 if(o.env)for(let [x,y,w] of [[133,389,98],[75,413,131],[1495,654,124],[1411,1013,101],[189,1004,167],[321,1067,89],[1515,307,112],[1146,145,87]]){
 let A=.08*sin(a*2+x*.007)+.031*sin(a*3.1+y*.012)
 move(x,y,A,()=>obj('blossom',0,-w*.36,w,x%5*.6))}
 if(o.particles)for(let i=0;i<64;i++){
 let x=60+(i*339.73+17*a)%1455,y=83+(i*163.6)%954+18*sin(a+i)
 alpha(.26+.24*sin(i*4+a),()=>oval(x,y,1.6,2.7,'#ffeda1',i))}
 if(o.detail&&k==='honey'){
 c.fillStyle='#0b1021bd';c.fillRect(0,0,1568,1120)
 obj('Lplank',780,571,1288);obj('clothRed',775,589,953)
 honey(810,548,6)}
 function honey(x,y,S){
 move(x,y,-.08,()=>{
 let fall=u(.86,1.32),reach=win(1.4,2.34,3.63),stop=win(2.04,2.45,4.92),wipe=win(2.6,3.08,3.85)
 let a=-6+12*reach,b=14-29*reach,sp=-8*u(1.52,2.69)
 function arm(x0,y0,X,Y,col,edge){
 let h=Math.hypot(x0-X,y0-Y),q=Math.atan2(y0-Y,x0-X)
 move(X,Y,q,()=>{
 c.shadowColor='#351419aa';c.shadowBlur=1.8*S;c.shadowOffsetY=2*S
 c.fillStyle=grad(0,-12,0,12,'#331b18',edge,col,'#392124');c.beginPath();c.moveTo(-1,-7);c.lineTo(h,-12);c.lineTo(h,12);c.lineTo(-1,7);c.closePath();c.fill();c.shadowColor='#0000'
 for(let j=0;j<13;j++){stroke(3,-6+j,h,-11+1.8*j,j%2?'#260e132a':'#fff9d126',.67)}
 c.drawImage(B.grasp,B.grasp.width*.59,B.grasp.height*.005,B.grasp.width*.28,B.grasp.height*.56,-1,-8,10,16)
 })
 }
 function finger(x0,y0,X,Y,w){stroke(x0,y0,X,Y,'#7f3924',w+1.2);stroke(x0,y0-1,X,Y-1,grad(X,Y-6,X,Y+8,'#fbd496','#cb8151','#7c3516'),w);stroke(x0,y0-2,X,Y-2,'#ffe3a9',.6);oval(X,Y-1,w*.36,w*.21,'#f6cb9b')}
 arm(63,-20,29+a,b,'#ede3bc','#fcf4e4');stroke(23+a,b-7,25+a,b+6,'#b93527',4)
 finger(22+a,b,10+a,b,11);finger(a+14,b-3,a,b,5);finger(a+15,b+3,a+5,b+6,4)
 move(-6,-18+sp,0,()=>{
 stroke(-42,0,0,0,'#3e271e',5);stroke(-42,-1,0,-1,grad(-31,0,2,0,'#805120','#ffe199','#6d331a'),2.8)
 oval(0,0,10,5,grad(0,-4,2,6,'#371f10','#fff0b2','#724626','#25120a'));oval(0,-1,9,3.6,'#ffc951');oval(-2,-2,5,1,'#fff4c6')
 arm(-60,-27,-38,-6,'#485065','#979692');finger(-39,-5,-33,0,9)
 for(let j=0;j<3;j++)finger(-35+j*4,-4,-34+j*4,2,3.6)
 })
 if(t>.24&&t<3.18){
 let X=fall<1?-6:a,Y=fall<1?-14+24*fall**2:b-4
 let r=(1-u(2.95,3.18))*u(.24,.8);oval(X,Y,4*r,(fall<1?5:2.8)*r,'#963d08')
 oval(X,Y-.5,3.3*r,(fall<1?4.5:2.4)*r,'#ffb30c');oval(X-1,Y-1,1*r,1.6*r,'#ffffc8');m.drop=[X,Y]}
 if(stop>0){
 let X=lerp(-53,17+a,stop),Y=lerp(38,b+4,stop)
 arm(-58,43,X-10,Y+7,'#672132','#bc4c33')
 finger(X-9,Y+7,X,Y,10);finger(X-1,Y,X+2,Y-10,4.3)
 move(X-8-7*wipe,Y-5,.17,()=>{c.drawImage(B.clothRed,-8,-5,17,15);stroke(-6,1,6,1,'#fff1d0',5)})
 }
 },S)
 }
 c.restore();return m
 }
}

const memo=new WeakMap()
export function draw(ctx,f){
 const key=f.assets['art/new_noon.webp']
 let a=memo.get(ctx.canvas)
 if(!a||a.key!==key){
  const B=Object.fromEntries(Object.entries({"LlooseFed":"rooms","LstepKat":"rooms","Lgate":"rooms","Lshop":"rooms","Lplank":"rooms","Lcossack":"rooms","Lrubaka":"rooms","Lleaf":"rooms","gate":"rooms","cup":"rooms","barrel":"rooms","lamp":"rooms","whistle":"rooms","bootSolo":"rooms","ser":"rooms","curled":"rooms","grasp":"rooms","mother":"d8","worried":"d8","blossom":"new","sedge":"d8","apples":"new","branch":"new","breadDish":"new","calm":"new","carryBench":"new","clothRed":"new","eve":"new","feast":"new","feastTable":"new","fed":"new","fiddle":"new","guestBlue":"new","guestRed":"new","helper":"new","holdDoor":"new","horp":"new","kindling":"new","lamplight":"new","lute":"new","Lyav":"new","match":"new","noon":"new","ostap":"new","pair":"new","pledge":"new","produce":"new","rolls":"new","taras":"new"}).map(([k,g])=>[k,f.assets['art/'+g+'_'+k+'.webp']]))
  a={key,fn:fair9(ctx.canvas,B)};memo.set(ctx.canvas,a)
 }
 const t=f.still?2.65:Math.max(0,Math.min(2.65,f.ageMs/1000))
 const castOnly=f.variant==='mask'
 // Contract 2. An explicit list is authoritative, including when the dog is absent.
 const ids=new Set((f.visibleIds??['yav','fed2','hor','ost','ser1','dance','swa','mate','gil','table']).map(k=>k.replace(/^fair\./,'')))
 const dog=ids.has('ser2')?'ser2':ids.has('ser1')?'ser1':ids.has('ser3')?'ser3':null
 return a.fn({id:'sunset',d:2.65,ids,dog,legacy:f.visibleIds==null&&f.heroCells==null,busy:f.heroCells??[]},t,{light:true,env:true,particles:!castOnly,noFloor:castOnly,castOnly,noShadow:castOnly,noCast:f.variant==='clean'})
}
