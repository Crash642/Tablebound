// Слои эпилога. Вариант fin6a.2 выбирается извне по открытой строке.
const count={fin1:5,fin2:4,fin3:3,fin4:4,fin5:4,fin6a:6,fin6b:4,fin7:3,fin8:4,fin9:4,fin10:6,missing:1}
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
export function draw(c,F){
 const {sin,cos,min,max,PI,abs,floor}=Math
 const [id,n,only]=(F.variant||'').split('.'),N=count[id],duration=id==='missing'?5900:2700
 if(!N){
   let a=F.assets['art/rooms_gate.webp']
   c.save();c.translate(459,393);c.rotate(1.32);c.drawImage(a,-1.5,-46,221,92);c.restore()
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
 const people=[],use=a=>!only||only===a
 function man(name,k,x,y,z,r=0,gait=0,air=0){
  if(!use(name))return
  let m=L(k),[lit,sil]=cloth(m),w=z*m.width/max(m.width,m.height),h=z*m.height/max(m.width,m.height)
  let dog=name==='ser',run=k==='ser',long=k==='mother',foot=y+.44*h
  people.push({name,k,x,y,size:z})
  let phase=PI*gait,step=sin(phase),lift=abs(step)*(run?4:2)+air
  // Silhouette pinned to the terrain, lit from above and left by the two windows.
  spot(x,foot+3,w*.73,11+air*.22,'#1c1425ef',.94-air*.018)
  at(x,foot,0,()=>{c.transform(1,0,-.55,.59,0,0);alpha(.44-air*.009,()=>c.drawImage(sil,-w/2,-.91*h,w,h))})
  if(run||long){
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
 function hand(x,y,r,z=50){spot(x,y+6,z*.52,9);pic('grasp',x,y,z,r)}
 let gate=id==='fin3'?1-s(2.74,2.96):['fin7','fin9','fin10'].includes(id)?0:id==='fin1'?s(.99,1.66):1
 if(use('set')){
  at(459,393,gate*1.32,()=>{spot(117,31,151,51);pic('gate',109,0,221,0,92)})
  if(id==='fin6b'&&i>0){spot(1258,140,123,56,'#09162aab',.82);c.fillStyle='#18212e';c.fillRect(1230,119,38,44);c.fillStyle='#674a34';c.fillRect(1247,119,4,44);c.fillRect(1230,137,38,4)}
  if(id==='missing'){
   spot(733,689,343,94);pic('plank',730,657,545)
   for(let x of [529,669,839]){spot(x+9,672,36,19);pic('cup',x,657,68)}
   man('fed',t>.79?'bootFixed':'fed',824+154*(1-s(.55,.88)),527,120)
   return {people,i}
  }
 }
 if(id==='fin6a'&&i>=2){
  let u=s(2,2.96),v=s(4.36,5.75),[x,y]=route([[728,1169],[623,894],[542,667],[552,503]],u)
  man('mom','mother',x+48*v,y-203*v,137,.09*(1-u)-.09*v,18*u+8*v)
 }
 function door(x,y){if(use('set')){spot(x+6,y+58,210,89);pic('millDoor',x,y,342)}}
 if(id==='fin9'&&i>0){door(792,438);return{people,i}}
 if(id==='fin7'&&i===2){
  if(use('set')){alpha(.72,()=>pic('caustic',959,467,981,.02,579));door(1127,313)}
  man('fed','bootFixed',846,639,113,.12);return {people,i}
 }
 if(id==='fin10'){
  door(789,438);man('fed','bootFixed',767,632,116,-.11)
  if(i===0&&use('fed')){for(let k=0;k<6;k++){let u=s(.31,.77)
   c.strokeStyle=k%2?'#492718':'#af8554';c.lineWidth=1.44;c.beginPath();c.moveTo(764+k,645+u*46);c.bezierCurveTo(742+k,673+45*u,810,665+37*u,793+k,687+39*u);c.stroke()}}
 }
 let enter=id==='fin1'?s(4.09,4.85):id==='fin6b'?s(3.34,3.98):id==='fin6a'?s(4.47,5.63):0
 let dogPath=[[602,348],[575,508],[679,632],[1011,523]]
 if(id==='fin1')dogPath[3]=[886,705]
 if(id==='fin3')dogPath=[[743,340],[752,479],[830,584],[1011,523]]
 if(id==='fin4')dogPath[3]=[828,759]
 if(id==='fin5')dogPath[3]=[659,642]
 if(id==='fin6a')dogPath[3]=[787,767]
 if(id==='fin6b')dogPath[3]=[922,602]
 if(id==='fin8')dogPath[3]=[751,690]
 let rush=id==='fin7'||id==='fin10'
 if(rush)dogPath=[[592,427],[651,557],[811,648],[984,554],[1118,335],[1187,-60]]
 let u=s(.01,.91),[dx,dy]=route(dogPath,u),hold=s(1.05,1.42),release=s(1.67,1.99),hug=s(1,1.39)
 let cat=['fin1','fin4','fin5','fin8'].includes(id)||['fin6a','fin6b'].includes(id)&&i>0
 let fed=['fin3','fin7'].includes(id)||['fin1','fin2','fin6a','fin6b'].includes(id)&&i>0
 let K=id==='fin8'?[795,675]:id==='fin6a'?[879-hold*36,735]:id==='fin6b'?[738-89*s(2.83,3.22),516-41*s(2.83,3.22)]:[947,731]
 if(id==='fin4')K=[947-92*hug,731-7*hug]
 if(id==='fin5')K=[952-58*s(0,.86),731]
 let [kx,ky]=route([K,[687,544],[651,246]],enter)
 let fx=id==='fin6a'?681+hold*53:id==='fin1'?536:582,fy=id==='fin6a'?748:475
 let depart=id==='fin3'?s(2.58,2.96):id==='fin1'?0:enter
 if(id==='fin6a'||id==='fin6b'){fx=mix(fx,552,depart);fy=mix(fy,244,depart)}
 if(id==='fin3'){fx+=56*depart;fy-=228*depart}
 if(fed&&depart<1){
  man('fed',id==='fin1'?'oneFed':'fed',fx,fy,120,-.06,12*depart)
  if(use('fed')&&(id==='fin1'||id==='fin6b')&&!depart)hand(fx-22,fy-24,.61,52)
 }
 if(cat&&enter<1){
  let kneel=(id==='fin4'&&hug>.4)||id==='fin8'
  man('kat',kneel?'sew':'Lkat',kx,ky,kneel?105:118,id==='fin6b'?.29*s(1,1.55):.03,12*enter)
  if(id==='fin5'&&i&&use('kat'))pic('cloth',kx,ky+19,58,.04)
  if(id==='fin6b'&&i===3&&use('kat')&&enter<.99)hand((kx+fx)/2,fy+2,.28,54)
 }
 let rest=u>.95,down=id==='fin5'&&rest||id==='fin10'&&i===5
 if(id==='fin10'&&i===5){dx=824;dy=671}
 if(id==='fin6a'){dx-=16*hold;dy-=6*hold}
 if(!rush||u<1||down)man('ser',down?'curled':rest?'sit':'ser',dx,dy,down?79:rest?64:76,rest?-.06:-.26,14*u,id==='fin6a'?22*(hold-release):0)
 if(id==='fin6a'&&i===1){
  if(use('fed')&&hold>0)alpha(hold,()=>hand(753,752-10*hold,.53,48))
  if(use('ser')){let pull=s(1.36,1.87);pic('cloth',dx+12+46*pull,dy+2-24*hold-10*pull,43,-.39-.35*pull)}
  if(use('kat'))alpha(s(1.28,1.45),()=>hand(kx-34,734,-.36,45))
 }
 if(use('kat')&&(id==='fin4'&&i>0||id==='fin8')){hand(dx+11,dy-15,.4,46);hand(dx-10,dy-11,-.36,39)}
 if(use('fed')&&id==='fin2'&&i>0){let a=s(3.14,3.64);pic('necklace',544-62*a,484-79*a,67,-.18)}
 if(use('set')&&(id==='fin3'&&i===2||id==='fin4'&&i===3||id==='fin8'&&(i===1||i===3))){
  let h=max(0,1-min(abs(p-.237),abs(p-.466))/.14)
  if(p<.62)hand(480,452-45*h,-1.23,63)
  if(id==='fin8'){door(1218,249);spot(1224,260,116,90,'#ffd680ed',s(.68,.77,p)*(1-s(.77,.94,p)))}
 }
 return {people,i,open:gate}
}