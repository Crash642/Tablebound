/* Made by tools/scene/witches_engine.py out of the accepted pictures; not to be edited by hand. */
function rooms9(canvas,bank){let o={};
const MAP={"house":{"unit":112,"rows":["##############","#............#","#.........##.#","#............#","#...##.......#","#............#","#............#","######..######","#............#","###..#..#..###"],"spots":{"ser":[8,8],"fed":[10,3],"bed":[11,3],"kat1":[5,3],"kat2":[7,2],"stove":[2,3],"cellar":[3,5]},"points":{"in":[6,8],"exit":[2,5],"return":[2,6]}},"below":{"unit":112,"rows":["##############","#............#","#..##....##..#","#............#","#............#","#.##.........#","#........##..#","#............#","#............#","##############"],"spots":{"box":[10,4],"model":[7,2]},"points":{"in":[6,8],"exit":[2,3]}},"slope":{"unit":56,"rows":["############....############","############....############","##........##..........######","##........##..........######","##........................##","##........................##","####......##....##........##","####......##....##........##","####....................####","####....................####","##......##........##......##","##......##........##......##","##....................##..##","##....................##..##","####......##..............##","####......##..............##","######................######","######................######","########......##############","########......##############"],"spots":{"p1":[13,8],"p2":[9,8],"p3":[6,9],"p4":[5,9],"p5":[12,9],"pal":[15,9],"pmid":[20,9],"prav":[22,15],"d1":[7,9],"d2":[11,8],"d3":[14,8],"d4":[15,8],"d5":[8,8],"dal":[17,9],"dmid":[19,8],"drav":[25,14],"old":[7,15],"mush":[4,13],"roost":[2,12],"crow":[22,11],"lamp":[10,10],"basin":[16,10],"post":[12,6],"devil":[17,4],"braid":[18,3],"thread":[15,11]},"points":{"in":[9,17],"exit":[13,3],"air":[25,5]}},"court":{"unit":112,"rows":["###########..#","#............#","#..........#.#","#..##........#","#............#","#.......##...#","#............#","#..#......#..#","#............#","#####..#######"],"spots":{"fed1":[5,6],"fed2":[6,2],"cat":[7,2],"bench":[8,6],"gate":[4,8],"well":[4,5],"yav":[5,4],"bridge":[11,3]},"points":{"in":[6,8],"exit":[12,1],"end":[7,4]}},"dawn":{"unit":112,"rows":["####..########","##........####","#.........####","#..#..#....###","#..#..#....###","#.........####","#..#.......###","##......#..###","###.......####","#####..#######"],"spots":{},"points":{"in":[6,8]}}},BOOK={"HA01":["house"],"HA02":["house"],"HA03":["house"],"HA04":["house"],"HA05":["house"],"HA06":["house"],"HA07":["house"],"HA08":["house"],"HA09":["house"],"HA10":["house"],"HA11":["house"],"HA12":["house"],"BE01":["below"],"BE02":["below"],"BE03":["below"],"BE04":["below"],"BE05":["below"],"BE06":["below"],"BE07":["below"],"BE08":["below"],"SL01":["slope"],"SL02":["slope"],"SL03":["slope"],"SL04":["slope"],"SL05":["slope"],"SL06":["slope"],"SL07":["slope"],"SL08":["slope"],"SL09":["slope"],"SL10":["slope"],"SL11":["slope"],"SL12":["slope"],"CO01":["court"],"CO02":["court"],"CO03":["court"],"CO04":["court"],"CO05":["court"],"CO06":["court"],"fin1":["dawn"],"fin2":["dawn"],"fin3":["dawn"],"fin4":["dawn"],"fin5":["dawn"],"fin6a":["dawn"],"fin6b":["dawn"],"fin7":["dawn"],"fin8":["dawn"],"fin9":["dawn"],"fin10":["dawn"],"missing":["dawn"]},PEOPLE={},HERO={"cossack":1,"shield":1,"vityaz":1,"rubaka":1,"lovchiy":1,"chumak":1,"volhv":1,"znahar":1,"kobzar":1,"plastun":1},DAWN={"fin1":5,"fin2":4,"fin3":3,"fin4":4,"fin5":4,"fin6a":6,"fin6b":4,"fin7":3,"fin8":4,"fin9":4,"fin10":6,"missing":1}

const tints={"bare": "Lbare", "basin": "Lbasin", "bowl": "Lbowl", "braid": "Lbraid", "bucket": "Lbucket", "chest": "Lchest", "cock": "Lcock", "cossack": "Lcossack", "crow": "Lcrow", "devil": "Ldevil", "dun": "Ldun", "flight": "Lflight", "gate": "Lgate", "hook": "Lhook", "kat": "Lkat", "lamp": "Llamp", "leaf": "Lleaf", "looseFed": "LlooseFed", "mortar": "Lmortar", "mush": "Lmush", "paraYoung": "LparaYoung", "plank": "Lplank", "plastun": "Lplastun", "rubaka": "Lrubaka", "stepKat": "LstepKat", "yav": "Lyav", "hearth": "Lhearth", "bed": "Lbed", "shop": "Lshop", "bolt": "Lbolt", "cup": "Lcup", "porridge": "Lporridge", "clockHouse": "LclockHouse", "rug": "Lrug"}

const PARTS={"bit00":[0.2883,0.0,118.1888,177.5714],"bit01":[0.0,-0.2883,117.6122,178.148],"bit02":[0.0,0.0,116.4592,177.5714],"bit03":[0.0,-0.2883,115.3061,178.148],"bit04":[0.0,0.2883,114.1531,178.148],"bit05":[0.0,0.5765,111.8469,178.7245],"bit06":[0.0,0.2883,109.5408,179.301],"bit07":[-0.2883,0.5765,106.6582,178.7245],"bit08":[0.0,0.5765,103.7755,179.8776],"bit09":[0.0,0.8648,99.1633,179.301],"bit10":[0.0,0.8648,95.7041,180.4541],"bit11":[0.0,1.4413,91.0918,180.4541],"bit12":[0.0,1.4413,86.4796,180.4541],"bit13":[0.0,1.4413,80.7143,181.6071],"bit14":[0.0,2.0179,76.102,181.6071],"bit15":[-0.2883,1.7296,69.7602,182.1837],"bit16":[0.0,2.0179,63.4184,181.6071],"bit17":[-1.7296,2.0179,61.1122,181.6071],"bit18":[-3.7474,2.0179,58.2296,182.7602],"bit19":[-5.477,2.5944,55.9235,182.7602],"bit20":[-7.4949,2.5944,53.0408,183.9133],"bit21":[-9.2245,2.8827,49.5816,183.3367],"bit22":[-9.801,2.8827,48.4286,184.4898],"bit23":[-9.801,3.1709,48.4286,183.9133],"bit24":[-9.801,3.1709,48.4286,183.9133],"body":[0.0,54.9444,479.3704,310.5556],"cap00":[0.0,0.0,479.3704,259.5926],"cap01":[0.0,-3.1852,479.3704,254.8148],"cap02":[0.0,-6.3704,479.3704,250.037],"cap03":[0.0,-9.5556,479.3704,245.2593],"cap04":[0.0,-13.1389,479.3704,239.6852],"cap05":[0.0,-16.3241,479.3704,234.9074],"cap06":[0.0,-19.5093,479.3704,228.537],"cap07":[0.0,-23.0926,479.3704,222.963],"cap08":[0.0,-26.6759,479.3704,217.3889],"cap09":[0.0,-30.2593,479.3704,211.8148],"cap10":[0.0,-33.8426,479.3704,206.2407],"cap11":[0.0,-37.4259,479.3704,199.0741],"cap12":[0.0,-41.0093,479.3704,193.5],"cap13":[0.0,-44.5926,479.3704,186.3333],"cap14":[0.0,-48.5741,479.3704,179.963],"cap15":[0.0,-52.1574,479.3704,172.7963],"cap16":[0.0,-55.7407,479.3704,167.2222],"cap17":[0.0,-59.7222,479.3704,159.2593],"cap18":[0.0,-63.7037,479.3704,152.8889],"cap19":[0.0,-67.6852,479.3704,146.5185],"cap20":[0.0,-72.0648,479.3704,139.3519],"cap21":[0.0,-76.0463,479.3704,132.9815],"cap22":[0.0,-80.0278,479.3704,126.6111],"cap23":[-0.3981,-84.4074,478.5741,119.4444],"cap24":[-0.3981,-87.9907,478.5741,112.2778],"cap25":[-0.3981,-92.3704,478.5741,105.1111],"cap26":[-0.3981,-96.3519,478.5741,97.1481],"cap27":[-0.3981,-100.7315,478.5741,89.9815],"cap28":[-0.3981,-104.713,478.5741,83.6111],"cap29":[0.0,-111.8796,479.3704,82.0185],"cap30":[0.0,-118.6481,479.3704,82.8148],"cap31":[0.0,-122.6296,479.3704,89.1852],"cap32":[0.0,-126.6111,479.3704,95.5556],"cap33":[0.0,-130.1944,479.3704,101.1296],"cap34":[0.0,-133.7778,479.3704,106.7037],"cap35":[0.0,-137.7593,479.3704,113.0741],"cap36":[0.0,-141.3426,479.3704,118.6481],"cap37":[0.0,-144.9259,479.3704,124.2222],"cap38":[0.0,-148.5093,479.3704,129.7963],"cap39":[0.0,-152.4907,479.3704,137.7593],"cap40":[0.0,-155.6759,479.3704,144.1296],"cap41":[0.0,-158.463,479.3704,151.2963],"cap42":[0.0,-162.0463,479.3704,158.463],"cap43":[0.0,-165.2315,479.3704,164.8333],"cap44":[0.0,-168.8148,479.3704,172.0],"cap45":[0.0,-172.0,479.3704,178.3704],"cap46":[0.0,-174.787,479.3704,183.9444],"cap47":[0.0,-177.9722,479.3704,190.3148],"cap48":[0.0,-181.1574,479.3704,196.6852],"cap49":[0.0,-183.5463,479.3704,203.0556],"cap50":[0.0,-186.7315,479.3704,209.4259],"cap51":[0.0,-189.5185,479.3704,215.0],"cap52":[0.0,-191.9074,479.3704,219.7778],"cap53":[0.0,-194.6944,479.3704,225.3519],"cap54":[0.0,-197.4815,479.3704,230.9259],"cap55":[0.0,-199.8704,479.3704,235.7037],"cap56":[0.0,-202.2593,479.3704,240.4815],"cap57":[0.0,-204.6481,479.3704,245.2593],"cap58":[0.0,-207.037,479.3704,250.037],"cap59":[0.0,-209.0278,479.3704,254.0185],"cap60":[0.0,-211.0185,479.3704,259.5926],"cap61":[0.0,-213.0093,479.3704,263.5741],"cap62":[0.0,-215.0,479.3704,267.5556],"cap63":[0.0,-216.9907,479.3704,271.537],"cap64":[0.0,-218.1852,479.3704,275.5185],"cap65":[0.0,-219.7778,479.3704,278.7037],"cap66":[0.0,-221.3704,479.3704,281.8889],"cap67":[0.0,-222.963,479.3704,285.0741],"cap68":[0.0,-224.9537,479.3704,289.0556],"cap69":[0.0,-226.1481,479.3704,293.037],"cap70":[0.0,-227.7407,479.3704,296.2222],"cap71":[0.0,-229.3333,479.3704,299.4074],"cap72":[0.0,-230.5278,479.3704,303.3889],"empty":[0.0,54.9444,479.3704,310.5556],"fracture":[0.0,54.9444,479.3704,310.5556],"gather":[0.0,54.9444,479.3704,310.5556],"slide":[0.2961,1.4803,94.1447,18.3553]}

'use strict'
const $=id=>({checked:!!o[id],value:0}),board=canvas,c=board.getContext('2d'),W=1568,H=1120,{sin,cos,hypot,sqrt,min,max,PI,abs,floor}=Math,tau=2*PI
const images={},hues=new Map(),silhouettes=new Map()
let ready=false,scene='house',id='HA01',v=0,p=0,T=0,active=false,paused=false,elapsed=0,speed=1,span=5.4,rot=false,zoom=false,spoilers=false,party=[],mode=0,offset=[0,0],step=0,initialStep=0,boxMode=0,toyMode=0,order=[],memory='',frame={},watch=null,clock=0,fx=true
function cl(t){return min(1,max(0,t))}
function s(a,b,t=p){let x=cl((t-a)/(b-a));return x*x*(3-2*x)}
const mix=(a,b,t)=>a+(b-a)*t,win=(a,b,w=.061,t=p)=>s(a,a+min(w,(b-a)*.39),t)*(1-s(b-min(w,(b-a)*.39),b,t)),hash=i=>{let u=sin(78.71*i+37)*95317.12;return u-floor(u)}
function pose(x,y,fn,angle=0,sx=1,sy=sx){c.save();c.translate(x,y);if(angle)c.rotate(angle);if(sx!=1||sy!=1)c.scale(sx,sy);fn();c.restore()}
function alpha(a,fn){if(a<=.001)return;let u=c.globalAlpha;c.globalAlpha=u*cl(a);fn();c.globalAlpha=u}
function tex(k){if(!sprite(k))throw Error('Missing layer '+k);return sprite(k)}
function img(k,x,y,w,h,ang=0,flip=false){
 const im=tex(k);h=h??w*im.height/im.width
 if(!ang&&!flip)c.drawImage(im,x-w/2,y-h/2,w,h)
 else pose(x,y,()=>c.drawImage(im,-w/2,-h/2,w,h),ang,flip?-1:1,1)
}
function crop(k,x,y,w,h,u,t,a,b){let im=tex(k);c.drawImage(im,im.width*u,im.height*t,im.width*a,im.height*b,x-w/2,y-h/2,w,h)}
function cut(x,y,w,h,fn,ang=0){c.save();c.beginPath();c.ellipse(x,y,w,h,ang,0,tau);c.clip();fn();c.restore()}
function glow(x,y,r,col,a=1,h=r){
 if(a<=.001)return
 if(!hues.has(col)){
 let l=document.createElement('canvas');l.width=l.height=256;let g=l.getContext('2d'),v=g.createRadialGradient(128,128,0,128,128,128)
 for(let [t,b] of [[0,'ff'],[.17,'dc'],[.45,'75'],[.71,'29'],[1,'00']])v.addColorStop(t,col+b)
 g.fillStyle=v;g.fillRect(0,0,256,256);hues.set(col,l)}
 alpha(a,()=>c.drawImage(hues.get(col),x-r,y-h,r*2,h*2))
}
function light(...args){if(!o.light)return;if(!o.light)return;let old=c.globalCompositeOperation;c.globalCompositeOperation='screen';glow(...args);c.globalCompositeOperation=old}
function line(col,w,...a){c.beginPath();c.moveTo(a[0],a[1]);for(let j=2;j<a.length;j+=2)c.lineTo(a[j],a[j+1]);stroke(col,w)}
function stroke(col,w){c.strokeStyle=col;c.lineWidth=w;c.stroke()}
function silk(col,w,...a){c.beginPath();c.moveTo(a[0],a[1]);for(let i=2;i<a.length;i+=6)c.bezierCurveTo(...a.slice(i,i+6));stroke(col,w)}
function thread(x,y,u,r,sag,w=5,shade=false){
 let mid=(u+x)/2,high=(y+r)/2+sag*1.35
 for(let [dy,color,b] of [[3,'#14080bc7',1.45],[0,shade?'#231412':'#8c1617',1],[-1,shade?'#a37143':'#fd7450',.38]]){
 silk(color,w*b,x,y+dy,mid,high+dy,mid,high+dy,u,r+dy)}
}
function shape(k){
 if(!silhouettes.has(k)){
 let i=tex(k),m=document.createElement('canvas')
 m.width=256;m.height=Math.round(256*i.height/i.width)
 let g=m.getContext('2d');g.drawImage(i,0,0,m.width,m.height);g.globalCompositeOperation='source-in';g.fillStyle='#07060f';g.fillRect(0,0,m.width,m.height);silhouettes.set(k,m)}
 return silhouettes.get(k)
}
function cast(k,x,y,w,h,ang=0,a=.63){let m=shape(k);alpha(a,()=>pose(x,y,()=>c.drawImage(m,-w/2,-h/2,w,h),ang))}
function item(k,x,y,size,ang=0,depth=1,flip=false){
 if(onMap&&scene=='slope')size*=({lamp:.79,chest:.81,hook:.89,braid:.73,leaf:.9})[k]||1
 const i=tex(k),z=size/max(i.width,i.height),w=i.width*z,h=i.height*z
 if(depth>0){
 glow(x+depth*4,y+depth*7,w*.83,'#0c0914',.87,h*.74)
 if(!flip)cast(k,x+depth*5,y+depth*7,w,h,ang,.53)}
 img(k,x,y,w,h,ang,flip)
}
function raven(x,y,w,angle){
 // Shoulder pivots, downstroke, recovery. The body and talons stay level.
 let h=w*.427,phase=span*p*17
 pose(x,y,()=>{
 for(let z of [-1,1]){
 let a=.39*sin(phase)+.055*sin(phase*2-.68),base=z<0?0:.558
 pose(z*w*.059,-h*.068,()=>crop('flight',z*.215*w,.07*h,.442*w,h,base,0,.442,1),z*a)}
 crop('flight',0,0,.13*w,h,.435,0,.13,1)
 },angle)
}
function stride(k,x,y,w,h,ang,gait,lift){
 if(k=='flight'){raven(x,y,w,ang);return}
 // Feet roll about the hem. The dog leads with one forepaw, then the other.
 const rig={dun:[.834,.502],paraYoung:[.937,.60],bare:[.818,.59],looseFed:[.872,.5],ser:[.792,.52]}
 let r=rig[k]
 if(!r||gait<.05&&k!='ser'){img(k,x,y,w,h,ang);return}
 let [heel,middle]=r,dual=sin(p*span*(k=='ser'?18:12.6))
 pose(x,y,()=>{
 let top=0
 if(k=='ser'){
 top=.207
 pose(-.082*w,-.301*h,()=>crop(k,.082*w,-.093*h,w,.214*h,0,0,1,.214),.275*sin(T*6+gait))
 }
 let lo=k=='bare'?.45:0
 for(let j=0;j<2;j++){
 let a=j?middle:lo,b=j?1:middle,mid=(a+b)*.5
 let rise=(j?1:-1)*dual*gait
 let dx=.012*w*rise,dy=h*.041*max(0,rise)
 pose((mid-.5)*w+dx,(heel-.5)*h-dy,()=>{
 crop(k,0,(1-heel)*h*.5,(b-a)*w,(1-heel)*h,a,heel,b-a,1-heel)},rise*.141)}
 crop(k,0,(top+heel-.99)*h*.5,w,(heel-top+.01)*h,0,top,1,heel-top+.01)
 if(lo)crop(k,(-.5+lo*.5)*w,h*heel*.5,w*lo,(1-heel)*h,0,heel,lo,1-heel)
 },ang)
}
function actor(name,k,x,y,size,ang=0,gait=0,breath=1,look=1){
 if(onMap&&o.who&&!o.who(name))return
 nearPorch=y<422&&x>515&&x<1041
 if(onMap){size=scaled(k,size);ground(name,x,y,size)}
 const im=tex(k),scale=size/max(im.width,im.height),w=im.width*scale,h=im.height*scale
 const lift=sin(T*2.7+x*.012)*breath*.017,step=sin(p*span*12.6)*gait
 let dx=scene=='house'?cl((x-250)/460)*6:scene=='court'?Math.sign(x-780)*6:scene=='dawn'?12:-6
 frame.people.push({name,k,x,y,size})
 glow(x+dx,y+7,size*.69,'#090911',.86,size*.45)
 cast(k,x+dx,y+9,w,h,ang+.038,.6)
 stride(k,x+step*2.1,y-abs(step)*3.1-lift*h*.46,w*(1-.41*lift),h*(1+lift),ang+.016*breath*sin(1.82*T+x)+.037*step,gait,lift)
 nearPorch=false
}
function spot(key){let m=MAP[scene],d=m.spots[key]||m.points[key];if(!d)throw Error(key);return d.map(i=>(i+.5)*m.unit)}
function route(keys,t){
 let pts=keys.map(k=>typeof k=='string'?spot(k):k)
 if(t>=1)return pts.at(-1).slice()
 let j=(pts.length-1)*cl(t),n=floor(j)
 return pts[n].map((x,i)=>mix(x,pts[n+1][i],j-n))
}
function pin(k){let pos=spot(k);frame.pins[k]=pos;return pos}
function exit(k,dir=0){
 frame.exits.push(k);if(o.mod&&!o.flash)return;let [x,y]=pin(k)
 pose(x,y,()=>{light(0,0,62,'#efa64b',.58);for(let n of [-1,1]){let b=n*9+4*sin(T*2)
 for(let [clr,w] of [['#122432',10],['#ffdf9a',5],['#fffbdd',2]])line(clr,w,-19,b+6,0,b-7,19,b+6)}},dir)
}
function flame(x,y,w){
 let t=T*8+x
 light(x,y,w*1.7,'#ff7917',.5+.09*sin(t),w*1.36)
 let h=w*(.94+.08*cos(t*1.67))
 let j=floor(T*18+x)%24
 pose(x+2*sin(t),y-h*.31,()=>crop('fire',0,0,w*1.1,h*1.41,(j%6)/6,floor(j/6)/4,1/6,1/4),.092*sin(t*.71));light(x,y-h*.13,w*.54,'#ffc554',.7)
}
function spark(x,y,r,w=12,z=T,kind='#ffbe53'){if(!o.particles)return;
 for(let j=0;j<w;j++){let f=(z*.8+hash(j+29))%1
 light(x+sin(f*3+j)*f*r*.5,y-f*r,2+hash(j)*5,kind,.97*(1-f))}
}
function burst(x,y,t,col='#ffbe59',d=123){
 if(t<0||t>=1)return
 for(let i=0;i<24;i++){
 let a=i*2.399,r=d*(.42+.56*hash(i))*(1-(1-t)**3)
 light(x+r*cos(a),y+.69*r*sin(a)+31*t*t,(1-t)*9+2,col,1-t)}
 light(x,y,d*.64,col,.7*(1-t)**3)
}
function fog(x,y,w,h,t){if(!o.env)return;
 for(let i=0;i<9;i++){
 let u=hash(i+15);light(x+w*(u-.5)+32*sin(t*.46+i),y+h*(hash(i+33)-.5)+9*sin(t+i),w*.25,'#88b9c9',.04+.04*sin(t*.6+i),h*.52)}
}
function circle(x,y,r,col,w){c.beginPath();c.arc(x,y,r,0,tau);stroke(col,w)}
function reply(x,y,t,size=78){
 if(t<0||t>1)return
 light(x,y,size,'#ffe093',.7*(1-t)**2)
 alpha(1-t,()=>{for(let i=0;i<3;i++){
 let r=size*(.1+.08*i+.66*t);c.beginPath();c.arc(x,y,r,3.54,5.91);stroke('#ffd897',4-i)}})
}
function tabletop(){
 // Prepared from the same oak floor that reflects light inside the house.
 let m=document.createElement('canvas');m.width=m.height=900;let g=m.getContext('2d')
 g.drawImage(tex('below'),220,410,633,523,0,0,900,900)
 let a=g.createLinearGradient(51,0,849,773)
 a.addColorStop(0,'#1c0c06ad');a.addColorStop(.5,'#c686340d');a.addColorStop(1,'#0d0a15ca')
 g.fillStyle=a;g.fillRect(0,0,900,900)
 let mask=g.createRadialGradient(450,450,295,450,450,465)
 mask.addColorStop(0,'#000');mask.addColorStop(.44,'#000e');mask.addColorStop(1,'#0000')
 g.globalCompositeOperation='destination-in';g.fillStyle=mask;g.fillRect(0,0,900,900)
 images.oak=m
 // Fade only the cut side of a sleeve. Fingers and embroidered cuff remain sharp.
 for(let name of ['grasp','palm']){
 let i=images[name],q=document.createElement('canvas'),g=q.getContext('2d')
 q.width=i.width;q.height=i.height;g.drawImage(i,0,0)
 let side=name=='grasp',edge=g.createLinearGradient(0,0,side?q.width:0,side?0:q.height)
 edge.addColorStop(0,'black');edge.addColorStop(side?.83:.79,'black');edge.addColorStop(1,'#0000')
 g.globalCompositeOperation='destination-in';g.fillStyle=edge;g.fillRect(0,0,q.width,q.height)
 images[name]=q}

}
function close(k,x=784,y=544,w=920,a=1,ang=0){
 alpha(a,()=>{o.lit?.(c.globalAlpha);frame.layers.push(k);glow(x,y,w*.74,'#050b13',.94,w*.66);img(k,x,y,w,undefined,ang)})
}
let boards9=null
function leaf(x,y,w,u){
 if(u<=0)return
 const L=288,F=465,R=481,E=586,Y=780,M=1.03,GX=453,GY=525,k=w/864,wide=E-L,c0=(F-L)/(wide*M),a0=Math.acos(c0),s0=sin(a0),far=wide*s0*M/(M-1)
 const tops=[[283,349],[288,347],[300,333],[320,325],[358,320],[396,316],[436,311],[473,311],[481,313]],a=a0*(1-u)
 const m=(d,b)=>far/(far-d*sin(b)),X=d=>L+d*cos(a)*m(d,a),deep=v=>v*far/(c0*far+v*s0)
 if(!boards9){
  const sheet=()=>{let b=document.createElement('canvas');b.width=b.height=864;return [b,b.getContext('2d')]}
  let [face,g]=sheet(),[dark,h]=sheet(),[grip,q]=sheet()
  g.beginPath();for(let [i,j] of tops)g.lineTo(i,j);g.lineTo(R,Y+1);g.lineTo(283,Y+1);g.closePath();g.clip()
  g.drawImage(images.door,0,0,864,864);g.beginPath();g.ellipse(GX,GY,15,20.5,0,0,7);g.rect(410,514,36,22);g.clip();g.drawImage(images.door,408,452,58,48,408,501,58,48)
  h.drawImage(face,0,0);h.globalCompositeOperation='source-in';h.fillStyle='#080c14';h.fillRect(0,0,864,864)
  q.beginPath();q.ellipse(GX,GY,13.5,18.5,0,0,7);q.rect(412,517,34,16);q.clip();q.drawImage(images.door,0,0,864,864)
  boards9={face,dark,grip}}
 c.save();c.translate(x-w/2,y-w/2);c.scale(k,k)
 // what stands behind the board, where its painted top would look out over the turned one
 for(let i=0;i<tops.length-1;i++){let [p0,q0]=tops[i],[p1,q1]=tops[i+1],n=Math.ceil((p1-p0)/3);for(let j=0;j<n;j++){let z=(p1-p0)/n,top=mix(q0,q1,(j+.5)/n)
  c.drawImage(images.door,p0+z*j,top-24,z,21,p0+z*j,top-3,z+.4,21)}}
 const strip=(im,p0,p1,x0,x1,r)=>c.drawImage(im,p0,300,p1-p0,Y+2-300,x0,Y+(300-Y)*r,x1-x0,(Y+2-300)*r)
 const board=im=>{
  for(let i=0;i<59;i++){let p0=3*i,p1=3*i+3,d0=deep(p0),d1=deep(p1),d=(d0+d1)/2;strip(im,L+p0,L+p1,X(d0),X(d1)+.5,m(d,a)/m(d,a0))}
  let e=(R-F)*sin(a)/s0;if(e>.2)strip(im,F,R,X(wide),X(wide)+e,m(wide,a)/M)}
 c.drawImage(boards9.face,280,300,L-280,Y+2-300,280,300,L-280,Y+2-300)
 board(boards9.face)
 let d=deep(GX-L),g=1+.27*(cos(a)-c0)/(1-c0),r=m(d,a)/m(d,a0);c.drawImage(boards9.grip,405,500,70,50,X(d)-(GX-405)*g,Y+(500-Y)*r,70*g,50*r)
 let old=c.globalAlpha;c.globalAlpha=old*.26*u;board(boards9.dark);c.globalAlpha=old
 c.restore()}
function gates(k,x,y,w,h,u,A=1.26,sx=8,sy=11,a=.66){
 const th=A*u,half=(im,z,dx,dy)=>{c.save();c.translate(x+z*w/2+dx,y+dy);c.transform(cos(th),z*sin(th),0,1,0,0);c.drawImage(im,z<0?0:im.width/2,0,im.width/2,im.height,z<0?0:-w/2,-h/2,w/2,h);c.restore()}
 for(let z of [-1,1])alpha(a,()=>half(shape(k),z,sx,sy))
 for(let z of [-1,1]){half(tex(k),z,0,0);alpha(.34*sin(th),()=>half(shape(k),z,0,0))}}
let way9=null
function way(){
 if(!way9){
  const X=404,Y=1000,b=way9=document.createElement('canvas');b.width=208;b.height=120
  const g=b.getContext('2d'),im=images.courtBlue
  g.save();g.translate(0,0);g.scale(1,-1);g.drawImage(im,X,Y-120,208,120,0,-120,208,120);g.restore()
  g.fillStyle='rgba(9,17,44,.3)';g.fillRect(0,0,208,120)
  const m=g.createLinearGradient(0,0,208,0);for(let [z,a] of [[16,0],[30,1],[178,1],[194,0]])m.addColorStop(z/208,'rgba(0,0,0,'+a+')')
  g.globalCompositeOperation='destination-in';g.fillStyle=m;g.fillRect(0,0,208,120);g.globalCompositeOperation='source-over'
 }
 c.drawImage(way9,404,1000)}
let post9=null
// What the gate of the yard hangs on: the painted post of that very wattle at either hinge, its foot on the line the boards
// stand on, and the painted rail from each post on to the wattle.
function posts(){
 if(!post9){
  const cut=(w,h,f)=>{const b=document.createElement('canvas');b.width=w;b.height=h;f(b.getContext('2d'));return b},im=images.courtBlue
  const post=cut(42,184,g=>{g.scale(2,2);g.beginPath();g.ellipse(10.5,12,9.6,8.6,0,PI,0);g.lineTo(19.5,86);g.quadraticCurveTo(10.5,92,1.5,86);g.closePath();g.clip();g.drawImage(im,557,1020,21,92,0,0,21,92)})
  const rail=cut(108,18,g=>{g.scale(2,2);g.beginPath();g.roundRect(0,0,54,9,3);g.clip();g.rotate(-.175);g.drawImage(im,-229.5,-1041.4,1568,1120)})
  const dark=b=>cut(b.width,b.height,g=>{g.drawImage(b,0,0);g.globalCompositeOperation='source-in';g.fillStyle='#060a16';g.fillRect(0,0,b.width,b.height)})
  post9={post,rail,post_:dark(post),rail_:dark(rail)}}
 const at=(k,x,y,r,w,h,z)=>{c.save();c.translate(x,y);c.rotate(r);c.drawImage(post9[k],-w*z,-h,w,h);c.restore()}
 for(let [x,y,r,w] of [[421,1010,2.62,66],[421,1032,2.62,66],[595,1008,.52,64],[595,1030,.52,64]]){alpha(.5,()=>at('rail_',x+6,y+13,r,w,10,0));at('rail',x,y+4,r,w,10,0)}
 for(let x of [426,588]){glow(x+3,1047,23,'#050914',.8,9);alpha(.5,()=>at('post_',x+7,1056,.0,20,86,.5));at('post',x,1049,0,20,86,.5)}}
function atmosphere(k,x,y,w,a){
 const warm=['clay','rail','collar','moon','oneBoot','steps','admit','admitDawn','bond','fiend','stare','shout','clawLoop','anger','throw','bite','wrist','oneBoot','stopped','offer','lanterns','yavScene','farewell']
 alpha(a,()=>{
 if(warm.includes(k)){
 light(x-w*.29,y+w*.16,w*.38,'#f77d27',.085+.059*sin(T*6.2))
 if(['anger','shout','throw','bite','fiend','clawLoop','stare'].includes(k))
 spark(x-w*.32,y+w*.30,w*.57,21)}
 if(scene=='dawn'){
 if(k=='evening'){
 for(let j=0;j<21;j++)light(x+138+213*hash(j),y+134+87*hash(11+j)+3*sin(T*2+j),23,'#f8c679',.44*sin(T*2.7+j),3)}
 else if(k!='millDoor')light(x-175+21*sin(T*.77),y-253,295,'#ffe7a2',.10+.048*sin(T*2.03))
 for(let i=0;i<20;i++)light(x+(hash(i+43)-.5)*w*.67+12*sin(T+i),y+(hash(i)-.5)*w*.69-16*sin(T*.74+i),3.7,'#fff4d7',.38*sin(T*2.04+i))}
 })
}
let wins9=[],now9=[],mark9=''
function relay9(){let k=id+'.'+v;wins9=mark9===k?now9:[];now9=[];mark9=k}
function hold9(a,b,w){
 w=min(w,(b-a)*.39);let i=now9.push([a,b,w]),z=b-w,e=b
 for(let q of wins9.slice(i))if(q[0]<b&&q[1]>b){z=max(z,q[0]+q[2]);e=max(b,z+.6*w);break}
 return s(a,a+w)*(1-s(z,e))}
function vision(k,a=0,b=1,w=920,x=784,y=544,fade=.062){
 let f=hold9(a,b,fade),t=s(a,b)
 if(f>.001){close(k,x+8*(t-.5),y-3*sin(t*PI),w,f);atmosphere(k,x,y,w,f)}
}
function insert(a,b,fn,fade=.06){
 alpha(hold9(a,b,fade),()=>{o.lit?.(c.globalAlpha);frame.layers.push(id);glow(783,549,747,'#050d16',.97,570);fn(s(a,b))})
}
function beam(x,y,r,ang,spread=.32,color='#82ffc4'){
 if(!fx)return
 pose(x,y,()=>{let g=c.createLinearGradient(0,0,r,0)
 g.addColorStop(0,color+'9b');g.addColorStop(.4,color+'44');g.addColorStop(1,color+'00')
 c.beginPath();c.moveTo(0,-6);c.lineTo(r,-r*spread);c.lineTo(r,r*spread);c.lineTo(0,6);c.fillStyle=g;c.fill()
 },ang)
 light(x,y,95,color,.43)
}
function drift(k,x,y,w,ang=0){if(!o.env)return;
 let a=sin(T*1.7+x)*.016
 img(k,x,y,w,undefined,ang+a)
}
function dust(){
 if(!fx)return
 for(let i=0;i<63;i++){
 let y=(1300+hash(i+63)*H-(T*(scene=='slope'?21:9))%1200)%1200,x=hash(i*74)*W+12*cos(i+T)
 light(x,y,2+4*hash(42+i),scene=='slope'?'#9cf8ae':'#ffdf8a',.19+.23*sin(T*1.7+i))}
}
function actorMark(x,y,i,sz){
 let col=['#ffce54','#65fff5','#ff8190'][i]
 let n=[3,4,6][i]
 for(let [b,l] of [['#10161b',10],[col,5]]){
 let pts=[];for(let j=0;j<=n;j++)pts.push(x+sz*cos(tau*j/n-PI/2),y+sz*sin(tau*j/n-PI/2))
 line(b,l,...pts)}
}
function guest(i,x,y,sz,lean=0,pace=0){if(!party[i])return;
 sz=heroLength()
 let k=party[i]||(frame.managed?['cossack','plastun','shield'][i]:'custom')
 if(k=='custom')item('socket',x,y,sz*.73,.78)
 else actor('guest'+i,k,x,y,sz,lean,pace)
 actorMark(x+sz*.34,y+sz*.32,i,sz*(scene=="slope"?.182:.16))
 frame.guests.push([i,k,x,y])
}
function visitors(){
 if(!o.internalParty||scene=='dawn'||frame.managed)return
 let cells={house:[[6,8],[7,7],[6,7]],below:[[6,8],[7,8],[5,8]],court:[[6,8],[7,8],[6,7]],slope:[[9,17],[11,17],[13,17]]}[scene]
 party.forEach((k,i)=>{let [x,y]=cells[i],u=MAP[scene].unit;guest(i,(x+.5)*u,(y+.5)*u,u*.86)})
}
function draw(){
 if(!ready)return
 relay9()
 frame={scene,id,v,p,pins:{},people:[],layers:[],exits:[],guests:[],events:[],t:T}
 c.setTransform(rot?-1:1,0,0,rot?-1:1,rot?W:0,rot?H:0)
 c.lineJoin=c.lineCap='round'
 if(o.sheet==='over'){c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,W,H);
  if(scene==='slope'){onMap=true;c.save();c.beginPath();c.rect(0,0,0,0);c.clip();watchmen();c.restore();onMap=false}
  if(active||o.rest){stories[scene]()}else if(scene==='dawn'&&spoilers)lastPlate();return}
 onMap=true;floorLight()
 if(o.mod&&scene==='court')garden();if(o.mod&&scene==='slope')shadows9();fields[scene]();visitors();if(o.particles)dust();accents();if(o.mod)finishRoom()
 onMap=false
 if(hover&&!frame.targets[hover])hover=''
 if(chosen&&!frame.targets[chosen])chosen=''
 c.setTransform(1,0,0,1,0,0)
 
 let haze=Number($('wash').value)/100
 if(haze)alpha(haze,()=>{c.fillStyle='#fff';c.fillRect(0,0,W,H)})
 if(watch)watch(frame)
}

