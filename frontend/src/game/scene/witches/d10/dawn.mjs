// Слои эпилога. Вариант fin6a.2 выбирается извне по открытой строке.
const count={fin1:5,fin2:4,fin3:3,fin4:4,fin5:4,fin6a:6,fin6b:4,fin7:3,fin8:4,fin9:4,fin10:6,missing:1}
const bodies=new WeakMap()
const sheets=new WeakMap()
function cloth(m){
 if(!sheets.has(m)){
  let clones=['lit','shade'].map(k=>{
   let q=document.createElement('canvas');q.width=m.width;q.height=m.height;let h=q.getContext('2d')
   h.drawImage(m,0,0);h.globalCompositeOperation=k==='lit'?'source-atop':'source-in'
   let a=h.createLinearGradient(0,0,m.width*.56,m.height)
   a.addColorStop(0,'#ffec9466');a.addColorStop(.28,'#ffca6015');a.addColorStop(.62,'#623c1713');a.addColorStop(1,'#22203d67')
   h.fillStyle=k==='lit'?a:'#2b1624';h.fillRect(0,0,m.width,m.height);return q})
  sheets.set(m,clones)
 }
 return sheets.get(m)
}
// Two pieces of rooms_gate on vertical hinge axes. Same source scale throughout.
// Under this orthographic camera 92 / (621 * 221/640) is the vertical projection.
const leafCache=new WeakMap()
function doors(img){
 if(leafCache.has(img))return leafCache.get(img)
 const boards=[0,1].map(i=>{
  let b=document.createElement('canvas');b.width=320;b.height=621
  let g=b.getContext('2d');g.drawImage(img,i*320,0,320,621,0,0,320,621)
  let s=document.createElement('canvas');s.width=320;s.height=621
  let q=s.getContext('2d');q.drawImage(b,0,0);q.globalCompositeOperation='source-in';q.fillStyle='#291b26';q.fillRect(0,0,320,621)
  return {wood:b,shadow:s}
 })
 leafCache.set(img,boards);return boards
}
function hingePair(c,img,amount,noShadow,paint){
 const {sin,cos,sqrt}=Math,sx=221/640,H=92,depth=sqrt(1-(H/(621*sx))**2)
 const Y=393,W=320*sx,join=582,boards=doors(img)
 const parts=[0,1].map(i=>{
  let angle=amount*(i?1.29:1.32),side=i?-1:1
  let h=(i?49:31)*sx,X=join-side*(W-h)
  const point=(u,v=0)=>[X+side*u*cos(angle),Y+v-u*depth*sin(angle)]
  return {i,side,h,X,angle,point}
 })
 if(paint){
  for(let {i,side,h,X,angle:a} of parts){
   let x=i?h-W:-h,dx=cos(a),dy=-side*depth*sin(a)
   if(!noShadow){
    c.save();c.translate(X,Y+46);c.transform(dx,dy,-.29,.36,0,0)
    c.globalAlpha*=.39;c.drawImage(boards[i].shadow,x,-H,W,H);c.restore()
   }
  }
  for(let {i,side,h,X,angle:a} of parts){
   // Stationary jambs sit flush with the cut ends of the existing fence.
   let lo=i?X-2:452,hi=i?712:X+2
   c.save()
   if(!noShadow){
    c.globalAlpha*=.34;c.drawImage(boards[i].shadow,100,0,78,621,lo+3,Y+32,hi-lo,21)
   }
   c.restore()
   c.drawImage(boards[i].wood,i?209:128,0,(hi-lo)/sx,621,lo,Y-46,hi-lo,H)
   let x=i?h-W:-h
   c.save();c.translate(X,Y)
   // Successive faces of the timber give a physical edge. No painted substitute.
   for(let j=5;j>=0;j--){
    c.save();c.translate(side*j*sin(a),j*depth*cos(a))
    c.transform(cos(a),-side*depth*sin(a),0,1,0,0)
    c.drawImage(boards[i].wood,x,-H/2,W,H)
    if(j){c.globalAlpha*=.54;c.drawImage(boards[i].shadow,x,-H/2,W,H)}
    c.restore()
   }
   c.restore()
  }
 }
 return {grip:parts[0].point(14,32),panels:parts.map(({X,h,angle,point})=>({axis:[X,Y],angle,tip:point(W-h),radius:W-h}))}
}
export function draw(c,F){
 const {sin,cos,min,max,PI,abs,floor}=Math
 const [id,n,only]=(F.variant||'').split('.'),N=count[id],duration=id==='missing'?5900:2700
 if(!N){
   hingePair(c,F.assets['art/rooms_gate.webp'],1,F.noShadow,true)
   return {people:[]}
 }
 const i=min(N-1,+n||0),p=F.still?1:max(0,min(1,F.ageMs/duration)),t=i+p
 const A=F.assets,L=k=>A['art/'+(k==='mother'?'d8_':'rooms_')+k+'.webp']
 const mix=(a,b,u)=>a+(b-a)*u,s=(a,b,q=t)=>{let r=max(0,min(1,(q-a)/(b-a)));return r*r*(3-2*r)}
 const at=(x,y,r,fn)=>{c.save();c.translate(x,y);if(r)c.rotate(r);fn();c.restore()}
 const alpha=(a,fn)=>{c.save();c.globalAlpha*=a;fn();c.restore()}
 const spot=(x,y,w,h,col='#30182adb',k=.86)=>at(x,y,0,()=>{let a=c.createRadialGradient(0,0,0,0,0,1);a.addColorStop(0,col);a.addColorStop(.6,col.slice(0,7)+'59');a.addColorStop(1,col.slice(0,7)+'00');c.globalAlpha*=k;c.scale(w,h);c.fillStyle=a;c.fillRect(-1,-1,2,2)})
 function pic(k,x,y,z,r=0,h){
  let m=L(k),w=z*m.width/max(m.width,m.height);h=h||z*m.height/max(m.width,m.height)
  at(x,y,r,()=>c.drawImage(m,-w/2,-h/2,w,h))
 }
 const hands=[],people=[],use=a=>!only||only===a
 function man(name,k,x,y,z,r=0,gait=0,air=0){
  if(!use(name))return
  let m=L(k)
  const trim=k==='oneFed'||name==='fed'&&k==='fed'&&['fin6a','fin6b','fin3','fin2'].includes(id)||name==='kat'&&(['fin6a','fin6b','fin8'].includes(id)||k==='sew')
  if(trim){
   if(!bodies.has(m)){
    let a=document.createElement('canvas');a.width=m.width;a.height=m.height;let g=a.getContext('2d')
    g.scale(a.width/100,a.height/100)
    let cut=k==='oneFed'?'M0 0H63L85 15Q78 33 76 39L78 47L77 55L73 61L73 64L77 67L88 69H100V100H0Z':k==='fed'?'M33 0H67L79 17L74 40L68 60L71 85V100H30V81L32 62L28 38L21 18Z':k==='Lkat'?'M30 0H71L84 31L70 45L96 91V100H14L29 48L19 32Z':'M33 0H70L83 38L76 49L100 77V100H0V66L24 52L16 32Z'
    g.clip(new Path2D(cut));g.drawImage(m,0,0,100,100)
    if(k==='sew'){
     g.save();g.clip(new Path2D('M26 50Q47 47 77 50L83 64L45 65L21 62Z'))
     g.translate(0,115);g.scale(1,-1);g.drawImage(m,0,-12,100,100);g.restore()
    }
    bodies.set(m,a)
   }
   m=bodies.get(m)
  }
  let [lit,sil]=cloth(m),w=z*m.width/max(m.width,m.height),h=z*m.height/max(m.width,m.height)
  let dog=name==='ser',run=k==='ser',long=k==='mother',foot=y+.44*h
  people.push({name,k,x,y,size:z})
  let phase=PI*gait,step=sin(phase),lift=abs(step)*(run?4:2)+air
  // Silhouette pinned to the terrain, lit from above and left by the two windows.
  if(!F.noShadow)spot(x,foot+3,w*.73,11+air*.22,'#1c1425ef',.94-air*.018)
  if(!F.noShadow)at(x,foot,0,()=>{c.transform(1,0,-.55,.59,0,0);alpha(.44-air*.009,()=>c.drawImage(sil,-w/2,-.91*h,w,h))})
  if(!F.noShadow&&(run||long)){
   for(let j of [-1,1]){
    let v=max(0,step*j)
    spot(x+j*w*(run?.149:.08),y+.463*h,run?8:7,5,'#241322ed',(1-v)*max(0,1-air/24))
   }
  }
  at(x+step*1.14,y-lift,r+step*.023,()=>{
   function part(a,b,u,v,dx=0,dy=0){c.drawImage(lit,a*m.width,b*m.height,u*m.width,v*m.height,(a-.5)*w+dx,(b-.5)*h+dy,u*w+.18,v*h+.19)}
   if(run){
    at(-.059*w,-.31*h,.39*sin(phase+.3),()=>{c.translate(.059*w,.31*h);part(0,0,1,.218)})
    for(let j=0;j<2;j++){let v=step*(j?1:-1);part(j?.498:0,.797,.501,.203,v*1.5,-max(0,v)*5+min(0,v)*-3)}
    part(0,.202,1,.606)
   }else if(long){
    for(let j=0;j<2;j++){let v=step*(j?1:-1);part(j*.5,.899,.5,.101,1.4*v,-max(0,v)*4)}
    for(let j=0;j<9;j++){let b=.552+j*.038;part(0,b,1,.043,step*2.7*sin(j*.36))}
    part(0,0,1,.558)
   }else if(gait&&k==='fed'){
    for(let j=0;j<2;j++)part(j*.5,.814,.5,.186,-step*1.1,-max(0,step*(j?1:-1))*4.8)
    part(0,0,1,.826)
   }else c.drawImage(lit,-w/2,-h/2,w,h)
  })
 }
 function route(list,a){
  let z=a*(list.length-1),k=min(list.length-2,floor(z)),u=z-k
  return list[k].map((x,b)=>mix(x,list[k+1][b],u))
 }
// Optional foreground of the existing dawn close-up, after the post, before the answer.
 if(F.detail==='knock'){
  const mill=id==='fin9'&&i===1
  if(only||!mill&&!(id==='fin3'&&i===2||id==='fin4'&&i===3||id==='fin8'&&i===1))return {people:[]}
  // The knock of the watch: the second blow 264 ms after the first; between them the fist comes a third of the way off the wood.
  const ONE=.237,TWO=.3348,HALF=(TWO-ONE)/2
  const tap=p<ONE?s(ONE-.24/2.7,ONE,p):p<ONE+HALF?1-.66*s(ONE,ONE+HALF,p):p<TWO?.34+.66*s(TWO-HALF,TWO,p):1-s(TWO,TWO+.35/2.7,p)
  const opacity=s(.06,.187,p)*(1-s(.48,.6,p))
  let x=mill?834:id==='fin3'?716:976,y=(mill?467:449)+90*(1-tap)
  let a=-.21-.11*(1-tap)
  const sleeve=L('grasp'),fist=L('palm')
  const X=x+124,Y=y+329
  alpha(opacity,()=>{
   if(!F.noShadow){
    spot(x-18,y+42,155,108,'#180d0cdf',.55+.33*tap)
    spot(x+42,y+204,159,275,'#090d18db',.68)
   }
   at(x,y,a,()=>{
    // Continue the original embroidered cuff, with folds gathered into the forearm.
    c.save()
    c.beginPath();c.moveTo(-76,266)
    c.bezierCurveTo(-85,323,-97,359,-94,406)
    c.bezierCurveTo(-111,439,-94,465,-113,509)
    c.bezierCurveTo(-121,543,-78,619,-142,770)
    c.lineTo(247,785);c.bezierCurveTo(235,647,112,581,134,499)
    c.quadraticCurveTo(143,461,106,389);c.quadraticCurveTo(80,311,64,266)
    c.closePath();c.clip()
    let h=c.createLinearGradient(-115,447,159,410)
    ;['#352724','#a98160','#edcc96','#997055','#644235','#c9a470','#382b2b'].forEach((col,j)=>h.addColorStop(j/6,col))
    c.fillStyle=h;c.fillRect(-220,185,580,754)
    c.globalAlpha*=.54
    c.drawImage(sleeve,.84*sleeve.width,.21*sleeve.height,.156*sleeve.width,.57*sleeve.height,-130,257,310,510)
    for(let i=0;i<13;i++){
     let u=i/12,m=sin(i*77)*23,l=sin(i*12)*.4+1,x0=-51+u*89,x1=-128+u*268
     c.beginPath();c.moveTo(x0,265)
     c.bezierCurveTo(x0+m*.52,344,x1-m,412,x1+m,485)
     c.bezierCurveTo(x1+m*1.35,547,x1+9,614,x1*1.2+43,790)
     c.bezierCurveTo(x1+11,612,x1+m*1.35+15*l,547,x1+m+5*l,485)
     c.bezierCurveTo(x1-m+15*l,421,x0+m*.52+5,349,x0,265)
     c.fillStyle=i%2?'#4224175f':'#ffebc161';c.fill()
    }
    let v=c.createLinearGradient(0,231,0,771)
    v.addColorStop(0,'#2d12098c');v.addColorStop(.28,'#a46b2d16');v.addColorStop(.62,'#31202c72');v.addColorStop(1,'#141225e9')
    c.fillStyle=v;c.fillRect(-220,180,580,794)
    c.save();c.translate(0,267);c.scale(1,-1)
    c.globalAlpha/=.54
    for(let j=0;j<104;j++){
      c.save();c.globalAlpha*=(1-s(11,101,j));let w=164+j*.72
      c.drawImage(fist,0,636-j*1.2,385,3,-w/2,-j-2,w,2);c.restore()
    }
    c.restore()
    c.restore()
    c.drawImage(fist,-82,-36,164,304)
   })
  })
  return {people:[],tap,opacity,contact:[x,y],sleeve:[X,Y]}
 }
 // Each sleeve is a two-joint chain in a local costume. No wrist is attached to the dog.
 function arm(owner,S,H,side,bend=1){
  if(!use(owner))return
  const dx=H[0]-S[0],dy=H[1]-S[1],d=Math.hypot(dx,dy)||1
  const r=Math.min(19,Math.sqrt(max(0,29*29-d*d*.25))*.76)*bend
  const E=[S[0]+.5*dx-side*dy*r/d,S[1]+.5*dy+side*dx*r/d]
  hands.push({owner,S,E,H,d})
  let red=owner==='kat'
  function segment(a,b,w,cuff){
   let l=Math.hypot(b[0]-a[0],b[1]-a[1])
   at(...a,Math.atan2(b[1]-a[1],b[0]-a[0]),()=>{
    if(!F.noShadow)spot(l*.5,4,l*.81+5,w*1.38,'#321b20bd',.72)
    c.beginPath();c.moveTo(-.64*w,-.2*w);c.quadraticCurveTo(-w*.54,-w*1.25,l*.48,-w)
    c.quadraticCurveTo(l*.7,-w*.96,l+w*.46,-w*.58);c.lineTo(l+w*.25,w*.63);c.quadraticCurveTo(l*.3,w*1.43,-.4*w,.63*w);c.closePath()
    c.save();c.clip()
    let h=c.createLinearGradient(0,-w,1,w)
    ;(red?['#875333','#ffebbc','#c69b71','#7b4229']:['#89673f','#f8e5b7','#c69969','#493326']).forEach((a,i)=>h.addColorStop(i/3,a))
    c.fillStyle=h;c.fillRect(-w,-w*1.4,l+2*w,3*w)
    c.globalAlpha*=.36;c.drawImage(L('grasp'),477,56,85,302,-w,-w,l+2*w,w*2);c.globalAlpha/=.36
    if(cuff){c.fillStyle=red?'#8f2924':'#685040';c.fillRect(l-9,-w,6,2*w)
     for(let v=-7;v<=7;v+=3){c.fillStyle='#ffcb84';c.fillRect(l-8+(v%2),v,2,1.3)}}
    c.restore()
   })
  }
  segment(S,E,red?8:11,false);segment(E,H,red?7:9,true)
  at(...H,Math.atan2(H[1]-E[1],H[0]-E[0]),()=>{
   let h=c.createLinearGradient(0,-5,2,6);h.addColorStop(0,'#ffdea4');h.addColorStop(.52,'#d99660');h.addColorStop(1,'#743b26')
   c.fillStyle=h;c.beginPath();c.ellipse(1,0,6,5,0,0,2*PI);c.fill()
   for(let j=0;j<4;j++){c.beginPath();c.moveTo(2,-3+j*2);c.quadraticCurveTo(8,-4+j*2,9-abs(1-j),-2+j*2);c.lineCap='round';c.lineWidth=2;c.strokeStyle=j%2?'#f0b37e':'#c47a50';c.stroke()}
   c.fillStyle=h;c.beginPath();c.ellipse(3,-side*4,4,2,-side*.5,0,2*PI);c.fill()
  })
 }
 // fin3: the leaves close behind him, when he is past them
 let gate=id==='fin3'?1-s(2.8,2.985):['fin7','fin9','fin10'].includes(id)?0:id==='fin1'?s(1,1.66):1
 const tap=max(0,1-min(abs(p-.237),abs(p-.3348))/(p>.237&&p<.3348?.0489:.12)),reply=s(.59,.65,p)*(1-.5*s(.65,.86,p))
 const knocking=(id==='fin8'&&i===1)||(id==='fin3'&&i===2)||(id==='fin4'&&i===3)
 const sound=knocking?tap:0
 function door(x,y){if(use('set')){spot(x+6,y+58,210,89);pic('millDoor',x,y,342)}}
 // One gate for every ending: the same two leaves on the same two posts, open or shut as the story has it; a knock shakes them.
 const pair=hingePair(c,L('gate'),gate-.02*sound*(gate>.5?1:-1),F.noShadow,use('set'))
 if(use('set')){
  if(id==='fin6b'&&i>0){spot(1258,140,123,56,'#09162aab',.82);c.fillStyle='#18212e';c.fillRect(1230,119,38,44);c.fillStyle='#674a34';c.fillRect(1247,119,4,44);c.fillRect(1230,137,38,4)}
  if(id==='fin8'&&i>=1){door(1218,249);if(knocking)spot(1224,260,116,90,'#ffd680ed',reply)}
  // the evening of the seventh ending has its mill in the large picture: a second, small one looked out from behind it
  if(id==='fin7'&&i===2)alpha(.72,()=>pic('caustic',959,467,981,.02,579))
  if(id==='fin10'||id==='fin9'&&i>0)door(789,438)
 }
 function done(){return {people,i,hands,open:gate,gateParts:pair.panels,reply:id==='fin8'&&knocking?reply:0}}
 if(id==='missing'){
  if(use('set')){spot(733,689,343,94);pic('plank',730,657,545);for(let x of [529,669,839]){spot(x+9,672,36,19);pic('cup',x,657,68)}}
  man('fed',t>.79?'bootFixed':'fed',824+154*(1-s(.55,.88)),527,120)
  return done()
 }
 if(id==='fin9'&&i>0)return done()
 if(id==='fin7'&&i===2){man('fed','bootFixed',846,639,113,.12);return done()}
 if(id==='fin6a'&&i>=2){
  let u=s(2,2.96),v=s(4.36,5.75),[x,y]=route([[728,1169],[623,894],[542,667],[552,503]],u)
  man('mom','mother',x+48*v,y-203*v,137,.09*(1-u)-.09*v,18*u+8*v)
 }
 let enter=id==='fin1'?s(4.09,4.85):id==='fin6b'?s(3.34,3.98):id==='fin6a'?s(4.47,5.63):0
 let paths={fin1:[886,705],fin4:[826,755],fin5:[659,642],fin6a:[767,773],fin6b:[922,602],fin8:[604,556]}
 let trail=[[602,348],[575,508],[679,632],paths[id]||[1011,523]]
 if(id==='fin3')trail=[[743,340],[752,479],[830,584],[1011,523]]
 if(id==='fin8')trail=[[704,313],[748,443],[697,573],paths.fin8]
 let rush=id==='fin7'||id==='fin10'
 if(rush)trail=[[592,427],[651,557],[811,648],[984,554],[1118,335],[1187,-60]]
 // B5.2: he runs past the man at the gate, not over him
 if(id==='fin7'){trail[0]=[678,431];trail[1]=[683,604]}
 let u=s(.01,.91),[dx,dy]=route(trail,u),rest=u>.95
 let hold=s(1.05,1.42),release=s(1.67,1.99),lift=hold-release
 if(id==='fin6a'){dx-=34*hold-18*release;dy-=1*hold}
 let down=id==='fin5'&&rest||id==='fin10'&&i===5
 if(id==='fin10'&&i===5){dx=824;dy=671}
 let fx=582,fy=475,kx=947,ky=731
 const linked=s(3,3.113)
 if(id==='fin6b'){fx=582-30*enter;fy=475-231*enter;kx=fx+148-63*linked;ky=fy+41-36*linked}
 if(id==='fin6a'){fx=mix(685+42*hold-34*release,552,enter);fy=mix(725+18*release,244,enter);kx=mix(856-52*hold+18*release,651,enter);ky=mix(735,246,enter)}
 if(id==='fin1'){fx=522;fy=467;[kx,ky]=route([[947,731],[687,544],[651,246]],enter)}
 if(id==='fin3'){let u=s(2.53,2.8);fx=562+20*u;fy=481-242*u}
 if(id==='fin4'){let hug=s(1,1.39);kx-=90*hug;ky-=12*hug}
 if(id==='fin8'){kx=582;ky=508}
 const fed=['fin3','fin7'].includes(id)||['fin1','fin2','fin6a','fin6b'].includes(id)&&i>0
 const cat=['fin1','fin4','fin5','fin8'].includes(id)||['fin6a','fin6b'].includes(id)&&i>0
 if(id==='fin10'){
  man('fed','bootFixed',767,632,116,-.11)
  if(i===0&&use('fed'))for(let k=0;k<6;k++){let v=s(.31,.77)
   c.strokeStyle=k%2?'#492718':'#af8554';c.lineWidth=1.44;c.beginPath();c.moveTo(764+k,645+v*46);c.bezierCurveTo(742+k,673+45*v,810,665+37*v,793+k,687+39*v);c.stroke()}
 }
 if(fed&&enter<1){
  if(id==='fin1'&&use('fed')){
   c.save();c.translate(2*fx,0);c.scale(-1,1);man('fed','oneFed',fx,fy,120,-.02,0);c.restore()
   arm('fed',[fx-20,fy-20],pair.grip,-1,.62)
  }else if(id!=='fin1')man('fed','fed',fx,fy,120,-.02,12*enter)
  if(id!=='fin1'&&id!=='fin7'){
   let h=id==='fin2'?s(3.14,3.64):0
   let knock=id==='fin3'&&i===2?s(.01,.16,p)*(1-s(.5,.64,p)):0
   let reach=id==='fin6b'?1-s(3.12,3.54):0
   let left=[fx-31-22*h-19*knock-11*knock*tap-27*reach,fy+21-57*h-38*knock-23*reach]
   let right=[fx+31,fy+21]
   if(id==='fin2'&&use('fed'))pic('necklace',left[0]-6-26*s(3.66,3.87),left[1]+22-6*h,67,-.18)
   if(id==='fin6a'){right=[fx+35-9*lift,fy+21+8*lift];left=[fx-30+17*lift,fy+23+5*lift]}
   if(id==='fin6b')right=[fx+28,fy+21-18*linked]
   arm('fed',[fx-26,fy-24],left,1)
   arm('fed',[fx+26,fy-24],right,-1)
  }
 }
 if(cat&&enter<1){
  let kneel=(id==='fin4'&&t>=1.22)||id==='fin8'
  man('kat',kneel?'sew':'Lkat',kx,ky,kneel?105:118,.01,12*enter)
  if(id==='fin5'&&i&&use('kat'))pic('cloth',kx,ky+19,58,.04)
  if(kneel||id==='fin6a'||id==='fin6b'){
   let S=[kx-17,ky-22],R=[kx+18,ky-21],L=[kx-29,ky+23],H=[kx+27,ky+19]
   if(id==='fin8'){
    let touch=s(.78,.97),free=knocking?s(0,.15,p)*(1-s(.53,.71,p)):0
    L=[kx-12+16*touch-60*free-13*free*tap,ky+4+19*touch-40*free]
    H=[kx+15+20*touch,ky+5+23*touch]
   }
   if(id==='fin4'){let reach=s(1.22,1.44);L=[kx-15-26*reach,ky+22];H=[kx+18-32*reach,ky+22]}
   if(id==='fin6b')L=[kx-32-14*linked,ky+23-25*linked]
   if(id==='fin6a'){
    let take=s(1.24,1.5),pull=s(1.52,1.93)
    L=[kx-34-21*(take-pull),ky+25-28*take+17*pull]
    if(i===1&&use('kat')){
     let bx=mix(786-34*hold+18*release,L[0]+4,take),by=mix(763-22*lift,L[1]+21,take)
     pic('cloth',bx,by,53,-.42-.35*pull)
    }
   }
   arm('kat',S,L,1);arm('kat',R,H,-1)
  }
 }
 // B5.2: nobody has opened the gate yet: the dog comes out from under the two leaves and is seen from their foot on, not over the wood
 const under=gate<.05&&dx<712&&dy<485&&!down
 if(under){c.save();c.beginPath();c.rect(0,438,1568,682);c.clip()}
 if(!rush||u<1||down)man('ser',down?'curled':rest?'sit':'ser',dx,dy,down?79:rest?64:76,rest?-.06:-.26,14*u,id==='fin6a'?22*lift:0)
 if(under)c.restore()
 return done()
}