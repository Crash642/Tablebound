 // B5.2: what the gates of the wedding stand on. The post and the rail are cut out of this very painting; the post is set upright.
 const cutting=(w,h,f)=>{let m=document.createElement('canvas');m.width=w;m.height=h;let g=m.getContext('2d');f(g);return m}
 B=Object.assign(Object.create(B),{post9:cutting(34,88,g=>{g.beginPath();g.moveTo(5.5,84);g.lineTo(5.5,33);g.quadraticCurveTo(-.5,27,-.5,14);g.ellipse(13.4,14.2,13.9,13.8,0,PI,0);g.quadraticCurveTo(27.8,24,28.6,34);g.lineTo(29.4,84);g.quadraticCurveTo(17,89,5.5,84);g.closePath();g.clip()
  g.transform(1,0,-.278,1,17-353.2+.278*1044,-1030);g.drawImage(B.noon,0,0,1568,1120)}),
  rail9:cutting(78,13,g=>{g.beginPath();g.roundRect(0,0,78,13,4);g.clip();g.drawImage(B.noon,-1122,-1055,1568,1120)})})
//---- every frame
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