'use strict'
let onMap=false,lens=null,hover='',chosen='',modern=true,grids={},litDevil
const atNight=()=>scene=='slope'||scene=='court'
const inspection=()=>scene=='below'&&no()>=2&&no()<=4
const important=()=>scene=='dawn'||['HA07','HA10','BE05','BE06','BE07','SL10','CO04'].includes(id)||isCase('BE08',0)||isCase('SL06',2,3,4,5)||isCase('SL09',3,4)||isCase('SL12',0,1,2,3)||isCase('CO03',0,1,2)||id=='CO05'&&v>0||id=='SL11'&&[1,2,3,4,5,6,7].includes(v)
const isCase=(k,...set)=>id==k&&set.includes(v)
const busy=(...k)=>!!o.go&&k.includes(no())
function large(){return lens??important()}
const enabled=k=>!modern||$(k).checked
const intensity=(k,x)=>enabled(k)?.96+.026*sin(T*8+x)+.011*sin(T*4.3+x):0
function floorLight(){
 if(atNight()){
 img(scene+(modern?'Blue':'Ref'),784,560,W,H)
 if(modern&&scene=='court')way()
 if(modern){
 c.globalCompositeOperation='lighter'
 for(let [k,x] of scene=='slope'?[['Fire',1090]]:[['West',606],['East',982]]){
 alpha(intensity(k,x),()=>img('Ray'+k,784,560,W,H))}
 c.globalCompositeOperation='source-over'}
 }else{
 img(scene,784,560,W,H)
 if(scene!='dawn')alpha(.84,()=>img('shade'+scene,784,560,W,H))
 }
 if(!o.mod&&$('grid').checked)boardGrid()
}
function boardGrid(){
 if(!grids[scene]){
 let q=document.createElement('canvas');q.width=W;q.height=H
 let g=q.getContext('2d'),m=MAP[scene],u=m.unit
 for(let [j,row] of m.rows.entries())for(let [i,t] of [...row].entries()){
 if(t=='#')continue
 let x=i*u,y=j*u
 g.strokeStyle='#19193257';g.lineWidth=3.25;g.strokeRect(x,y,u,u)
 g.strokeStyle='#ffebb867';g.lineWidth=1.3;g.strokeRect(x,y,u,u)
 for(let [a,b] of [[1,0],[0,1],[-1,0],[0,-1]]){
 if(m.rows[j+b]?.[i+a]=='#'){
 g.beginPath();g.moveTo(x+u*(1+a+b)/2,y+u*(1+b-a)/2);g.lineTo(x+u*(1+a-b)/2,y+u*(1+b+a)/2);g.strokeStyle='#ffe0a280';g.lineWidth=2.1;g.stroke()}}
 }
 if(atNight()){g.globalCompositeOperation='destination-out';g.drawImage(tex(scene+'Mask'),0,0,W,H)}
 grids[scene]=q}
 c.drawImage(grids[scene],0,0)
}
const lengths={pledge:119,oneFed:119,bootFixed:105,bare:120,looseFed:120,asleep:134,fed:120,kat:118,sew:104,stepKat:107,liftKat:120,yav:119,mom:121,curled:89,ser:86,sit:74,paraYoung:66,dun:66,bentDun:62,mush:69,devil:78,crow:44,flight:106,cock:39,dom:73,teeth:69}
const sprites=new Map()
function lamplight(k){
 let key=k+Number(enabled('West'))+Number(enabled('East'))
 if(!sprites.has(key)){
 let z=images[tints[k]],q=document.createElement('canvas'),g=q.getContext('2d')
 q.width=z.width;q.height=z.height;g.drawImage(z,0,0)
 g.globalCompositeOperation='source-atop'
 for(let [n,e] of [['West',0],['East',1]]){
 let effective=enabled(n),lit=(k=='kat'||k=='stepKat')==!!e
 let a=g.createLinearGradient(q.width*e,0,q.width*.5,q.height*.68)
 a.addColorStop(0,effective?(lit?'#ffcd7752':'#ffb35a25'):(lit?'#131a3c85':'#1916413a'))
 a.addColorStop(.33,effective?'#ffad4010':'#1b2a5521')
 a.addColorStop(1,'#23152e00')
 g.fillStyle=a;g.fillRect(0,0,q.width,q.height)}
 sprites.set(key,q)}
 return sprites.get(key)
}
let nearPorch=false
const heroLength=()=>MAP[scene].unit*(scene=='slope'?1.04:.96)
function scaled(k,size){
 if(o.mod&&['curled','ser','sit','stopDog','waitDog'].includes(k))return k=='sit'?68:73
 if(HERO[k])return heroLength()
 const a=k=='liftKat'?size/139:k=='devil'?size/119:1
 return lengths[k]?lengths[k]*a:size
}
function sprite(k){
 if(o.mod&&onMap&&k==='mom'&&scene==='dawn')return images.mother
 if(o.mod&&onMap&&k==='yav'&&scene==='court')return images.worried
 if(onMap&&modern&&nearPorch&&scene=='court'&&['kat','looseFed','stepKat'].includes(k))return lamplight(k)
 if(onMap&&k=='devil'&&modern&&enabled('Fire')){
 if(!litDevil){
 let i=images[tints[k]],q=document.createElement('canvas')
 q.width=i.width;q.height=i.height;let g=q.getContext('2d')
 g.drawImage(i,0,0);g.globalCompositeOperation='source-atop'
 let a=g.createLinearGradient(0,i.height*.72,i.width,.36*i.height)
 for(let [t,col] of [[0,'#1d275f47'],[.46,'#81311900'],[.77,'#ff994433'],[1,'#ffec92c2']])a.addColorStop(t,col)
 g.fillStyle=a;g.fillRect(0,0,i.width,i.height);litDevil=q}
 return litDevil}
 return images[onMap&&tints[k]||k]
}
function ground(name,x,y,r){
 if(!atNight())return
 if(name=='crow'){light(x-4,y-4,r*1.52,'#9bdefb',.47,r*1.18);light(x-6,y-2,r*.81,'#c9eeff',.51,r*.69)}
 else if(name=='para'||name=='dun'){
 light(x,y+12,r*1.28,'#a6ffd4',.43,r*1.05);glow(x,y-4,r*.59,'#09162a',.91,r*.63)}
 else {
 glow(x,y+3,r*.81,'#080e19',.49,r*.86)
 if(name.startsWith('guest')||name=='mush'||name=='devil'&&enabled('Fire'))light(x-3,y-r*.16,r*.67,'#ffdaa0',.18,r*.62)}
}
function accents(){
 let pts=frame.targets={}
 if(scene=='dawn'||large()&&(active||inspection()))return
 function point(k,x,y,r){pts[k]=[x,y,r]}
 for(let [k,[x,y]] of Object.entries(frame.pins)){
 if(['fed','fed1','fed2','cat','kat1','kat2','ser','mush','devil','crow','yav','in','roost'].includes(k)||/^[pd](\d|al|mid|rav)/.test(k))continue
 if(k=='old'&&!frame.hasIron)continue
 if(k=='bench'&&no()!=3&&no()!=4)continue
 if(k=='braid'&&no()<10)continue
 point(k,x,y,({box:115,model:98,bed:92,stove:112,gate:81,well:96,bench:89})[k]||MAP[scene].unit*.65)}
 if(scene=='house')point('bowl',1020,948,27)
 for(let [k,u] of Object.entries(frame.irons||{}))point(k,...u,29)
 if(frame.rooster)point('roost',140,693,28)
 for(let {name,k,x,y,size} of frame.people){
 if(k=='flight'||k=='crow'&&!frame.pins.crow||name=='fed'&&k=='asleep'&&id=='HA05')continue
 point(name,x,y,size*.64)}
 for(let [k,[x,y,r]] of Object.entries(pts)){
 if(k!=hover&&k!=chosen&&!$('spots').checked)continue
 let a=k==chosen?.48:k==hover?.4:.27
 let blend=c.globalCompositeOperation;c.globalCompositeOperation='screen'
 glow(x,y,r*1.43,'#ffda78',a,r*1.22);c.globalCompositeOperation=blend}
}
'use strict'
const no=()=>Number(id.slice(2)),is=(n,j)=>no()==n&&(j==null||j==v)
function clicks(x,y,beats,right=false,size=1,weak=false){
 let dip=0
 for(let [j,b] of beats.entries()){
 let t=(p-b)*span,near=j?(b-beats[j-1])*span/2:1,far=j<beats.length-1?(beats[j+1]-b)*span/2:1
 if(t>-.24&&t<.55){
 let up=min(.24,near),down=min(.35,far),low=t<0?near<.24?.34:0:far<.35?.34:0
 let hit=t<0?t<-up?0:low+(1-low)*s(-up,0,t):t>down?0:low+(1-low)*(1-s(0,down,t))
 dip=max(dip,hit);reply(x,y+(right?25:-25),t/.54,weak?53:117);if(t>=0&&t<.05)frame.events.push(['knock',b,x,y])
 }}
 pose(x,y,()=>{let h=(weak?53:104)*(1-dip)
 glow(0,-14,136,'#090815',.84,75)
 img('palm',0,122+h,174,320,-.095)
 },right?PI:0,size)
}
function stew(x,y,w,empty=false){
 item(empty?'basin':'porridge',x,y,w,0,1.27)
 if(!empty&&onMap&&scene=='house'&&id!='HA06'){
 let inspect=id=='HA02'&&v?s(.35,.52):0
 // Close the surface over the leaves until the bowl is examined.
 alpha(1-inspect,()=>cut(x,y,w*.33,w*.33,()=>{
 for(let j=0;j<20;j++){
 let a=j*2.399,r=w*.25*sqrt(j/20)
 pose(x+r*cos(a),y+r*sin(a),()=>crop('porridge',0,0,w*.32,w*.22,.335,.687,.23,.118),a)}
 glow(x,y,w*.38,'#f3d9ae',.36)
 }))}
 if(!empty)for(let i=0;i<4;i++){let f=(i*.27+T*.28)%1;light(x+w*(.12*sin(4*f+i)-.1),y-w*.62*f,w*.12,'#f3d9ae',.19*(1-f),w*.28)}
}
function houseField(){
 const N=o.now;let n=N&&!o.go?1:no(),late=n>=10||is(9,2)&&p>.48,gone=n===12||n===11&&p>=.63
 let sett=n==9&&v==2?s(.36,.64):n>9||n==5&&v>=3?1:0
 let after=n==11?s(.57,.74):n==12?1:0
 if(N&&!busy(9,11)){late=N.night;gone=!N.kat;sett=N.asleep?1:0;after=N.away?1:0}
 let heat=(n==11?1-.54*win(.085,.812,.147):1)-.22*after
 let dark=N&&!busy(9)?(N.night?1:0):n>=10?1:n==9&&v==2?s(.36,.88):0
 alpha(dark*.49,()=>{c.fillStyle='#06132d';c.fillRect(0,0,W,H)})
 light(810,58,224,'#98ddff',.71-dark*.45+.29*after,178)
 alpha(after,()=>{glow(225,326,513,'#10173b',.52);light(812,116,357,'#618ad5',.44,607)})
 beam(812,73,581,1.94,.27,'#91bbf1')
 for(let x of [25,1560])drift('fir',x,1034,312)
 for(let x of [380,1128]){img('gate',x,830,557,108,PI);item('leaf',x-164,856,82,-.4)}
 let shift=N&&!busy(9)?(N.bench?1:0):n==9? (v==0?s(0,.15):1):n>9?1:0
 item('plank',559+504*shift,507+30*shift,236,0,.3);item('cloth',562,507+38*dark,90,.98+dark*.23)
 item('plank',1227,258,227,0,.3)
 item('rug',805,582,399,.04,.45)
 pin('stove');item('hearth',280,315,297,0,2)
 item('shop',298,468,224,.016)
 light(278,444,393,'#ff8524',(.43+.057*sin(T*6.4))*heat,321)
 flame(264,397-39*(1-heat),68*heat);spark(270,384,44,5)
 let draft=N&&!busy(11)?(N.away?1:0):n>=12?1:n===11?s(.04,.18):0
 img('bolt',266+draft*74,394,89,29)
 if(n==6){
 if(!v||v==1){let u=s(.07,.37);item('cloth',376,469-43*u,58,.21);alpha(win(.084,.59),()=>item('handDark',389,363+58*u,49,-.16))}
 if(v==2&&p<=.76){let u=s(.11,.41),a=s(.45,.76);stew(393,469-86*(u-a),69-23*(u-a),p>.53)}}
 if(n==6&&p>.49||n==7){actor('dom','dom',419,326,73,.05)}
 if(n==6&&p>.76&&v==1)img('soot',415,450,84)
 if(n==6&&p>.76&&v==2)stew(393,469,69,true)
 if(n==7){
 let reach=s(.09,.46),caught=v==0?s(.47,.82):0,fall=v?s(.49,.8)**1.5:0
 let X=410-48*caught,Y=395+74*caught+64*fall
 alpha(1-s(.47,.87,fall),()=>item('ward',X,Y,64,.1+caught-.54*fall))
 alpha(win(.06,.918),()=>item('crook',X-139+74*reach,Y-23-32*fall,165,-.026))
 if(p>.46)burst(408,395,(p-.46)*4,'#ffcb74',36)}
 let reveal=n==8&&v?s(.14,.46):n==12?(v==1?s(.15,.55):v>1?1:0):0
 let opened=n==12&&v>=2?(v==2?s(.2,.65):1):0
 if(N&&!(busy(8,12)&&v)){reveal=N.cellar||N.hatch?1:0;opened=N.hatch?1:0}
 let [cx,cy]=spot('cellar');if(reveal>.65)pin('cellar')
 if(reveal>0){
 if(opened>.02)img('stair',cx,cy,147,118)
 let fold=1-opened
 pose(cx-71,cy,()=>{img('plank',71,0,143,112);img('handle',104,0,38)},0,max(.065,fold),1)
 if(opened>.85)exit('exit',PI)
 }
 cast('rug',cx+126*reveal+1,cy+18*reveal+6,186-59*reveal,128,.055+.09*reveal,.71)
 img('rug',cx+126*reveal,cy+18*reveal,184-59*reveal,126,.055+.09*reveal)
 let [bx,by]=pin('bed')
 item('bed',bx-23,by-9,251,0,1.65)

 let seat=N&&!busy(3)?!!N.boot:n>3||is(3)&&p>.26
 let [x,y]=pin('fed')
 let prior=c.globalAlpha,portrait=0&&active&&large()?(n==1?win(.08,.61):n==3?max(win(0,.29),win(.34,1)):n==9&&v==2?max(win(0,.39),win(.4,1)):n==10&&v?win(0,.63):is(12,0)?win(0,1):0):0;c.globalAlpha*=1-portrait
 if(sett>=.66){
 let breathe=sin(T*2.17), X=bx-23,Y=by-9
 let B=tex('bed'),bw=B.width*251/B.height
 pose(X,Y,()=>{
 glow(2,-32,64,'#20121a',.81,91)
 img('asleep',0,-14,lengths.asleep,93+breathe*1.34,PI/2-.022)
 let lift=2.1*breathe
 crop('bed',0,54-lift*.5,bw,118+lift,0,.371,1,.47)
 glow(0,-7-lift,57,'#151326',.49,8)
 light(-22,5-lift,34,'#c7e3fc',.17,8)
 })
 frame.people.push({name:'fed',k:'asleep',x:X,y:Y,size:lengths.asleep})
 }else{
 let moving=sett*.9,si=n==3?s(.12,.43):seat?1:0
 x+=24*si+66*moving;y+=24*si
 actor('fed',seat?'bootFixed':'pledge',x+(seat?0:26),y,149-11*si,.06*sin(T*1.57)+moving*.33,0,.86)
 if(seat)item('bootSolo',x-30,y+49,43,.13,.27)
 }
 c.globalAlpha=prior
 if(n==5&&v!=4){
 let u=s(.22,.57),take=v==3?s(.22,.78):0,bag=v==1?u:v==3?1:0
 pose(bx-25,by-81,()=>{
 if(v<3){
 thread(-34,-2,31,1,-14*u,2.1)
 for(let j=0;j<9;j++)line('#a42519',2.2,-31+7*j,-1-10*u*sin(j*.39),-28+7*j,3-10*u*sin(j*.39))}
 if(v>0&&v<3)for(let j of [-1,1,2])alpha(u,()=>item('feather',36*u*j,19*sin(j*4)*u,29,.78*j*u))
 alpha(bag*(1-take**3),()=>item('pouch',14+86*take,2-19*bag-74*take,47,.3*take))
 if(v>0)alpha(win(.025,.85),()=>img('grasp',122-66*win(.09,.71,.22)+79*take,-15*bag-63*take,112,71,.1))
 },-.015)}
 if(n==9&&v<2&&!large()&&active)pose(1062,536,()=>{
 alpha(win(.102,.95),()=>{
 alpha(v?win(.091,.54,.116):win(.091,.42,.09),()=>clicks(-67,0,[.2,.2433]))
 alpha(v?win(.515,.94,.13):win(.27,.76,.08),()=>{if(!v)pose(164,2,()=>clicks(0,0,[.3605],true,.92,true),.524)
 else img('grasp',222,-87+8*sin(T*39)*win(.58,.8),285,179,-.48)})})
 },0,.35)
 if(n==12&&!v&&active&&!large()){
 alpha(win(.1,.48),()=>img('grasp',1407-73*win(.13,.41,.13),407+6*sin(37*T),148,94))
 alpha(win(.51,.91),()=>pose(1079,538,()=>clicks(0,0,[.613,.6638]),0,.32))}
 if(!gone){
 let u=N&&!(busy(4)&&v<2)?(N.kat==='kat2'?1:0):n==4?(v==0?s(.08,.84):v==1?1-s(.08,.84):v==2?1:0):0
 let [X,Y]=route(['kat1','kat2'],u)
 let r=n==8&&v?s(.35,.91):0,j=n===11?s(.14,.64):0
 let k=n==11&&p>.23?'liftKat':n==4&&v==4&&p>.57?'kat':n>=9||r>.2||u>0&&u<1||N&&N.bench?'kat':'sew'
 X=mix(mix(X,cx,r),262,j);Y=mix(mix(Y,cy,r),321,j)+101*sin(PI*j)
 if(o.mod&&n===11){
 let step=s(.1,.34),lift=s(.38,.625)
 X=mix(mix(616,327,step),278,lift)
 Y=mix(mix(392,391,step)+21*sin(PI*step),293,lift)
 j=lift;k=lift>.03?'liftKat':'kat'
 }
 let a=n==4&&v==4?2.54*s(.36,.84):n==11?.67*win(.21,.49,.09):.02
 if(n==11&&p>.21)light(X,Y,172,'#ffc075',.7)
 frame.pins[u>.65?'kat2':'kat1']=[X,Y]
 let cover=1?0:active&&n==11?win(.22,.487):active&&n==10?win(.01,.98):0
 let prior=c.globalAlpha;c.globalAlpha*=1-cover
 actor('kat',k,X,Y,max(30,139*(1-.82*j**4)),a-j*.65,sin(PI*u)+sin(PI*r));c.globalAlpha=prior
 if(n==4&&v==3&&active){let a=s(.16,.68);thread(X-28,Y+23,X+33,Y+13,29-20*a,2.7);img('needle',X+18*a,Y+17,42,37,.68);light(X+19*a,Y+12,14,'#fff2dc',.77)}
 if(n==4&&v==4)alpha(1-s(.28,.65),()=>item('cloth',X-9,Y+42,62-28*s(.12,.45),.47))
 }else item('slipper',385,485,53,-.7)
 if(n==11&&p>.6&&p<.959)spark(273,189,109,26,p*2)
 let [dx,dy]=pin('ser')
 prior=c.globalAlpha;
 actor('ser','curled',dx,dy,lengths.curled,0,0,0)
 let dog=lengths.curled;cut(dx-11,dy-3,24,16,()=>img('curled',dx,dy-.8*sin(T*2.57),dog,tex('curled').height/tex('curled').width*dog+1.6*sin(T*2.57)))
 c.globalAlpha=prior;stew(dx+68,dy-5,40)
 if(n==2&&active&&!large()){
 if(!v)reply(dx-90,dy-23,(p-.16)*3,49)
 else if(p>.33)alpha(win(.36,.86),()=>img('grasp',dx+143-45*win(.37,.84,.18),dy-28,77,52,.14))}
 if(n==11&&p>=.61&&p<.79)burst(271,348,(p-.61)/.18)
 frame.state={night:late,away:gone,open:opened>.85,sleeping:sett>=.66}
}
function roofSoft(){
 let f=win(.65,1,.062);if(f<=.001)return
 frame.layers.push('roof')
 // дописанная картина закрывает поле целиком: труба своей хаты слева, крыши соседей справа
 alpha(f,()=>{let im=tex('roof'),k=im.width/1024;c.drawImage(im,0,60*k,1024*k,731.4*k,0,0,1568,1120)})
}
function houseStory(){
 switch(no()){
 case 1:vision('rail',.08,.61,823);vision('moon',.56,1,792);break
 case 2:
 vision('dogSleep',0,v?.49:1,931)
 if(v)insert(.38,1,()=>{close('oak',784,548,848);stew(784,540,532);light(809,421,131,'#ffd686',.25)})
 break
 case 3:vision('rail',0,.29);vision('oneBoot',.34,v?.724:1,941,784,508+(v?49:23)*s(.32,.68));if(v)vision('turn',.661,1);break
 case 4:
 if(v==2){vision('moon',0,1);light(573,290+63*p,106,'#a5eaff',.21)}
 if(v==3)insert(0,1,()=>{close('redSleeve');let y=478+6*sin(7*T)
 thread(637,y,820,652,62+18*sin(T*2.8),4);item('needle',668,y-20,129,.92);light(691,y-35,40,'#fff7dd',.82)})
 if(v==4){vision('redSleeve',0,.46);alpha(win(.09,.47),()=>img('cloth',795,680,338-160*s(.12,.43),247,-.3+s(.1,.45)*.26));vision('turned',.4,1)}
 break
 case 5:insert(0,1,()=>{
 close('seam');let lift=s(.24,.62),bag=v==1?lift:v==3?1:0
 let peel=v==3?s(.23,.77):0
 if(v!=4){
 let y=561-23*lift
 thread(697,557,840,580,-32*lift,4)
 if(v==1||v==2||v==3)for(let j=0;j<7;j++){
 let t=s(.1+j*.029,.54+j*.035)
 alpha(t,()=>item('feather',720+sin(j*3.1)*124*t+j*15,572+cos(j*4)*122*t,114,t*(j-.71)))}
 if(bag>0){let x=738+419*peel,h=573-139*bag-112*peel
 alpha(bag*(1-s(.69,.94,peel)),()=>item('pouch',x,h,211,.16*peel))}
 if(v>0&&v<4){let approach=s(.04,.24)-s(.61,.96)
 alpha(win(.06,.97),()=>img('grasp',1220-277*approach,544-105*lift,436,288,.07))}
 }
 });break
 case 6:insert(0,v==1?.69:1,()=>{
 close('brick');let u=s(.1,.38),a=v==3?1:s(.53,.73)
 alpha(a,()=>item('dom',760,536,371,0,.1))
 if(v==0||v==1)alpha(1-s(.47,.59),()=>{item('cloth',712,612-63*u,242,.21);item('handDark',685,378+102*u,152,-.16)})
 if(v==2){let z=win(.17,.79,.24)
 if(p<.44||p>.56)alpha(1-s(.82,1,z),()=>stew(787,788-240*z,284-94*z,p>.51))
 }
 })
 if(v==1)vision('wash',.61,1)
 break
 case 7:insert(0,1,()=>{
 close('brick');let u=s(.05,.46),caught=v==0?s(.47,.82):0,fall=v?s(.49,.8)**1.5:0
 let x=785-259*caught,y=504-142*caught+394*fall
 alpha(1-s(.35,.79,fall),()=>item('ward',x,y+130,323,-.018-fall*.55))
 let hx=mix(424,785,u)-259*caught,hy=504-142*caught-132*s(.48,.82)*v
 cast('crook',hx-264,hy+32,595,89,0,.62);img('crook',hx-270,hy+19,595,89)
 light(hx,hy,45,'#ffd987',.6*win(.38,.66))
 if(p>.46)burst(777,507,(p-.46)*4,'#ffcb74',48)
 });break
 case 8:if(!v)insert(.06,.95,()=>{let t=win(.17,.81,.24);close('oak');item('rug',784+37*t,560,647-78*t,.03+.035*t);alpha(t,()=>img('grasp',1117-91*t,660,384,262))});break
 case 9:
 if(v<2)insert(0,1,()=>{close('oak');clicks(651,553,[.2,.2433]);if(!v)clicks(917,521,[.3605],true,.92,true)
 else img('grasp',1085,497+5*sin(T*39)*win(.58,.8),428,292)
 })
 else {vision('oneBoot',0,.39);vision('sleep',.4,1,886,784,544+2*sin(T*2.2))}
 break
 case 10:if(!v)vision('clay',0,1);else{vision('collar',0,.63);vision('katGasp',.57,1,764);if(p>.58)reply(1118,239,(p-.58)*6)}
 break
 case 11:
 insert(0,.33,()=>{close('flue');let u=s(.04,.2)
 img('shutter',777+365*u,637,278,297,-.04);flame(764,729-36*u,156-91*u)})
 vision('throw',.22,.487,814,832,587-91*s(.24,.47))
 if(p>.61){roofSoft();alpha(win(.64,.99),()=>{for(let i=0;i<41;i++){let t=s(.672+i*.0019,.95+i*.0009),q=t*2.2;let X=219+t*1190+7*sin(i*7),Y=806-520*sin(q)+9*cos(i*5),f=(1-t*.6)*win(.672,.99,.045)*(1-i/70);light(X,Y,13+17*hash(i)*(1-i/60),'#ff8a24',.62*f);light(X,Y,4+5*hash(i+9),'#fff0b4',f)}})}
 break
 case 12:
 if(!v){vision('sleep',0,1,910,784+2*sin(T*31)*win(.17,.41));alpha(win(.09,.47),()=>img('grasp',1209-181*win(.12,.45,.12),690+7*sin(37*T),484,298));alpha(win(.47,.921),()=>{img('plank',784,800,724,201);clicks(765,761,[.613,.6638],false,.75)})}
 else if(v<3)insert(.06,.93,()=>{let u=v==2?1:s(.16,.71),a=v==2?s(.18,.73):0
 close('oak');img('stair',735,540,493,458)
 pose(486,544,()=>{img('plank',246,0,496,457);img('handle',361,0,112)},0,1-a*.97,1)
 img('rug',743+431*u,548+56*u,641-312*u,492,.115*u)
 if(v==2)alpha(win(.08,.76),()=>img('grasp',1016-a*353,511,394,268))})
 break
 }
}
const tokens=['bolt','shutter','toy','candle'],pieces=[]
function boxStatus(){
 let n=no()
 if(n==2)return v>=3?(v==3&&p<=.382?1:2):p<.55?0:1
 if(n==3)return v==3?(p<.53?5:1):p>.46?v+3:0
 if(n==4)return v==1?(p<.6?6:7):p>.45?6:0
 return boxMode
}
function modelStatus(){
 if(no()==7)return v==1?(p<.68?1:2):p>.71?1:0
 if(no()==8)return v==1?toyMode:p>.55?3:0
 return no()==6?0:toyMode
}
// Blender units are board pixels at scale 1. The pivot, pin and shaft share one orthographic projection.
function metal(k,x=0,y=0,ang=0,sh=0){
 let [cx,cy,w,h]=PARTS[k],name='K'+k
 pose(x,y,()=>{
 if(sh)cast(name,cx+3,cy+sh,w,h,0,.62)
 img(name,cx,cy,w,h)
 },ang)
}
function casket(){
 let z=boxStatus(),key=is(2,0)||is(3,3),crack=is(4,0)
 let lift=key?s(.621,.948):is(2,1)||is(2,2)?s(.46,.79):crack?s(.453,.688):[1,2,6,7].includes(z)?1:0
 let engaged=key?s(.398,.476):lift
 let unjam=is(3,3)?1-s(.448,.571):z==5?1:0
 let angle=.062*unjam
 let lost=crack?s(.63,.94):z>=6?1:0
 let badge=z==2?'empty':z==6?'fracture':z==7?'gather':'body'
 let open=lift>.002
 let around=(n,maxN)=>String(Math.round(n*maxN)).padStart(2,'0')
 let u=s(.027,.201),press=s(.201,.274)-s(.492,.577),twist=s(.272,.421),ret=s(.54,.65)
 // Projection of the lock centre and shaft tip from the same 42° Blender camera.
 let A=42*PI/180,contact=161*sin(A)+69*cos(A),tipOffset=125.5*sin(A)
 let Kx=112*(1-u)+169*ret, Ky=contact+tipOffset+45*(1-u)+57*ret-26*press
 let present=key&&p>.002&&p<.65
 let index=around(lift,72)
 frame.lock={x:Kx,y:Ky,tip:Ky-tipOffset,contact,press,twist,engaged,lift,angle,visible:present,z,index}
 glow(0,104,345,'#100914',.91,167)
 glow(11,167,297,'#060b15',.84,75)
 metal(badge)
 if(open)alpha((1-s(.10,.82,lift))*.67,()=>glow(0,18,266,'#100908',1,137))
 let bump=crack?21*sin(s(.387,.555)*PI):0
 alpha(1-lost,()=>metal('cap'+index,lost*81,4*unjam-bump-163*lost,angle+.39*lost,3))
 let slide=78*engaged
 if(z!=4)metal('slide',slide,132,0,3)
 else metal('slide',62,155,.863,5)
 if(z==3)img('bolt',-177,123,97,32,.43)
 if(present){
 let opacity=win(0,.65,.056)
 alpha(opacity,()=>{
 c.save();c.beginPath();c.rect(-500,151,1000,460);c.clip()
 metal('bit'+around(twist,24),Kx,Ky,0,9-5*press)
 if(o.mod){let f=twist*.42
 pose(Kx+21,Ky+57,()=>{glow(108,43,121,'#221018',.58,72);img('grasp',106,32,230,149)},f+.06)}
 c.restore()
 light(Kx,Ky+40,28,'#ffde98',.23*sin(PI*twist))
 })}
 if(is(2,3)||is(4,1)){
 let a=s(.19,.394)-s(.53,.79),take=s(.385,.75)
 if(is(2,3)&&p>.382)alpha(1-take**3,()=>item('balm',94+123*take,-3-138*take,139,.23*take))
 alpha(win(.062,.856),()=>{
 if(is(4,1))item('cloth',370-284*a,44,124,.19)
 img('grasp',423-226*a,is(4,1)?2:-52-111*take,304,193)})}
 if((no()==3&&v<3||is(2,1)||is(2,2)||crack)&&active){
 let u=s(.06,.435)-s(.49,.65)
 alpha(win(.03,.668),()=>{if(crack)img('mortar',-48,-241+178*u,96,301,2.48+.38*u)
 else img('crook',v<2?-492+138*u:367-166*u,73+45*u,398,81,v<2?.13*u:PI-.25*u)})
 burst(v<2&&!crack?-196:36,114,(p-.446)*6,'#ffd262',62)}
}
function toyDog(x,y,size,up,jaw,turn){
 // Neck and lower jaw are separate rigid parts turning about the two brass pins.
 pose(x,y,()=>{
 let base=()=>img('toy',0,0,285,308)
 let part=(pts,f)=>{c.save();c.beginPath();for(let [x,y] of pts)c.lineTo(x-142,y-154);c.closePath();c.clip();f();c.restore()}
 part([[0,0],[115,0],[125,95],[208,124],[288,123],[288,313],[0,313]],base)
 pose(47,-46,()=>{
 c.translate(-47,46)
 part([[110,0],[292,0],[292,77],[230,83],[201,80],[201,108],[121,101],[94,75]],base)
 pose(59,-75,()=>{
 c.translate(-59,75)
 part([[198,72],[226,81],[265,74],[263,106],[220,118],[195,101]],base)
 },jaw*.42)
 },.485*(1-up)-up*.13,.99-turn*.21,1)
 },0,size/308)
}
function mechanism(big=false){
 let u=no()==7&&!v,fail=no()==8&&!v,collect=is(7,1),puzzle=no()==6,z=modelStatus()
 let t=u||fail?s(.13,.74):collect||z?1:0,cycle=fail||z==3?min(.48,t):t
 const latch=s(.02,.23,cycle),tilt=s(.24,.45,cycle),head=s(.48,.66,cycle),turn=s(.64,.81,cycle),jaw=s(.71,.91,cycle)
 let y=4+t*240
 glow(1,154,520,'#090910',.95,231)
 img('clockHouse',0,-78,712,630)
 for(let [x,a] of [[-194,1],[170,-1],[248,1]]){
 let h=a<0?98:78
 img('cog',x,149,h,h,a*cycle*4.25)}
 img('shutter',-165-97*tilt,35,111*max(.13,abs(1-2*tilt)),112,-.09*tilt)
 img('shutter',163,35,108,112)
 img('bolt',-16+66*latch,103,158,49)
 img('plank',3,248,796,113)
 thread(324,-235,351,y-35,3+6*sin(15*t),4,true);item('bob',351+6*sin(12*t),y,114,sin(t*12)*.08)
 toyDog(-147,98,220,head,jaw,turn)
 item('candle',223,151,108)
 if(cycle<.84)flame(223,114,41)
 let n=fail?s(.44,.67):u?s(.61,.85):z==1||collect?1:0
 let dx=mix(0,-82,n),dy=mix(-53,38,n*n)
 if(fail){dx=0;dy=-53+n*n*315}
 let gone=collect?s(.35,.68):0
 if(u||fail||collect||z<2)alpha((fail?1-s(.7,.95,n):1)*(1-gone),()=>{
 item('charm',dx+gone*203,dy-gone*123,87-n*28,n*2.35)
 light(dx,dy,58,'#ffb74a',.19)
 })
 if(fail&&p>.48&&p<.76)burst(11,170,(p-.48)*4,'#c79855',71)
 if(collect)alpha(win(0,.84),()=>img('grasp',mix(412,35,s(.02,.37))+265*gone,47-132*gone,315,201))
 if(big)for(let i=0;i<4;i++){
 let X=-179+i*119
 img('socket',X,263,104,104)
 if((puzzle||u||fail||collect)&&order[i]!=null){
 let q=puzzle&&active?s(.09+i*.18,.22+i*.18):1
 alpha(q,()=>item(tokens[order[i]],X,263-112*(1-q),75,0,0))
 }}
}
function belowField(){
 let bx=pin('box'),mx=pin('model')
 item('plank',338,617,185,0,.6);item('leaf',331,614,72,.72)
 item('shop',1120,736,148,-.032)
 cast('plank',847,327,270,50,0,.49);img('plank',840,314,265,50);item('shop',1174,564,262,.006)
  flame(1340,1013,34);light(1120,512,260,'#ffab40',.33)
 beam(230,85,584,1.33,.291,'#b4d7eb')
 pose(bx[0],bx[1]-13,casket,0,.353)
 pose(...mx,()=>mechanism(),0,.223)
 pin('in');exit('exit',-PI/2);frame.state={box:boxStatus(),toy:modelStatus()}
}
function belowStory(){
 let n=no()
 if(n==1||is(8,1)){if(v)vision('threshold');return}
 if(n>4){
 insert(0,1,()=>{close('oak',784,554,950);pose(784,591,()=>mechanism(true),0,1.24)})
 return}
 close('oak',784,543,1095)
 pose(784,522,casket,0,1.235)
}

