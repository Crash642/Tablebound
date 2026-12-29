// «Исправлено» HA11/0 · 65–100 % своего времени. Без наплыва комнаты.
const hues=new Map()
export function draw(c,frame){
 const p=frame.still?1:.65+Math.max(0,Math.min(2590,frame.ageMs))/7400
 const {min,max,sin,cos,floor}=Math, o={light:true}
 function cl(t){return min(1,max(0,t))}
function s(a,b,t=p){let x=cl((t-a)/(b-a));return x*x*(3-2*x)}
const mix=(a,b,t)=>a+(b-a)*t,win=(a,b,w=.061,t=p)=>s(a,a+min(w,(b-a)*.39),t)*(1-s(b-min(w,(b-a)*.39),b,t)),hash=i=>{let u=sin(78.71*i+37)*95317.12;return u-floor(u)}
function alpha(a,fn){if(a<=.001)return;let u=c.globalAlpha;c.globalAlpha=u*cl(a);fn();c.globalAlpha=u}
function glow(x,y,r,col,a=1,h=r){
 if(a<=.001)return
 if(!hues.has(col)){
 let l=document.createElement('canvas');l.width=l.height=256;let g=l.getContext('2d'),v=g.createRadialGradient(128,128,0,128,128,128)
 for(let [t,b] of [[0,'ff'],[.17,'dc'],[.45,'75'],[.71,'29'],[1,'00']])v.addColorStop(t,col+b)
 g.fillStyle=v;g.fillRect(0,0,256,256);hues.set(col,l)}
 alpha(a,()=>c.drawImage(hues.get(col),x-r,y-h,r*2,h*2))
}
function light(...args){if(!o.light)return;if(!o.light)return;let old=c.globalCompositeOperation;c.globalCompositeOperation='screen';glow(...args);c.globalCompositeOperation=old}

 c.save()
 let im=frame.assets['art/roof.webp'],k=im.width/1024
 c.drawImage(im,0,60*k,1024*k,731.4*k,0,0,1568,1120)
 alpha(win(.64,.99),()=>{for(let i=0;i<41;i++){let t=s(.672+i*.0019,.95+i*.0009),q=t*2.2;let X=219+t*1190+7*sin(i*7),Y=806-520*sin(q)+9*cos(i*5),f=(1-t*.6)*win(.672,.99,.045)*(1-i/70);light(X,Y,13+17*hash(i)*(1-i/60),'#ff8a24',.62*f);light(X,Y,4+5*hash(i+9),'#fff0b4',f)}})
 c.restore()
}