'use strict'
function silhouette(k,x,y,X,Y,w,a=.89){
 let len=hypot(X-x,Y-y),ang=Math.atan2(Y-y,X-x)-PI/2
 cast(k,(x+X)/2,(y+Y)/2,w,len,ang,a)
}
function iron(label,x,y,w=42,angle=-.18){
 if(!frame.irons)frame.irons={}
 frame.irons[label]=[x,y]
 glow(x+3,y+3,w*.55,'#031321',.95,w*.72)
 item('hook',x,y,w,angle,1)
 c.save();c.globalCompositeOperation='screen';alpha(.65,()=>img('hook',x,y,.43*w,.89*w,angle));c.restore()
}
function watchmen(){
 const N=o.now;let n=N&&!o.go?0:no(),both=is(4,5),travelling=n==4&&v!=2,ring=n==7,returning=ring&&v>=3&&v<=5
 let i=1,j=1
 if(N){i=N.p;j=N.d}else if(n==2){i=1+initialStep%5;j=i}
 if(!N&&(n==5||n==7||n==8)){i=2;j=2}
 let pinP=both||is(4,3)||is(5,6)||n==5&&[2,4].includes(v)&&p>.48||n==7&&[1,4].includes(v)||is(8,3)
 if(N&&!busy(5))pinP=pinP||N.pinp
 let pinD=both||is(4,4)||n==5&&[3,4].includes(v)&&p>.48||n==7&&[2,5].includes(v)||is(8,4)
 if(N&&!busy(5))pinD=pinD||N.pind
 let pair=[]
 for(let a of [true,false]){
 let letter=a?'p':'d',index=a?i:j,k=letter+index,locked=a?pinP:pinD
 if(N&&!index)continue
 let x=spot(k),walk=0,w=N?.walk?.[letter]
 if(w){x=route([...w.from,k],w.u);if(a&&pinD&&index==='al')x[1]+=74*sin(w.u*PI);walk=sin(PI*w.u)}
 if(n==2&&!N){
 let u=s(.04,.93),next=letter+(index%5+1)
 x=route([k,next],u);x[1]+=(index==4?-1:1)*(a?-39:39)*sin(PI*u);walk=sin(PI*u);if(p>=.93){k=next;x=spot(next)}
 }
 if(!N&&n==5&&v>=2&&!locked){let t=s(.53,.96);walk=sin(t*PI);x=route([k,letter+'3'],t);if(t>.98)k=letter+'3'}
 if(!N&&travelling&&!locked){
 let t=s(a?.33:.38,a?.89:.995);walk=sin(t*PI)
 x=a?route([k,letter+'mid',[1194,544],[1182,706],[1217,803],letter+'rav'],t):route([k,[689,390],letter+'mid',[1291,494],[1341,685],letter+'rav'],t)
 if(t>.997){k=letter+'rav';x=spot(k)}else if(t>.01)k=letter+'mid'
 }
 if(!N&&(ring&&v!=6&&!locked||is(8,5))){
 let t=is(8,5)?1:returning?1-s(.08,.83):s(.35,.91)
 x=route([k,letter+'al'],t);if(a&&pinD)x[1]+=74*sin(t*PI);walk=sin(t*PI)
 if(t>.98){k=letter+'al';x=spot(k)}
 }
 pair.push({name:a?'para':'dun',img:a?'paraYoung':'dun',k,locked,x,walk,attack:n==8&&v>0&&!locked&&p>.42})
 }
 frame.guards=pair
 let alarm=N&&!busy(7,8)?N.alarm:n==7&&v<3&&p>=.26||is(8,5)
 for(let a of pair){let i=a.name==='para'?0:1,mate=pair.find(b=>b!==a)
 let {name,k,img:key,x:[x,y],locked,walk,attack}=a
 let prank=is(1,0)&&p>.51,disabled=prank&&i==1
 frame.pins[k]=[x,y]
 let ang=alarm?1.38+1.6*sin(T*2.35+i*2):i?.97:2.18
 let tx=x+(i?91:-74),ty=y+121
 if(n==5||n==2){
 let u=n==5?1-s(.47,.68)*Number(!locked):win(.16,.88,.27);if(mate){tx=mix(tx,(x+mate.x[0])*.5,u);ty=mix(ty,593,u)}}
 if(i==1&&n==1&&v==0){tx=420;ty=866}
 if(!o.mod&&(n==2||n==5)){
 let u=n==2?win(.16,.88,.27):locked?1:1-s(.47,.68)
 let cx=n==2?653:591,cy=n==2?573:551
 tx=mix(tx,cx+(cx-x)*.59,u);ty=mix(ty,cy+(cy-y)*.59,u)}
 a.tip=[tx,ty]
 if(!disabled){
 if(o.mod){
 let d=hypot(tx-x,ty-y),h=min(1,179/max(d,1));tx=mix(x,tx,h);ty=mix(y,ty,h);a.tip=[tx,ty]
 glow(x,y+24,28,'#070d1c',.98,8);silhouette(key,x,y+24,tx,ty,37,.82)
 if(!prank&&o.light){let m=i?16:-16;glow(x+m,y+9,57,'#87f2ac',.46,40);item('lamp',x+m,y+8,23,.07)}
 }else silhouette(key,x,y,tx,ty,34,.91)
 if(!prank&&o.light)alpha(.47,()=>{beam(x,y+12,177,ang+(is(5,0)?.54*s(.21,.59):0),.32);light(x,y+13,76,'#44e376',.52)})
 }
 if(locked){
 let a=o.mod?.97:n==5?1/1.59:.79
 let dx=mix(x,tx,a),dy=mix(y,ty,a)
 if(n!=5||v!=4||!i)iron('held'+name,dx,dy,49,-.22)}
 if(prank&&!i)item('shutter',x-11,y+10,29)
 let fall=disabled?s(.523,.736)*(1-s(.87,1)):0
 actor(name,fall>.25?'bentDun':key,x+fall*8,y+18*fall,83,fall*1.1+(attack?.14*sin(T*4):0),walk)
 if(attack){
 if(!i){flame(x+25,y-15,31);spark(x+22,y-15,55,14)}
 else img('knife',x+31,y-13,17,65,-.43+.22*sin(T*5))}
 }
}
function lookout(){
 const N=o.now;let n=N&&!o.go?0:no(),released=n==9&&[1,2,3,5,6].includes(v)&&p>.54||!!N?.shut&&!busy(9)
 let loc=pin('lamp'),up=pin('post')
 let d=is(5,0)?s(.3,.68):is(5,6)?.5*sin(p*span*7)*win(.12,.9,.2):0
 for(let [x,y,a,z] of [[...loc,-1.47+.96*d,0],[...up,1.26,1]]){
 if(o.mod){cast('plank',x+3,y+24,14,53,0,.74);img('plank',x,y+19,11,43)}item('lamp',x,y,o.mod?56:73,0)
 if(z&&released&&(N?.shut&&!busy(9)||[1,6].includes(v))){img('shutter',x,y+6,30,30);continue}
 alpha(.69,()=>{beam(x,y,224,a,.42);light(x,y,86,'#55fc73',.39)})
 }
 if(n==9){
 frame.managed=true
 let [x,y]=[801,396],fall=v==5?s(.52,.75):0
 let target=min(party.length||1,3)-1
 if(party.length&&(!released||v==3))silhouette(HERO[party[target]]?party[target]:party[target]?'bootPrint':'cossack',x,y,879,488,39,.88)
 if(party.length>1&&v==2&&p>.12)silhouette(target&&HERO[party[0]]?party[0]:'shield',698,565,758+177*s(.18,.51),501,87,.9)
 if(v===6)for(let j=0;j<5;j++){let t=s(.16+.02*j,.77);alpha(win(.16,.76),()=>img('leaf',544+396*t,302+j*24+26*sin(t*6+j),34,24,j+t*7))}
 if(v!==0||p>.175){
 let lifted=v==3?s(.47,.67):0,miss=v==4?s(.41,.545):0,drop=v?1:s(.17,.24)
 if(lifted<1)iron('snag',879+39*lifted,477-74*lifted-81*(1-drop),46,-.1+.36*lifted)
 if([3,4].includes(v))alpha(win(.11,.74),()=>{let reach=s(.12,.43);item('knife',916+59*(1-reach)+27*miss,491-77*lifted+35*miss,94,-1.23-.43*miss)})
 if(v==0||v==4)burst(879,484,(p-(v?.43:.24))*7,'#ffd966',61)}
 guest(target,x+46*fall,y-34*fall,62,1.38*fall)
 for(let i=0;i<target;i++)guest(i,698+91*i,565,62)
 if(v==2&&!target)actor('friend','shield',698,565,72)
 frame.pinned=released||v===0&&p<.21?[]:[target]
 }
}
function gong(x,y,sz,large=false){
 let n=no(),al=n==7&&v<3&&o.guards>0,hit=al?s(.08,.26):0,age=p-.26,N=n!=6&&!al?o.now:null
 let lifted=n==6||N?.raised?1:al?1-hit:0,drop=v==6&&n==6?s(.39,.55):0
 let catches=n==6&&[3,4,5].includes(v),t=n==6?s(.1,.45):1,rise=lifted*t
 let angle=al?-.08*hit:n==6?-.28*s(.47,.67)*([1,3,4,5].includes(v)?1:0):0
 let ring=al&&age>=0?sin(145*age)*Math.exp(-age*8):0
 pose(x,y,()=>{
 let cy=60+ring*8
 item('basin',0,cy,316,ring*.048)
 let ox=-90+64*t-(N?.muted?74:0),oy=-262-104*rise+84*hit
 if(n==6&&v==1)item('feather',9,30,241,-.49)
 if(n==6&&v==2&&p>.37)oy+=17
 if(n==6&&v==1)oy+=s(.5,.71)*153
 if(catches){
 item('twig',243,-81,224,.29)
 let a=s(.35,.63),b=v==5?s(.7,.82):0
 ox+=45*a;oy+=99*a+130*b
 let rx=233+12*b,ry=-134+226*(1-a)+175*b
 img('handle',rx,ry,63)
 thread(ox,oy,rx,ry,54,4,true)
 }
 if(n==6&&p>.31&&(v!=6||p<.52)||al&&p<.26){
 thread(ox,oy,-181,-65+216*t,37-32*t,4,true)
 if(large&&v==6){
 alpha(1-drop,()=>thread(-181,151,-383,169,-8,4,true))
 if(drop>0){thread(-181,151,-243,153-97*drop,14,4,true);thread(-400,182,-302,140+69*drop,14,4,true)}
 }}
 if(v!=4||n!=6||p<.88){
 pose(ox,oy,()=>{cast('mortar',10,119,large?147:156,286,PI,.63);img('mortar',0,109,large?147:156,286,PI)},angle+(N?.muted?.42:0)+.025*sin(T*4))
 if(n==6&&[2,3].includes(v)){
 let reach=v==2?s(.12,.43):win(.07,.59,.22)
 alpha(reach,()=>img('grasp',ox+153+86*(1-reach),oy+73+(v==3?103:0),375,245,.02))}
 }
 if(al&&age>=0){reply(ox+17,oy+218,age/.41,214);burst(ox+17,oy+218,age/.21,'#ffd978',104)}
 },0,sz/320)
}
function slopeField(){
 const N=o.now;let n=N&&!o.go?1:no()
 let [ox,oy]=spot('old')
 frame.hasIron=N&&!busy(1)?!N.oldout:n!=1||v==0&&p>.24||v==1&&p<.53
 if(frame.hasIron){pin('old');iron('old',ox,oy,49,-.18)}
 let [mx,my]=pin('mush'),[rx,ry]=pin('roost')
 actor('mush','mush',mx,my+7,105)
 silhouette('chest',mx+85,my+21,mx+147,my+99,55,.74);item('chest',mx+85,my+21,84);iron('goods',mx+137,my+87,38)
 if(N&&!(busy(3)&&v==2)?!N.spare:!is(3,2)||p<.65)iron('rack',mx+55,my-46,40,.21)
 cast('plank',rx+4,ry+10,68,10,1.52,.62);img('plank',rx,ry+6,63,10,1.52)
 frame.rooster=N&&!(busy(3)&&v==4)?!N.roostout:!is(3,4)||p<.61;if(frame.rooster)item('cock',rx,ry-18,lengths.cock,.15*sin(T*2.2))
 let [cx,cy]=pin('crow'),away=N&&!busy(4,12)?0:n==4&&v!=2?1:is(12,5)?2:0

 let u=away?s(.12,.47):0
 if(N&&!N.crow&&!busy(4,12))delete frame.pins.crow;else if(away!=1||u<1)actor('crow',u>0&&u<1?'flight':'crow',cx+(away==2?-379:185)*u,cy+(away==2?-239:218)*u,83+20*sin(u*PI),u?-.26:0,0,.5)
 if(away&&u>0||is(4,2)&&p>.56)delete frame.pins.crow
 if(is(4,0)&&p<.34)alpha(win(.016,.338),()=>{
 let z=s(.098,.196)
 for(let b of [-1,1])pose(cx-53+b*z*19,cy+68+21*z*z,()=>crop('whistle',b*12,0,24,46,b<0?0:.5,0,.5,1),b*z)
 burst(cx-53,cy+74,(p-.122)*7,'#ffecaa',49)})
 lookout()
 if(N||n<10&&!(is(6,6)||is(7,6)))watchmen()
 if(n==8&&p<.52)for(let a of frame.guards)if(!a.locked){let [x,y]=a.x;beam(x,y,326,Math.atan2(774-y,787-x)+.52*(1-s(.09,.3)),.19);reply(x,y-38,(p-.26)*5,116)}
 if(n==8&&v){frame.managed=true;let cnt=v==1?1:v==2?max(2,party.length):max(1,party.length);for(let i=0;i<cnt;i++)guest(i,716+98*i,721-52*s(.21,.56),68,0,sin(PI*s(.21,.56)))}
 gong(...pin('basin'),68)
 if(n==6&&p>.31&&(v!=6||p<.52)){let [x,y]=pin('thread');thread(885,619,x,y,8,3,true)}
 if(n==5&&v>=2&&v!=6&&active&&!large()){
 let miss=v>=5,a=s(.23,.48),drop=s(.48,.72)
 if((p<.48||miss&&p<.72)&&p>.16)alpha(win(.16,miss?.72:.51),()=>iron('moving',591+(miss?126:0)+217*(1-a),551-218*(1-a)+(miss?81*drop:0),48,-.22+5*drop))
 burst(591+(miss?126:0),551,(p-.48)*6,'#ffe899',65)}
 let [dx,dy]=pin('devil'),[bx,by]=pin('braid')
 let coward=is(11,4)?s(.56,.82):0,attack=n==11&&[1,3,5,6,7].includes(v)&&p>.53||n==12&&[2,3].includes(v)&&p>.55
 let undo=n==12&&v<2?s(.34,.75):0
 let decoy=n==3&&[3,4].includes(v)||n==11&&[4,5].includes(v)

 if(N&&!N.devil&&!busy(11))delete frame.pins.devil;else if(coward<1)actor('devil','devil',dx+179*coward+(is(11,2)?85*win(.35,1,.25):0),dy-74*sin(coward*PI),119-57*coward,.07*sin(3*T)+coward*.8)
 else delete frame.pins.devil
 if(enabled('Fire')){flame(1090,241,67);spark(1090,241,104,18)}
 if(decoy){let t=n==3?.47:win(.09,.95,.18);cast('cock',1132,83,189*t,244*t,.1*sin(T*3),.9);if(n==11&&v==5)cast('grasp',1223,146,181,129,-.3,.96)}
 if(N&&!N.braid&&!busy(12))delete frame.pins.braid;else if(undo<1)item('braid',bx,by,69*(1-.37*undo),.24)
 else delete frame.pins.braid
 let count=attack?(v==7||n==12&&v==3||n==11&&v!=6&&party.length>1?2:1):2
 if(N?N.braid&&!N.devil||busy(10,11,12):n>=10)for(let i=0;i<count;i++){
 let tug=n==10?sin(s(.08,.83)*PI)*(v?196:66):0
 let pull=n==11&&v==2?s(.22+.22*i,.49+.22*i):1
 let x=1005+i*156,y=78+tug*(1-i*.61)+6*sin(T*3+i)
 if(attack){x=988+i*112;y=319}
 alpha((1-undo)*pull,()=>{
 thread(bx,by,x,y,13+sin(7*T+i)*7,3,true)
 if(attack){fog(x,y,117,129,T);actor('shade'+i,'teeth',x,y,99,.13*sin(T*9));light(x,y+21,24,'#9bdbff',.47)}
 else {cast('teeth',x,y,77,104,.14,1);img('teeth',x,y,58,87,.09)}})}
 if(is(11,0)||is(11,2)||n==12&&[0,1,4,5,6].includes(v)){frame.managed=true
 for(let i=0;i<max(1,party.length);i++){let t=s(.09+i*.084,.74+i*.09);let [x,y]=route([[744+75*i,351],[754+i*65,252],[744+i*63,149]],t);guest(i,x,y,62,0,sin(t*PI))}}
 if(attack){
 frame.managed=true
 let cnt=v==7||n==12&&v==3?max(2,party.length):v==6||n==12?1:max(1,party.length)
 for(let i=0;i<cnt;i++)guest(i,932+94*i,527+13*sin(i*3)-43*s(.56,.82),69,.08*sin(T+i),0)
 }
 if(n==12&&v==6&&p>.75)exit('exit')
 frame.state={away,alarm:n==7&&v<3&&o.guards>0&&p>.26,attack,undo}
}
function stake(){
 let demo=no()==1,drop=v==0,lift=demo?v==1:v==3,miss=!demo&&v==4
 insert(.01,demo&&drop?.601:.87,()=>{
 let dark=demo&&drop?s(.40,.54):demo||![1,5,6].includes(v)?0:s(.37,.54)
 close('shale',784,526,997)
 let slip=demo&&drop?s(.424,.576):!demo&&[1,2,3,5,6].includes(v)?s(.57,.823):0
 let toeX=651+104*slip,toeY=419-88*slip
 let self='bootPrint'
 if(demo&&v==0||!demo){silhouette(self,531,584,1015,777,186,.9*(1-dark)*(1-slip));cast(self,810,687,439,229,.352,.55*(1-dark)*(1-slip))}
 item(self,toeX,toeY,429,-.04-.37*slip,1.3)
 if(!demo&&v==5)reply(711,526,(p-.45)*4)
 if(!demo&&(v==1||v==6)||demo&&drop){
 let u=demo?s(.323,.429):s(.252,.469)
 item('lamp',451,391,178)
 light(439,410,146,'#5ee889',.52*(1-u))
 pose(413,418,()=>img('shutter',42*u,0,84*u,85),.045)
 }
 let t=drop?s(.14,.24):1,u=lift?s(.44,.67):0,h=miss?s(.41,.54):0
 let x=898+u*100,y=703-448*(1-t)-278*u
 light(820,525,423,'#6aec9e',.25*(1-dark))
 glow(787,602,472,'#0e2032',.76*dark)
 if(!demo&&v==2){let g=s(.18,.49);cast('shield',1284-366*g,434+205*g,458,659,-.64,.82*g)}
 if(demo&&v==2){glow(x-48,y+68,24,'#1c130e',1,12);glow(x+36,y+68,24,'#1c130e',1,12);return}
 cast('hook',x+18,y+47,113,147,-.17,.71)
 item('hook',x,y,179,-.17+.28*u,0)
 if(drop)burst(x,y+70,(p-.24)*6)
 if(!demo&&(miss||lift)){
 let a=s(.14,.423)
 img('knife',x+157+(1-a)*176+119*h,y+26+83*h,87,356,-1.23-.43*h)
 if(miss)burst(x+44,y+45,(p-.425)*6)}
 if(demo&&lift)img('grasp',x+184+202*(1-s(.09,.42)),y-24,428,278)
 if(!demo&&v==6)for(let i=0;i<8;i++){let f=s(.13,.75);img('leaf',340+910*f,330+35*i+100*sin(i+6*f),48,35,7*f+i)}
 })
 if(demo&&drop)vision('lanterns',.012,.187,649,1097,421)
}
function beast(){
 let n=no()
 if(n==10)vision('fiend',0,.42)
 insert(n==10?.35:.01,n==12&&v>=2?.58:.93,()=>{
 let loosen=n==12&&v<2?s(.25,.68):0,snap=n==12&&v>=2?sin(PI*s(.295,.51)):0
 let stretch=n==10?sin(s(.41,.9)*PI)*(v?222:91):0
 close('clawLoop',715+snap*61,532+snap*14,804,1,.08*snap)
 let x=1110+stretch*.53,y=631+stretch
 alpha(1-loosen,()=>{
 for(let j=0;j<5;j++)thread(743+snap*61,572+j*3,x,y-83,69-54*snap-20*sin(T*3+j),3.7,true)
 img('teeth',x,y,243,337,.05*sin(T*9))
 light(x,y+81,79,'#a8cdff',.26)})
 if(n==12){
 if(v==0||v==2)item('hook',974-128*s(.12,.32)+219*loosen,443+126*s(.11,.32)+71*snap,173,.83)
 if(!loosen&&v==1)light(745+267*sin(p*10),571,86,'#fff797',.25)
 for(let i=0;i<46;i++){
 let t=cl((loosen-hash(i)*.56)*2.1),a=730+t*(671+i*8),b=595+26*hash(i)-t*239+57*t*sin(i+T*3)
 if(t>0)alpha(1-s(.75,1,t),()=>silk(i%2?'#21140f':'#bd8547',2.8,a,b,a+71,b+67,a+152,b-61,a+248,b+40*sin(T+i)))}
 }})
}
function slopeStory(){
 let n=no()
 if(n==1||n==9)stake()
 if(is(2,1)||n==5)intercept()
 if(n==8&&v>0){
 let q=v==3?'stare':v==4?'shout':'anger'
 vision(q,.238,.662,849)
 if(v!=3)alpha(win(.31,.645),()=>spark(v==4?666:502,v==4?425:329,138,19))}
 if(n==11&&[1,3,5,6,7].includes(v)||n==12&&[2,3].includes(v)){
 vision('bite',.54,.793,724,834,547)
 alpha(win(.545,.798),()=>fog(793,638,432,393,T))}
 if(is(2,1)){
 for(let a of frame.guards){
 if(a.locked)continue
 let [x,y]=a.x
 if(rot){x=W-x;y=H-y}
 let hit=s(.13,.35)
 beam(x,y,367,Math.atan2((rot?320:847)-y,784-x)+.52*(1-hit),.24)
 reply(x,y-38,(p-.26)*5,116)}
 }
 if(n==3){
 if(!v)vision('bargain')
 else insert(0,.92,()=>{
 close('oak')
 if(v<3){
 light(608,424,318,'#47df90',.42);silhouette('chest',607,522,1031,737,324)
 item('chest',615,510,411);item('hook',991,695,116)
 let t=v==2?s(.29,.77):0
 img('plank',962,462,232,57);alpha(1-t*t,()=>item('hook',975+161*t,385-216*t,125,.31*t))
 }else{
 let t=v==4?s(.32,.68):0
 item('crag',872,462,708)
 cast('cock',923,501,362*(1-t),537*(1-t),sin(T*2)*.11,.88)
 line('#231611',14,558,678,558,828)
 alpha(1-t*t,()=>item('cock',554-126*t,623-377*t,298,sin(T*2)*.12))}})}
 if(n==4)insert(0,.425,()=>{
 close('ravine')
 let t=v==2?0:s(.12,.4)
 if(t>0)raven(684+t*235,320+551*t*t,483-184*t,.62*t)
 else item('crow',687,343,236,.2*s(.1,.34))
 if(!v&&p<.239){
 let d=s(.111,.219)
 alpha(1-d*d,()=>pose(574,713,()=>{
 for(let b of [-1,1])pose(b*39*d,86*d*d,()=>crop('whistle',b*77,0,154,289,b<0?0:.5,0,.5,1),b*d)
 burst(0,0,(p-.124)*9)
 },-.31))}})
 if(n==5&&v>=2&&p<.137){
 let miss=v>=5,x=rot?980:588,y=rot?527:593
 if(p<.48||miss&&p<.78)item('hook',x+(miss?126:0)+217*(1-s(.26,.48)),y-273*(1-s(.26,.48))+(miss?81*s(.48,.62):0),51,-.22+5*s(.48,.72))
 burst(x+(miss?126:0),y,(p-.48)*6)}
 if(n==6||n==7&&v<3){
 insert(.01,n==7?.46:is(6,2)?.61:.89,()=>{close('oak');gong(773,617,407,true)})
 if(is(6,2))vision('hold',.56,.95)}
 if(n==10||n==12&&v<4)beast()
 if(n==11){
 if(v==1){vision('crack',0,.51);burst(772,688,(p-.28)*7)}
 if(v==2||v==3)insert(0,v==2?.39:.54,()=>{close('fiend');item('charm',1010,848-157*s(.05,.29),213,.41)})
 if(v==4||v==5)insert(0,.62,()=>{
 item('crag',816,532,867)
 let t=s(.08,.51);cast('cock',820,503,295+231*t,323+386*t,.08*sin(T*3),.92)
 if(v==5)cast('grasp',984,804,483,278,-.32,.94)})
 if(v==4)vision('panic',.55,.91,756)}
}
function intercept(){
 let lamp=v<2&&no()==5,miss=v>=5&&no()==5,both=v==4||no()==2
 insert(.09,.828,()=>{
 close('shale',764,526,946)
 let t=s(.225,.494),walk=s(.14,.81),land=s(.364,.48)
 let turn=is(5,0)?s(.21,.47):is(5,1)?.13*sin(s(.21,.47)*PI):0
 if(lamp){item('lamp',764,282,174,-.36+turn);beam(764,302,550,2.13-turn,.3);light(764,275,116,'#5bea94',.43)}
 for(let i=0;i<2;i++){
 let k=i?'dun':'paraYoung',mag=i?-1:1,held=frame.guards[i].locked
 let x=784-mag*174,y=483+38*(held?t:walk),locked=held?12*sin(PI*s(.48,.613)):0
 if(no()==2){x+=mag*(walk-.5)*158;y+=mag*47}
 let rx=784+mag*(both?58:i==0&&v==2||i==1&&v==3||v==6&&i==0?4:205)+turn*144
 let ry=762
 if(!held)rx+=148*mag*(walk-.5)
 silhouette(k,x,y,rx,ry,91,.87)
 if(!lamp){light(x+8,y,161,'#58f199',.36);beam(x,y,245,1.52-.31*mag,.31)}
 item(k,x+locked,y,224,mag*.045*sin(T*3)-locked*.011,1.17)
 }
 if(lamp||no()==2)return
 if(v==6)item('hook',777,732,92,-.13)
 let x=miss?554:784,y=732
 if(both)y-=78
 if(!miss||p<.712){
 let fall=miss?s(.48,.719):0
 item('hook',x+116*(1-land)-123*fall,y-345*(1-land)-93*sin(PI*fall)+78*fall*fall,121,-.18+4.4*fall,1)
 burst(x,y+36,(p-.48)*6)}
 })
}

'use strict'
function bladeParts(x,y,w,bend){
 function steel(shadow){
 pose(x+(shadow?6:0),y+(shadow?11:0),()=>{
 for(let side of [-1,1]){
 let from=side<0?0:.46,h=side<0?.464:.54
 pose(0,0,()=>{
 let im=shadow?shape('knife'):tex('knife')
 c.drawImage(im,0,from*im.height,im.width,h*im.height,-54,side<0?-h*728:0,108,h*728)
 },side*bend*.47)}
 },1.26,w/728)}
 alpha(.67,()=>steel(true));steel(false)
}
function courtField(){
 let N=o.now,n=N&&!o.go?3:no(),[wx,wy]=pin('well'),[gx,gy]=pin('gate'),[tx,ty]=pin('bench')
 for(let [n,x,y] of [['West',606,155],['East',982,179]]){
 if(enabled(n)){light(x,y,44,'#ffd85a',.43+.06*sin(T*8+x));spark(x,y,59,5)}
 else glow(x,y,50,'#182439',.76)}
 for(let [x,y,w,r] of [[91,1100,76,1.1],[291,1113,91,-.7],[1120,1117,68,.4],[1436,1114,81,1.5]])drift('leaf',x,y,w,r)
 fog(312,702,412,276,T)

 let op=N&&!busy(1,3,4)?0:n==1?s(.0314,.1945)*(1-s(.4642,.6147)):is(3,3)?s(.36,.58)*(1-s(.86,.985)):n==4?win(.192,.438,.08):0
 if(N?.gate>op)op=N.gate
 gates('gate',gx+1,gy+49,149,57,op)
 posts()
 let yaw=N&&!busy(4)?(N.yav?1:0):n==4?s(.26,.41):n>4?1:0
 let after=n==6,hand=n==6&&v==0,far=n==6&&v==2
 let u=n==1?s(0,.69):n==2?s(.11,.83):after?s(far?.26:.16,hand?.93:.993):1
 let [x,y]=N&&!busy(1,2,6)?spot(N.fed||'fed2'):n==1?route([[506,1130],[506,980],[506,862],'fed1'],u):n==2?route(['fed1',[702,559],'fed2'],u):spot('fed2')
 let [kx,ky]=spot('cat'),run=after?s(.16,.91):0
 if(after){
 ;[kx,ky]=route(['cat',[968,354],[1137,410],'bridge',[1404,293],'exit'],run)
 ;[x,y]=route(['fed2',[918,443],[1089,494],[1218,474],[1311,292],[1307,157]],u)
 if(v==1){[x,y]=route(['fed2',[897,396],[1055,429],[1213,412],'bridge',[1345,333]],u)}
 if(v==2){[x,y]=route(['fed2',[946,382],[1103,415],'bridge',[1395,327]],u)}
 if(hand){
 let release=s(.826,.966)
 x=mix(kx-109,x,release);y=mix(ky+11,y,release)
 alpha(1-release,()=>{glow(x+55,y+9,24,'#1f1220',.77,14)
 img('grasp',x+55,y+3,57,38,.22)})}
 if(p>.73)exit('exit')
 }
 let leave=0
 let startled=is(5,3)?s(.26,.69):0
 if((!after||u<.994)&&(n!=1||p>.01)){
 frame.pins[N&&!busy(1,2,6)?N.fed||'fed2':n==1||n==2&&u<.55?'fed1':'fed2']=[x,y]
 actor('fed',n==1&&u<.89?'bare':'looseFed',x-56*startled,y+32*startled,134,leave?1.5:-.08,after||n<3?sin(PI*u):0,leave?0:.92)
 }
 if(!after||run<.998){
 frame.pins.cat=[kx,ky]
 actor('kat',N&&!busy(3)?(N.free?'kat':'stepKat'):n<3||n==3&&p<.42||is(3,4)||n==4&&v!=3?'stepKat':'kat',kx,ky,139,is(5,1)&&p>.77?.24:.02,sin(run*PI),is(5,1)&&p>.77?0:1)
 if((o.go||!N)&&n==3&&v<4){
 let u=v==3?1:s(.422,.61)
 if(u>0)bladeParts(kx,ky+42,87,u)
 if(v==2&&p>.42&&p<.69)thread(kx,ky+42,mix(kx,tx,s(.42,.69)),mix(ky+42,ty,s(.42,.69)),17,3.8)
 }else if(is(4,3))bladeParts(kx,ky+47,82,1)
 if(n==4){
 let lift=s(.03,.16)-s(.63,.87)
 if(v==1)img('cloth',kx-27,ky+19,60,54,.36)
 thread(kx-22,ky+21,kx+32,ky-12*lift,6+15*(1-lift),4)
 if(p>.16&&p<.4)glow(x,y+21,28,'#6f131b',.46*win(.16,.4))}
 if(n==5&&v==1&&p>.48){img('cloth',kx,ky+24,69,67,.29);item('cord',kx,ky+18,60,.06)}
 }
 if((o.go||!N)&&n==3&&v>=2&&v<4){
 let z=v==2?0:s(.22,.91),[a,b]=route([[tx,ty],[744,811],'gate',[540,1099]],z)
 if(v==2&&p>=.69||v==3)alpha(1-s(.86,.95,z),()=>thread(kx,ky+14,a,b,win(.4,.96)*28,4))
 if(z<1)item('sabre',a,b,146,.49+.053*sin(T*32))}
 if(n==4&&v==3){item('sabre',tx,ty,138,1.43+.06*sin(T*23));item('belt',tx,ty,106,1.64)}
 if(yaw>0){
 let [a,b]=route([[506,1130],[506,862],[613,771],[670,618],'yav'],yaw);frame.pins.yav=[a,b]
 actor('yav','yav',a,b,138,0,sin(PI*yaw))
 let h=N&&!busy(4)?1:n==4?s(.393,.45):1
 if(h){let X=mix(a-32,wx,h),Y=mix(b+32,wy,h);alpha(N&&!busy(4)?1:s(.36,.382),()=>{item('bucket',X,Y,77);img('bowl',X+18,Y+14,21,67,-.51);light(X,Y,58,'#b9edff',.32)})}}
 if(n==4&&p>.445&&p<.9&&!large())alpha(win(.445,.9),()=>cut(wx,wy,28,28,()=>img(p<.59?'prophecy':'bound',wx,wy,64,61,.19*sin(T))))
 if(n==5&&[1,2,5].includes(v)&&p>.86)exit('end')
 frame.state={yaw,leave,run,op,bucket:n>4||n==4&&p>.393}
}
function waterGlass(){
 insert(.395,.916,()=>{
 let u=s(.392,.462),turn=s(.406,.514),stone=s(.578,.654),slack=s(.764,.874)
 close('oak',784,543,1044)
 item('bucket',807,558,829)
 cut(771,560,311,310,()=>{
 glow(759,574,376,'#122333',.82)
 alpha(turn,()=>{
 img('prophecy',766,557+2*sin(3*T),622,653,-.52+turn*.69+.38*s(.51,.644))
 alpha(stone,()=>{
 c.fillStyle='#162435';c.fillRect(408,192,721,725)
 let pts=[];for(let i=0;i<=200;i++){
 let a=i*PI/100,r=277+4*sin(29*a)-max(0,51-abs(i-83)*8)-max(0,63-abs(i-168)*8)
 pts.push([764+r*cos(a),558+r*sin(a)])}
 c.save();c.beginPath();for(let point of pts)c.lineTo(...point);c.closePath();c.clip()
 c.fillStyle='#4a463d';c.fillRect(430,233,657,670)
 img('bound',764,557,711,643,-.06)
 alpha(slack,()=>{glow(837,450,125,'#153346',.46);thread(744,410,877,545,-58*slack,13)})
 c.restore()
 stroke('#c0caaf87',3)
 })})
 alpha(.26+.08*sin(4*T),()=>img('caustic',762,539,706,656,.26*T))
 light(615,427,195,'#93d5ea',.23)
 for(let j=0;j<4;j++){
 let t=cl((p-.414)*9-j*.146)
 alpha(.74*(1-t),()=>circle(753,605,357*t,'#c9e8ed',4-2*t))}
 })
 let x=963-231*u+129*turn,y=272+317*u-91*turn
 alpha(1-s(.465,.541),()=>pose(x,y,()=>{
 cast('bowl',17,119,99,388,0,.49)
 img('bowl',0,132,103,407)
 light(-20,-14,40,'#b6f6ff',.6)
 },-.91-.36*turn,1-.42*turn,1))
 })
}
function courtStory(){
 let n=no()
 if(n==1){vision('steps',.156,.35);vision('offer',.57,1)}
 if(n==2){vision(v?'katAir':'admit',0,.69);vision('steps',.64,.975,792)}
 if(n==3){
 if(v==4){vision('steps');return}
 if(v==3){vision('ringGrip',0,.24,746);return}
 vision(v?'wrap':'ringGrip',0,.42)
 insert(.348,.91,()=>{
 close('oak')
 let t=s(.411,.598),to=v==2?s(.465,.76):0
 let x=791-94*to,y=527
 let approach=s(.35,.422),lift=116*(1-approach)
 let angle=1.26+.47*t,ax=x-194*sin(angle),ay=y+194*cos(angle)
 let X=ax-130-lift,Y=ay+28+lift
 img('cloth',481,712,172,212,-.17)
 let edgeX=1102+6*sin(37*T)*to
 let tx=mix(x,edgeX+23,to),ty=mix(y,432,to)
 thread(499,662,tx,ty,36-92*sin(t*PI),7)
 bladeParts(x,y,568,t)
 pose(X,Y,()=>{cast('grasp',6,11,338,217,.07,.58);img('grasp',0,0,338,217,.07)},0,-1,1)
 if(to<.5)thread(x-18,y+3,x+25,y-3,10,5)
 frame.contact={x,y,tx,ty,ax,ay}
 burst(x,y,(p-.422)*5)
 if(v==2){let X=edgeX;cast('sabre',X+9,565,124,676,.19);img('sabre',X,553,124,676,.19)}

 if(v==2)alpha(s(.955,1,to),()=>img('cord',edgeX+23,433,87,56,.19))
 })
 }
 if(n==4){
 if(v==3)vision('bar',0,.106,938,784+2.6*sin(T*34))
 if(v==2)insert(0,.094,()=>{close('oak');img('sabre',816+380*s(.01,.08),535,125,578,1.33)})
 if(v==1)vision('wrapped',0,.114)
 vision('wrist',v?.069:0,.197)
 vision('choke',.152,.289)
 vision('yavScene',.264,.396)
 waterGlass();vision('fedEase',.85,1,833)}
 if(n==5){
 if(!v){vision('bent',.04,.91,787);return}
 if(v==4||v==5)vision('halt',.01,.36)
 vision(['','boundKat','bond','waver','stopped','farewell'][v],v>=4?.29:0,v==3?.62:v==2?.802:1);if(v==3)vision('halt',.55,1)
 if(v==2){let t=s(.13,.74)*7;alpha(win(.05,.81),()=>{let x=884,y=495;for(let i=0;i<7;i++)if(t>i&&t-i<1)light(x,y,87,'#e69866',.31*sin((t-i)*PI))});vision('collar',.746,1)}}
 if(n==6&&v==0)vision('joined',.02,.37)
}
function part(){let len=DAWN[id],t=p*len,i=min(floor(t),len-1);return {i,f:t-i,t,len}}
function dawnField(){
 let {i,f,t,len}=part(),open=id=='fin3'?1-s(2.74,2.96,t):id=='fin7'||id=='fin9'||id=='fin10'?0:id=='fin1'?s(.99,1.66,t):1
 for(let x of [251,1271]){
 light(x,97,244,'#ffc876',.54+.05*sin(T))
 beam(x,93,322,1.19,.25,'#ffec9d')}
 fog(1020,422,1005,484,T*.7)
 for(let j=0;j<51;j++){
 let a=sin(T*1.1+27*hash(j+27))
 light(hash(j)*1510,187+912*hash(j+721),8,'#fff9d6',.81*a**9)}
 if(frame.cast=!!o.cast?.(c))return
 pose(459,393,()=>img('gate',109,0,221,92),1.32*open)
 if(!spoilers)return
 let is=key=>id=='fin'+key,U=(a,b)=>s(a,b,t),step=U(.043,.863),inside=is(1)?U(4.09,4.85):is('6b')?U(3.21,3.98):is('6a')?U(4.47,5.63):0
 let cat=is(1)||is(4)||is(5)||is('6a')&&i>0||is('6b')&&i>0||is(8)
 let fed=is(1)&&i>0||is(2)&&i>0||is(3)||is('6a')&&i>0||is('6b')&&i>0||is(7)&&i<2
 let mam=is('6a')&&i>=2
 frame.state={i,open,cat,fed,mam}
 if(id=='missing'){item('plank',730,657,545);for(let x of [529,669,839])item('cup',x,657,68);actor('fed',t>.79?'bootFixed':'fed',824+154*(1-U(.55,.88)),527,120);return}
 let rush=is(7)||is(10),stop=is(5)||is(10)&&i>=5
 let dog=is(1)?[822,706]:is(4)?[832,769]:is(5)?[659,642]:is('6a')?[793,745]:is(8)?[751,690]:[1011,523]
 let [dx,dy]=route([[602,348],[575,508],[679,632],dog],step)
 if(is(3)){[dx,dy]=route([[743,340],[752,479],[830,584],dog],step)}
 if(is(1)){dx+=57*inside;dy+=99*U(4.01,4.33)}
 if(rush){[dx,dy]=route([[602,414],[641,583],[811,648],[984,554],[1118,335],[1187,114]],step)}
 if((!o.mod||!is(9)||i<1)&&(!rush||step<1||is(10)&&i>=5))actor('ser',step<.88?'ser':stop?'curled':is(1)?'ser':'sit',is(10)&&i>=5?823:dx,is(10)&&i>=5?661:dy,step>.88&&stop?155:118,.1*sin(T*2.35)+(step<.86?-.38:0),sin(PI*step))
 if(fed){
 let finish=is(3)?U(2.59,2.86):is(1)?0:inside
 if(finish<.999)actor('fed',is(1)?'oneFed':'fed',mix(is('6a')?652:is(1)?501:598,is('6b')?505:551,finish),mix(is('6a')?749:481,217,finish),155,-.06,sin(PI*finish))}
 if(cat&&inside<.994){
 let [x,y]=route([is(8)?[630,725]:is('6b')?[738,537]:[947,731],[773,652],[623,534],[645,253]],inside)
 if(o.mod&&is(4)){x=mix(x,863,U(.97,1.46));y=mix(y,711,U(.97,1.46))}
 if(o.mod&&is('6b')){x=mix(x,612,U(2.82,3.16));y=mix(y,471,U(2.82,3.16))}
 actor('kat',is(4)&&t>=1.25?'stepKat':'kat',x,y,149,is('6b')?.58*U(1,1.55):0,sin(PI*inside))}
 if(mam){
 let j=U(2,2.78),k=U(4.33,5.91)
 actor('mom','mom',647-159*j+64*k,1047-401*j-210*k,158,.08,sin(PI*j)+sin(PI*k))}
 if(is(2)&&t>3){let r=s(3.14,3.64,t);item('necklace',540-58*r,481-76*r,88,-.18)}
 if(is(8)&&i==3)for(let j=0;j<87;j++)light(hash(1011+j)*W,((T*79+hash(777+j)*H)%H),8,'#ecffff',.83)
}
function dawnStory(){
 if(!spoilers)return
 let {i,f,t,len}=part(),A=(k,a,b,w=933)=>vision(k,a/len,b/len,w,784,535,.155/len)
 let band=(a,b,fn)=>insert(a/len,b/len,fn,.121/len)
 function tap(z,response=false,mill=false){
 band(z+(id=='fin4'?.13:0),z+1,()=>{
 close(mill?'millDoor':'door')
 let x=mill?840:888,y=mill?484:453
 if(o.knock)for(let b of [.237,.3348])reply((mill?834:id=='fin3'?716:976)-25,mill?467:449,(t-z-b)*2.7/.54,117)
 else alpha(win(.06,.68,.127,f),()=>clicks(x,y,[(z+.237)/len,(z+.3348)/len],false,.94))
 if(response){
 let r=mill?(f-.5996)*4.65:(f-.5996)*5.4;reply(mill?826:1206,mill?424:246,r,mill?148:104);if(!mill)light(1212,262,96,'#ffdc9a',.3*win(.5996,.98,.08,f))
}
 })
 if(t>=z&&t<z+1)o.knock?.(c,id+'.'+z,(t-z)*2700)}
 switch(id){
 case 'fin1':
 A('reach',.48,1,847);A('admitDawn',2,3.02);A('over',3.28,4.04)
 break
 case 'fin2':
 A('waitDog',.54,1);A('neck',1,3)
 band(3,4,()=>{
 close('door')
 let u=s(.09,.58,f),x=576-104*u,y=695-223*u
 line('#322423',11,472,297,472,337)
 img('necklace',x,y,198,339,.04*sin((f-.52)*24)*(1-f))
 alpha(1-s(.62,.95,f),()=>img('grasp',x+211+321*s(.62,.92,f),y-149,435,285))
 light(x,y+128,58,'#ffce87',.62)})
 break
 case 'fin3':
 A('waitDog',.52,1);A('stillFed',1,2);tap(2)
 insert(2.735/len,3.4/len,()=>{let u=s(.74,.96,f);close('door');leaf(784,544,920,u)},.0005)
 break
 case 'fin4':A('reach',.51,1);A('hug',1,3);A('friends',3,3.22);tap(3);break
 case 'fin5':A('looseHands',1,1.55);A('apron',1.45,3);A('door',3,4);break
 case 'fin6a':
 A('carry',1,1.56,807);A('towel',1.415,2);A('motherGate',2.72,4);A('lookBack',4,4.81)
 break
 case 'fin6b':
 A('waitDog',.52,1);A('lookBack',1,3);A('arm',3,3.79)
 break
 case 'fin7':
 A('stillFed',.85,2);A('evening',2,3)
 alpha(win(2.32,2.98,.11,t),()=>{reply(1045,484,(t-2.67)*3.47,73);light(1032,474,86,'#ffbb6c',.41)})
 break
 case 'fin8':A('stopDog',.52,1);tap(1,true);A('stopDog',2,3);band(3,4,()=>close('door'));break
 case 'fin9':A('waitDog',.52,1);tap(1,true,true);A('millDoor',2,4);break
 case 'fin10':
 band(.12,1,()=>{
 close('knotFed',784,545+1.6*sin(T*19))
 let a=s(.35,.91,t)
 for(let j=0;j<8;j++){
 let x=725+sin(T*27+j*.1)*3+j*2
 silk(j%2?'#392313':'#967343',2.3,x,625+a*74,x+12,686,x-22+83*a,695+58*a,730+18*sin(T*4+j*.58),784+97*a)}})
 A('smile',1,3);A('turnedBack',3,4.47);A('millDoor',4.42,5);A('feet',5,6)
 break
 case 'missing':
 A('toast',0,.39)
 band(.319,1,()=>{
 close('oak')
 item('cup',730,515,326,.046)
 let full=s(.395,.65),u=win(.323,.829,.16),x=931+293*(1-u),y=227+35*u
 alpha(u,()=>{let lipX=x-158,lipY=y+13
 if(p<.672&&p>.42)for(let [n,color] of [[12,'#632e11'],[8,'#c27b1d'],[3,'#ffde87']])silk(color,n,lipX,lipY,lipX-4,lipY+27,lipX-53,lipY+63,736,401)
 img('pitcher',x,y,324,268,-.82*u)})
 alpha(full,()=>{glow(702,402,122,'#d58a26',.77,29);light(722,395,31,'#ffeda1',.73,6)})
 light(701,391,86,'#ffbd50',.33)})
 break
 }
}
function lastPlate(){
 // A steady tableau at the final line. No beat, dialogue or arrival is retriggered.
 let k={fin1:'over',fin2:'door',fin3:'door',fin4:'hug',fin5:'apron',fin6a:'motherGate',fin6b:'arm',fin7:'evening',fin8:'stopDog',fin9:'millDoor',fin10:'feet',missing:'oak'}[id]
 id=='fin3'?close(k):close(k,784,535,957)
 if(id=='fin2'){line('#322423',11,461,284,461,326);item('necklace',461,493,348,.018)}
 if(id=='fin3')leaf(784,544,920,1)
 if(id=='fin6a')light(567,362,157,'#ffdea7',.18)
 if(id=='fin8')for(let j=0;j<90;j++)light(482+hash(101+j)*606,222+hash(671+j)*611,6,'#ebffff',.69)
 if(id=='missing'){
 item('cup',730,515,326,.046);glow(702,402,122,'#d58a26',.77,29);item('cup',1031,679,184,-.03)}
}

'use strict'
const fields={house:houseField,below:belowField,slope:slopeField,court:courtField,dawn:dawnField}
const stories={house:houseStory,below:belowStory,slope:slopeStory,court:courtStory,dawn:dawnStory}
let beds=[]
function flower(j,shade){
 let i=j+4*shade
 if(beds[i])return beds[i]
 let img=images.blossom,v=document.createElement('canvas');v.width=v.height=174
 let g=v.getContext('2d')
 g.drawImage(img,0,0,174,174)
 g.globalCompositeOperation='source-atop'
 g.fillStyle=['#0e1838c3','#12193770','#ffbf5533'][shade];g.fillRect(0,0,174,174)
 if(j%2){g.fillStyle='#69365731';g.fillRect(0,0,174,174)}
 return beds[i]=v
}
function garden(){
 let t=o.env?T:0
 for(let [x,y,w,lamp] of [[530,245,97,'West'],[607,271,77,'West'],[976,269,116,'East'],[1049,257,88,'East'],[313,426,115,'West'],[568,416,76,'West'],[738,1058,139,'East'],[367,1058,109,'West'],[1143,642,95,'East']]){
  let z=o[lamp]?(y>660?.14:y>338?.44:.93):0,side=x>740?1:-1
  glow(x+side*17,y+20,w*.93,'#0e1526',.91,w*.48)
  alpha(.36+.32*z,()=>c.drawImage(flower(0,0),x-w*.45+side*14,y-w*.22,w,w*.6))
  for(let j=0;j<3;j++){
   let u=x+(j-1)*w*.33,v=y+sin(j*3+x)*w*.08,k=w*(.52+.22*hash(j+x)),d=sin(t*2.1+x*.013+y*.008+j*.53)+.44*sin(t*3.7+j)
   let bend=d*.068
   pose(u,v+18,()=>{
    c.drawImage(images.sedge,-k*.65,-k*.8,k*1.3,k)
    c.drawImage(flower(j,1),-k*.5,-k*.77,k,k)
   },bend-.12)
   pose(u,v+12,()=>{alpha(.41+.57*z,()=>c.drawImage(flower(j,z>.25?2:1),-k*.44,-k*.94,k*.91,k*.91))},bend*1.8+j*.13)
  }
 }
 for(let j=0;j<4;j++){
  let y=156+18*j
  glow(793,y,154,'#21132a',.72,6)
  if(o.West)glow(763,y-5,71,'#ffcc73',.58,3)
  if(o.East)glow(834,y-6,63,'#ffd887',.71,3)
 }
 for(let [x,y] of [[460,452],[1014,689],[506,685]])glow(x,y,158,'#0b1020',.82,36)
 for(let [x,y] of [[391,353],[546,361],[419,377],[454,418],[500,413],[941,606],[1068,606],[950,642],[1035,641]]){
  if(x>720?o.East:o.West)glow(x-5,y-6,12,'#ffdf9f',.78,3)
 }
}
function finishRoom(){
 if(scene=='house'){
 let heat=.22+.047*sin(T*6.4)
 light(334,427,211,'#ffa02f',heat,142);light(785,175,352,'#81d3ff',.2,187)
 if(id==='HA11'&&p>.44&&p<.63){let f=s(.44,.63)
 item('slipper',331+54*f,374+111*f*f,53,-.14-.56*f)}
 }
 if(scene==='below'){light(563,405,398,'#f2c582',.21,261);glow(779,78,654,'#10102a',.32,104)}
 if(scene==='slope'){
 light(1316,659,195,'#76caff',.18,409)
 light(1094,356,216,'#ffaf64',.17+.05*sin(T*7.1),166)
 }
 if(scene==='court')for(let x of [566,1021])light(x,268,135,'#ffcd72',.25,199)
 if(scene!=='dawn'||!spoilers||frame.cast)return
 let {i,t,f}=part(),U=(x,y)=>s(x,y,f)
 let dog=frame.people.find(a=>a.name==='ser'),kat=frame.people.find(a=>a.name==='kat'),fed=frame.people.find(a=>a.name==='fed')
 const door=(x,y)=>{glow(x,y+26,146,'#1e1120',.92,58);item('millDoor',x,y,225)}
 if(id==='fin6a'&&dog&&t<1.75)item('cloth',dog.x-22,dog.y+15,47,.25+sin(4*T)*.06)
 if(id==='fin6b'&&i>=1){glow(768,135,109,'#08101c',.89,58);if(fed&&kat&&f>.4&&i===3)item('grasp',(fed.x+kat.x)*.5,(fed.y+kat.y)*.5,59,.42)}
 if(id==='fin1'&&i>0&&fed)item('grasp',fed.x+14,fed.y-46,45,-1.14)
 if((id==='fin3'&&i===2)||(id==='fin4'&&i===3)||(id==='fin8'&&i===1)){
 let z=cl(1-min(abs(f-.15),abs(f-.32))/.119)
 if(f<.58)item('grasp',469,459-56*z,64,-1.23)
 if(z>.59)light(461,397,54,'#f2d385',z*.91)
 if(id==='fin8'){door(1218,249)}}
 if(id==='fin4'&&i>0&&kat&&dog)item('grasp',dog.x-24,dog.y-16,57,.47)
 if(id==='fin5'&&i>0&&kat)item('cloth',kat.x+13,kat.y+17,58,.07)
 if(id==='fin7'&&i===2){alpha(U(0,.31),()=>{img('caustic',990,546,938,574);actor('fed','turnedBack',833,629,121,.07)})}
 if(id==='fin9'&&i>=1)door(781,225)
 if(id==='fin10'){
 door(789,509);actor('fed','bootFixed',767,643,120,-.11)
 let z=i===0?U(.32,.67):1
 if(i<1)for(let r=0;r<5;r++)thread(745+r*2,642+z*54,784+4*r,647+z*73,35-19*z,1.1)
 }
}

function shadows9(){
 for(let [x,y,r] of [[273,910,49],[622,401,46],[916,393,49],[1079,646,45],[543,645,56],[426,867,40],[1419,774,46]]){
 glow(x-13,y+13,r*1.45,'#0b1631',.77,r*1.33)
 glow(x-7,y+13,r*1.28,'#121b24',.65,r*.71)
 for(let j=0;j<23;j++){
 let a=hash(x+13*j)*3.98-.48,q=r*(.57+hash(y+j)*.53)
 let xx=x+q*cos(a),yy=y+q*sin(a)*.74
 let h=4+11*hash(j+32)
 line(j%2?'#152636ba':'#2e4647ad',2.4,xx,yy,xx+sin(T*1.1+j)*.85+4,yy-h)
 }}
 light(1077,293,192,'#ff8932',.22,133)
}

 Object.setPrototypeOf(images,bank);tabletop();ready=true
 return (e,t,opts)=>{
 o=opts;id=e.card;scene=BOOK[id][0];v=e.v||0;span=e.d
 p=cl(t/span);mode=p>=1?2:1;active=p<1&&(!o.now||o.go);T=o.T??t;spoilers=!e.blank;lens=(o.sheet==='over'?true:o.sheet==='ground'?false:(e.id==='HA11/0'||e.id==='BE02/0'||e.id==='BE03/3'||(o.jump&&/^HA05\/[0-3]$/.test(e.id)))?true:null);party=[];initialStep=o.step;boxMode=o.box;toyMode=o.toy;order=o.order||[];fx=o.particles
 if(scene=='dawn'&&!e.blank&&e.lineNo!=null)p=(e.lineNo+p*.9999999)/DAWN[id]
 draw();return frame}
 
}

export { rooms9 };
