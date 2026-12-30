/* Made by tools/scene/witches_engine.py out of the accepted pictures; not to be edited by hand. */
function program8(g,vertex,fragment){
 const prog=g.createProgram()
 for(let [k,v] of [[g.VERTEX_SHADER,vertex],[g.FRAGMENT_SHADER,fragment]]){
  let s=g.createShader(k);g.shaderSource(s,'#version 300 es\nprecision highp float;\n'+v);g.compileShader(s)
  if(!g.getShaderParameter(s,g.COMPILE_STATUS))throw Error(g.getShaderInfoLog(s))
  g.attachShader(prog,s)
 }
 g.linkProgram(prog);if(!g.getProgramParameter(prog,g.LINK_STATUS))throw Error(g.getProgramInfoLog(prog))
 g.useProgram(prog);return k=>g.getUniformLocation(prog,k)
}
function machine(wood,renew){
 const tile=()=>Object.assign(document.createElement('canvas'),{width:608,height:768})
 const patch=tile(),g=patch.getContext('webgl2',{alpha:false,antialias:true,preserveDrawingBuffer:true})
 if(!g)throw Error('WebGL2 недоступен')
 const substrate=tile().getContext('2d',{alpha:false})
 const u=program8(g,`
 layout(location=0) in vec3 pos;
 layout(location=1) in vec3 nor;
 layout(location=2) in vec2 uv;
 layout(location=3) in vec4 kind;
 out vec3 P,N; out vec2 U;flat out vec4 K;
 void main(){
  P=pos;N=nor;U=uv;K=kind;
  vec2 pt=pos.xy-vec2(300,116);
  gl_Position=vec4(pt.x/304.-1.,1.-pt.y/384.,.88-pos.z/100.,1.);
 }`,`
 uniform sampler2D board,oak,bump;
 uniform vec4 lamp,crank;
 uniform vec2 time;
 in vec3 P,N;in vec2 U;flat in vec4 K;
 out vec4 result;
 float project8(vec2 p,vec2 a,vec2 b,float r){
  vec2 v=b-a;
  float h=clamp(dot(p-a,v)/dot(v,v),0.,1.);
  return smoothstep(r*.56,r+4.,length(p-a-h*v));
 }
 float block(vec2 xy,vec2 post){
  vec2 v=lamp.xy-xy;
  float w=dot(post-xy,v)/max(.001,dot(v,v));
  return mix(1.,smoothstep(12.,22.,length(post-xy-w*v)),smoothstep(0.,.13,w)*(1.-smoothstep(.72,.98,w)));
 }
 void main(){
  vec2 xy=P.xy;float h=P.z;
  vec3 l=vec3(lamp.xy-xy,127.-h),L=normalize(l),V=vec3(0,0,1);
  vec3 moon=normalize(vec3(-.36,-.54,.85));
  vec3 tone=vec3(1.,.485,.147);
  float range=length(l.xy);
  float f=lamp.z*smoothstep(300.,391.,xy.x)*(1.-smoothstep(25.,306.,range))*min(block(xy,vec2(510,309)),block(xy,vec2(778,309)));
  if(K.x<0.){
   vec2 uv=(xy-vec2(300,116))/vec2(608,768);
   vec3 base=texture(board,uv).rgb;
   float lum=dot(base,vec3(.39,.46,.15));
   vec2 dir=normalize(crank.xy-lamp.xy);
   float sh=project8(xy,crank.xy+dir*12.,crank.zw+normalize(crank.zw-lamp.xy)*34.,11.);
   float ao=project8(xy,crank.xy+vec2(5,11),crank.zw+vec2(8,16),9.);
   float visibility=mix(.23,1.,sh);
   float paddle=smoothstep(0.,8.,xy.x-567.)*(1.-smoothstep(0.,8.,xy.x-714.))*(1.-smoothstep(116.,148.,abs(xy.y-308.)));
   float sheen=.23+.45*lum+smoothstep(.77,1.,cos((xy.y-300.)*.133-time.x*12.))*.36*paddle;
   float water=step(445.,xy.y)*step(573.,xy.x)*step(xy.x,710.);
   sheen+=water*.42*pow(max(0.,sin(xy.y*.42+time.y*4.+sin(xy.x*.11))),6.);
   base*=mix(.68,1.,ao)*mix(.76,1.,mix(sh,1.,1.-lamp.z));
   result=vec4(base+tone*sheen*f*visibility*(.21+.67*lum),1.);return;
  }
  vec2 uv=U;
  vec4 normal=texture(bump,uv);
  vec3 tex=texture(oak,vec2(.142+.705*uv.x,.06+K.y*.187+.117*uv.y)).rgb;
  float vein=clamp((tex.r*.6+tex.g*.4-.27)*1.5,-.22,.32);
  vec3 n=N;
  vec2 slope=normal.rg*2.-1.;
  if(lamp.w>.5)n=normalize(vec3(K.z*slope.x-K.w*slope.y,K.w*slope.x+K.z*slope.y,normal.b));
  n=normalize(n+vec3(-K.w*vein,K.z*vein,vein*.27)*.97);
  float metal=step(.5,K.x)*step(K.x,1.5),red=step(1.5,K.x);
  vec3 dye=mix(vec3(.397,.255,.16),vec3(.265,.279,.282),metal);
  dye=mix(dye,vec3(.62,.19,.076),red);
  dye*=1.+vein*(1.79-metal*.57);
  float rough=mix(17.,81.,metal);
  float gloss=pow(max(dot(n,normalize(L+V)),0.),rough);
  float rim=pow(max(dot(n,normalize(moon+V)),0.),rough);
  float high=1.-smoothstep(.013,.059,min(U.y,1.-U.y));
  vec3 sky=vec3(.78,.94,1.13);
  vec3 c=dye*(vec3(.31,.32,.4)+sky*.73*max(dot(n,moon),0.));
  c+=sky*(.17+metal*.35)*rim*(.69+vein*2.2);
  c+=f*tone*(dye*(.18+max(dot(n,L),0.)*1.18)+(.33+metal*.74)*gloss);
  c+=high*.088*sky*max(0.,dot(n,moon))*(1.+vein);
  result=vec4(c,1.);
 }`)
 const norm=new ImageData(128,128)
 for(let j=0;j<128;j++)for(let i=0;i<128;i++){
  let x=(i<10?(i-10):i>117?i-117:0)*.083,y=(j<15?j-15:j>112?j-112:0)*.059,z=Math.sqrt(Math.max(.06,1-x*x-y*y))
  norm.data.set([(1+x)*127.5,(1+y)*127.5,z*255,255],(j*128+i)*4)
 }
 let textures=[]
 for(let [i,key,img] of [[0,'board',null],[1,'oak',wood],[2,'bump',norm]]){
  g.activeTexture(g.TEXTURE0+i);let t=g.createTexture();textures.push(t);g.bindTexture(g.TEXTURE_2D,t)
  if(img)g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,img)
  else g.texStorage2D(g.TEXTURE_2D,1,g.RGBA8,608,768)
  for(let k of [g.TEXTURE_WRAP_S,g.TEXTURE_WRAP_T])g.texParameteri(g.TEXTURE_2D,k,g.CLAMP_TO_EDGE)
  if(i==1)g.generateMipmap(g.TEXTURE_2D)
  g.texParameteri(g.TEXTURE_2D,g.TEXTURE_MIN_FILTER,i==1?g.LINEAR_MIPMAP_LINEAR:g.LINEAR);g.uniform1i(u(key),i)
 }
 g.activeTexture(g.TEXTURE0);g.enable(g.DEPTH_TEST);g.depthFunc(g.LEQUAL)
 let verts=new Float32Array(12*20000),p=0,plane=false
 g.bindBuffer(g.ARRAY_BUFFER,g.createBuffer())
 for(let [i,size,offset] of [[0,3,0],[1,3,3],[2,2,6],[3,4,8]]){
  g.enableVertexAttribArray(i);g.vertexAttribPointer(i,size,g.FLOAT,false,48,offset*4)
 }
 function prism(x,y,length,width,z,depth,rot=0,kind=0,seed=1){
  const co=Math.cos(rot),si=Math.sin(rot),a=length/2,b=width/2,e=Math.min(b*.22,3.7,a*.18)
  const corners=[[-1,-1],[1,-1],[1,1],[-1,1]]
  function vertex(i,inset,h,nx,ny,nz){
   let [u,v]=corners[i],dx=u*(a-inset),dy=v*(b-inset)
   verts[p++]=x+dx*co-dy*si;verts[p++]=y+dx*si+dy*co+.63*(z-h);verts[p++]=h
   verts[p++]=nx*co-ny*si;verts[p++]=ny*co+nx*si;verts[p++]=nz
   verts[p++]=.5+dx/length;verts[p++]=.5+dy/width
   verts[p++]=kind;verts[p++]=seed;verts[p++]=co;verts[p++]=si
  }
  let mesh=!plane&&depth>0
  for(let i of [0,1,2,2,3,0])vertex(i,mesh?e:0,z,0,0,1)
  if(!mesh)return
  for(let i=0;i<4;i++){
   let nx=[0,1,0,-1][i],ny=[-1,0,1,0][i]
   for(let j=0;j<2;j++)for(let q of [0,1,2,2,3,0]){
    let top=q<2,k=(i+Number(q==1||q==2))%4
    vertex(k,top&&!j?e:0,j?(top?z-e:z-depth):(top?z:z-e),nx*(j?1:.71),ny*(j?1:.71),j?0:.71)
   }
  }
 }
 function beam(x,y,X,Y,w,z,d,k=0,seed=1){prism((x+X)/2,(y+Y)/2,Math.hypot(X-x,Y-y),w,z,d,Math.atan2(Y-y,X-x),k,seed)}
 const lamp=u('lamp'),crank=u('crank'),time=u('time')
 const drawWheel=(c,flat,a,x,y,lit,lever,angle,t)=>{
  substrate.drawImage(c.canvas,300,116,608,768,0,0,608,768)
  g.texSubImage2D(g.TEXTURE_2D,0,0,0,g.RGBA,g.UNSIGNED_BYTE,substrate.canvas)
  p=0;plane=flat
  prism(604,500,608,768,0,0,0,-1)
  const right=Math.PI/2
  for(let i of [510,778]){
   for(let j of [-1,1]){
    prism(i,308+j*49,72,30,34,18,right,0,j+1)
    prism(i,308+j*66,35,10,41,11,0,1)
    for(let k of [-1,1])prism(i+10*k,308+j*66,5,5,46,5,.25,1)
   }
   prism(i,308,78,33,46,21,right,1,3)
   prism(i,308,39,37,54,19,right,0,2)
   prism(i,308,47,26,58,7,right,1)
   for(let j of [-1,1])prism(i,308+21*j,32,6,60,6,0,1,3)
   for(let j of [-1,1])prism(i+8*j,308,5,36,62,7,0,1,2)
  }
  for(let i of [569,714]){
   for(let [l,r] of [[451,584],[585,705],[706,833]]){
    if(i===569&&l===585)continue
    beam(i,l,i,r,21,26,19,0,l%4)
    prism(i,r-6,26,11,30,9,0,1,2)
   }
   for(let pt of [467,734,813]){
    prism(i,pt,30,28,32,18,right,0,2);prism(i,pt,22,15,37,7,0,1);prism(i,pt,7,7,42,5,.65,1)
   }
  }
  const r=right*(1-a),dx=Math.cos(r),dy=Math.sin(r)
  beam(576,592,576+123*dx,592+123*dy,18,32,20,0,3)
  for(let k of [27,111])prism(576+k*dx,592+k*dy,10,21,38,11,r,1,0)
  let j=-2.05-a*1.48,X=588+101*Math.cos(j),Y=588+101*Math.sin(j)
  if(lever){
   beam(570,554,604,603,23,46,17,0,2)
   beam(588+25*Math.cos(j),588+25*Math.sin(j),576+27*dx,592+27*dy,8,50,9,1)
   prism(588,588,32,32,55,19,.32,1,3)
   beam(588,588,X,Y,12,62,14,0,3)
   for(let k of [16,68,76])prism(588+k*Math.cos(j),588+k*Math.sin(j),6,14,68,8,j,1,2)
   prism(X,Y,32,16,69,13,j,2)
   prism(X+15*Math.cos(j),Y+15*Math.sin(j),6,18,71,12,j,1,2)
   prism(588,588,16,17,72,10,.75,1)
   prism(588,588,8,8,78,6,.2,1,0)
  }
  g.uniform4f(lamp,x,y,lit?1:0,flat?1:0)
  g.uniform4f(crank,lever?588:0,588,lever?X:5,Y)
  g.uniform2f(time,angle,t);g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT)
  g.bufferData(g.ARRAY_BUFFER,verts.subarray(0,p),g.DYNAMIC_DRAW)
  g.drawArrays(g.TRIANGLES,0,p/12)
  c.drawImage(patch,300,116)
 }
 let gone=false
 const lost=event=>{event.preventDefault();if(!gone)renew?.()}
 const back=()=>{if(!gone)renew?.()}
 patch.addEventListener('webglcontextlost',lost);patch.addEventListener('webglcontextrestored',back)
 drawWheel.dispose=()=>{gone=true;patch.removeEventListener('webglcontextlost',lost);patch.removeEventListener('webglcontextrestored',back);g.getExtension('WEBGL_lose_context')?.loseContext()}
 return drawWheel
}
function fieldRenderer8(canvas,bank){
 let o={},q={}
 const MAPS={"hill":{"grid":{"cols":14,"rows":10,"cell_px":112},"points":[{"id":"in","kind":"entry","cell":{"x":5,"y":9}},{"id":"exit","kind":"exit","cell":{"x":7,"y":1}},{"id":"end","kind":"exit","cell":{"x":6,"y":6}}],"placements":[{"id":"guard","xy":[5,8]},{"id":"pole0","xy":[3,8]},{"id":"pole1","xy":[4,8]},{"id":"pole2","xy":[6,8]},{"id":"pole3","xy":[7,8]},{"id":"pole4","xy":[8,8]},{"id":"pot","xy":[7,4]},{"id":"bucket","xy":[9,6]},{"id":"mom","xy":[7,2]},{"id":"kat","xy":[8,2]},{"id":"yav","xy":[9,3]},{"id":"w1","xy":[10,5]},{"id":"w2","xy":[9,7]},{"id":"w3","xy":[5,7]},{"id":"w4","xy":[4,5]},{"id":"w5","xy":[4,3]},{"id":"boy1","xy":[12,5]},{"id":"boy2","xy":[2,5]}]},"mill":{"grid":{"cols":28,"rows":20,"cell_px":56},"points":[{"id":"in","kind":"entry","cell":{"x":15,"y":17}},{"id":"exit","kind":"exit","cell":{"x":25,"y":3}},{"id":"end","kind":"exit","cell":{"x":8,"y":9}},{"id":"end2","kind":"exit","cell":{"x":22,"y":7}}],"placements":[{"id":"pool","xy":[7,9]},{"id":"lever","xy":[10,10]},{"id":"wheel","xy":[11,5]},{"id":"stone","xy":[21,6]},{"id":"mom","xy":[21,8]},{"id":"fed","xy":[9,8]},{"id":"cat","xy":[9,7]},{"id":"fed0","xy":[17,16]},{"id":"cat0","xy":[18,16]}]}}, CASES={"M10":{"art":{"flow":"race"}},"M11":{"art":{"flow":"bypass"}},"M12":{"art":{"flow":"bypass"}}}, ROUTES=0;

'use strict'
const $=()=>({checked:false,value:0}),W=1568,H=1120,board=canvas,c=board.getContext('2d'),{PI:pi,sin,cos,hypot,abs,min,max,floor}=Math,TAU=2*pi
let T=0,D=0,A=0,p=1,fx=true,reduced=false,rot=false,play=null,pose,frame,scene,layout,xy,seen=new Map,events=[],loadCount=0,held=new Set,loading=0,late=0,images=new Map,epoch=0,pending=[],current,go,first={},ready=false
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
function plank(x,y,w,h,rot=0,light=false){
 at(x,y,()=>{
 let a=w/2,b=h/2
 path([-a-2,-b*.7,-a*.7,-b,a,-b*.93,a+2,b*.58,a-4,b,-a+1,b*.85],grad(0,-b,0,b,...(light?['#f3bf6a','#b37338','#69331e','#381c17']:['#c79252','#865735','#583422','#231718'])),'#211319',2.6)
 for(let j=0;j<6;j++){let u=-a+w*.66*hash(j+34),v=b*(hash(j+1)*1.55-.78);line(j%3?'#42191384':'#ffd08586',1.4,u,v,min(a,u+w*.24),v+1,min(a,u+w*.45),v-1)}
 for(let x of [-a+6,a-6])e(x,-1,2.8,2.8,'#2b2020','#c6996d',.8)
 },rot)
}
function actor(k,x,y,size,angle=0,breath=1){
 let im=images.get(k).im,w=size*im.width/max(im.width,im.height),h=w*im.height/im.width
 let b=o.probe?breath*sin(2.41*T+x)*.017:0
 shadow(x,y,w*.74,h*.68);pic(k,x,y-h*b*.35,w*(1-b*.43),h*(1+b),angle+(o.probe?.014*breath*sin(T*2.17+y):0))
 frame.cast.push(k=='stillMother'?'mom':k=='stillBride'?'kat':k)
}
function mark(id){
 let [x,y]=xy[id],d=c.getTransform().transformPoint({x,y}),u=rot?W-d.x:d.x,v=rot?H-d.y:d.y
 frame.pixels.push([id,d.x,d.y]);frame.anchors.push([id,u/layout.grid.cell_px-.5,v/layout.grid.cell_px-.5])
 return [x,y]
}
function entryAndExits(){
 for(let {id,cell:{x:i,y:j}} of layout.points){
 let entry=id=='in'
 if(!entry&&!pose.exits.includes(id))continue
 let unit=layout.grid.cell_px,x=(i+.5)*unit,y=(j+.5)*unit
 if(!entry)frame.exits.push(id)
 at(x,y,()=>{
 let col=entry?'#bce6f1':'#ffe5a1'
 glow(0,0,entry?57:92,entry?'#34b8e0':'#ffb237',.57+.13*sin(3*T))
 for(let m of [-1,1]){
 line('#251a21',11,-19,m*10+8,0,m*10-7,19,m*10+8);line(col,5,-19,m*10+8,0,m*10-7,19,m*10+8)
 }
 if(!entry){for(let m of [-1,1])arc(0,0,37,m*pi/2-.91,m*pi/2+.91,col,4)
 for(let m of [-1,1])path([m*38,-9,m*44,0,m*38,9,m*33,0],col)}
 },entry?0:pi)
 }
}
function debug(opt){
 let u=layout.grid.cell_px
 if(opt.grid){
 for(let x=u;x<W;x+=u)line('#ffefd381',1.5,x,0,x,H)
 for(let y=u;y<H;y+=u)line('#ffefd381',1.5,0,y,W,y)}
 if(opt.edges){
 layout.blocked.forEach((row,y)=>[...row].forEach((k,x)=>{if(k=='#'){c.fillStyle='#d6275148';c.fillRect(x*u,y*u,u,u);c.strokeStyle='#fd8861';c.lineWidth=1.7;c.strokeRect(x*u,y*u,u,u)}}))
 for(let a of layout.regions)for(let r of a.rects){c.strokeStyle='#73ffba';c.lineWidth=3;c.strokeRect(r.x*u,r.y*u,r.w*u,r.h*u)}}
 if(opt.anchors){
 for(let [k,i,j] of frame.anchors){let x=(i+.5)*u,y=(j+.5)*u;e(x,y,11,11,'#20848c','#fff',3);line('#fff',2,x-22,y,x+22,y);line('#fff',2,x,y-22,x,y+22)}
 }
 for(let i of [0,1])if(opt['chip'+i]){
 let [x,y]=tokens[scene][i];at(x,y,()=>{shadow(0,0,35);e(0,0,28,28,i?'#7d1839':'#056886','#fff3ba',4);path(i?[-12,11,0,-15,12,11]:[-14,-11,0,-8,14,-11,11,5,0,16,-11,5],'#fff5ce')})
 }
}

function rain(strength){
 if(strength<=0)return
 c.fillStyle='rgba(17,38,60,'+.116*strength+')';c.fillRect(0,0,W,H)
 if(!fx||reduced)return
 c.beginPath()
 for(let j=0;j<357*strength;j++){
 let y=(hash(j)*1280+T*(794+hash(j+6)*342))%1280-86,x=(hash(j+500)*1680+1723-y*.26)%1680-54
 c.moveTo(x,y);c.lineTo(x-10,y+35)}
 stroke('#c1ebff4b',1.7)
 for(let i=0;i<61*strength;i++){
 let v=(T*1.58+hash(i)*2)%1;e(60+hash(i+346)*1410,192+hash(i+9)*907,18*v,12*v,null,'rgba(193,242,255,'+(1-v)*.57+')',1.42)}
}
function lantern(x,y){
 shadow(x,y,28);glow(x,y,103,'#ffa123',.63+.055*cos(5*T+y))
 e(x,y,14,14,'#ffdd66','#542818',4)
 for(let a=0;a<4;a++)at(x,y,()=>line('#53291c',2,0,0,10,10),a*pi/2)
 e(x,y,6,6,'#fffbc9','#8f5924',2)
}
function ripple(x,y,w,a=1){
 for(let j=0;j<3;j++){
 let z=(j/3+T*.5)%1
 alpha((1-z)*a,()=>e(x,y,w*(.24+.76*z),w*.59*(.24+.76*z),null,'#a9f5ff',2.5))
 }
}
function puddles(){
 for(let [x,y,w,h] of [[830,1098,45,16],[868,1047,68,19],[885,994,51,18],[887,931,65,20],[848,890,43,13],[830,841,50,16]]){
 c.save();c.beginPath()
 for(let i=0;i<40;i++){let a=TAU*i/40,r=.87+.13*sin(a*5+x)+.07*cos(a*11);c.lineTo(x+w*r*cos(a),y+h*r*sin(a))}
 c.closePath();c.fillStyle=grad(x,y-h,x,y+h,'#1b3e59','#729baa','#355467');c.fill();stroke('#b0dfed',1.2);c.clip()
 silk('#490d22',7,x-19,y-24,x-53,y+4,x+38,y-4,x+9,y+26);silk('#fa4834',4,x-19,y-24,x-53,y+4,x+38,y-4,x+9,y+26)
 if(fx)ripple(x+19,y,29,.64);c.restore()}
}
function race(bypass){
 // Rectangular flume and the split to the west
 let a=bypass?1:0
 if(['M11','M13','M16','M15','M12'].includes(play?.key))a=mix(CASES[play.from].art.flow=='bypass'?1:0,a,s(.11,.46))
 frame.art.flow=a>.5?'bypass':'race'
 if(o.water)drawStream(a);else{
 c.drawImage(images.get('chute').im,0,0)
 alpha(1-a,()=>c.drawImage(images.get('sluice').im,0,0))
 if(a){alpha(a,()=>{c.drawImage(images.get('fork').im,0,0);c.drawImage(images.get('sluice').im,0,627,772,493,0,627,772,493)})}
 for(let j=0;j<149;j++){
 let z=(hash(2*j)+T*(.24+.2*hash(j+5)))%1,r=hash(j+4)-.5
 let x=641+92*r+4*sin(z*21+j),y=976-z*793
 let bend=cl((y-835)/149);x-=115*bend*bend
 let col=j%3?'#a8e5f6cf':'#165373ba',w=1+hash(j+9)*2.8
 if(a>.05&&y<638){
 let f=(638-y)/467
 let u=636-380*f,v=632+82*sin(f*1.92)+r*57
 alpha(a,()=>line(col,w,u,v,u-17,v+2*cos(f*2)))
 }
 if(y>=638||a<1)alpha(y>638?1:1-a,()=>line(col,w,x,y,x+24*bend,y-10-hash(j)*27))}
 for(let i of [569,714])for(let j=0;j<3;j++)plank(i,514+129*j,132,16,pi/2)
 }
 frame.gate=o.probe?o.handle:a
 if(!o.only)rearFrame()
}
function spray(x,y,v){
 if(!fx||reduced||v<=0)return
 for(let i=0;i<39;i++){
 let z=(T*(1.46+hash(i)*.98)+hash(i+70))%1,d=(hash(i+36)-.5)*2
 alpha(v*(1-z),()=>e(x+d*(46+57*z),y+z*69-93*z*(1-z)*abs(d),1+4*hash(i),4.3+4*hash(i),'#c8f5ff',null,1,d*-.8))}
}
function alder(x,y,a){
 if(!o.probe){
  at(x,y,()=>{
   glow(-4,6,164,'#071420',.97,49)
   pic('beam',0,-4,235,103)
   silk('#13334482',8,-76,12,-26,10,47,16,104,11)
   if(fx)for(let j=0;j<17;j++){let k=hash(j+3),l=(T*1.23+hash(j))%1
    glow(-60+109*k,14+13*l,3+8*k,'#cdf6ff',.71*(1-l),3)}
  },a)
  return
 }
 at(x,y,()=>{
 shadow(0,4,111,33)
 for(let m of [-1,1]){line('#421e11',11,-43,m*3,-62,m*32,-78,m*41);line('#b2703a',4,-43,m*3,-62,m*32,-78,m*41)}
 plank(0,0,223,38,0,true)
 line('#3d251a',5,-53,2,60,-9,98,-6);line('#ffcc7e',4,-103,-9,-55,-4,17,-12)
 for(let i=0;i<3;i++)e(108,0,10-i*3,19-i*5,'#e9ba6c','#6d3918',2)
 for(let i=0;i<4;i++)e(-74+8*i,-37,13,5,i%2?'#9aae45':'#69762c',null,1,i)
 },a)
}
function paddleWheel(x,y,key){
 let mode=pose.art.wheel,jam=mode=='jammed',wet=frame.art.flow=='race',running=mode=='turning'
 let breakage=jam?(['M15','M16'].includes(key)?s(.42,.64):1):0
 let dislodge=key=='M12'||key=='M13'&&play.from!='M12',rem=dislodge?s(.27,.76):0
 let logIn=mode=='blocked'||jam||dislodge&&rem<1
 let rad=running?A:breakage*.225
 let wobble=key=='M11'?s(.15,.61):wet?0:1
 // Orthographic projection. Axle runs along X. The submerged paddles travel north.
 shadow(x,y,156,158)
 let paddles=[]
 for(let i=0;i<12;i++){let a=rad+i*TAU/12;if(cos(a)>-.001)paddles.push({i,z:cos(a),d:sin(a)})}
 let phase=breakage>.68?24:Math.round(rad*288/TAU)%24
 c.drawImage(images.get('wheel').im,phase%5*384,floor(phase/5)*306,384,306,x-192,y-153,384,306)
 frame.sprite=phase
 if(!o.water&&!jam&&wet)for(let i=0;i<13;i++){let j=(T*1.7+hash(i))%1;alpha(.39*(1-j),()=>e(x-56+hash(i+44)*107,y-110+j*29,1.4,7,'#d7f5ff'))}
 if(logIn){
 let f=dislodge?s(.14,.48):0,v=s(.38,.77)
 let u=x+36-49*f-17*breakage-(wet?0:308)*(dislodge?s(.54,.77):0),yy=y+143+wobble*18-18*breakage-11*f+(dislodge?(wet?-318*v:170*s(.38,.58)+82*v):0)
 if(dislodge){alpha(1-s(wet?.48:.66,wet?.62:.81),()=>alder(u,yy,-.49+rem*2.4));spray(u,yy,windowAt(.31,.63,.1))}else alder(u,yy,-.49+breakage*.64+.1*wobble)
 if(jam&&breakage>.54)for(let i=0;i<6;i++)path([x+51+i*7,y+74,x+63+i*5,y+80,x+98+i*8,y+146+32*sin(i)],i%2?'#b47243':'#f3c278','#3c2520',1.5)
 
 }
 if(!jam||breakage<1){
 let t=dislodge||jam?windowAt(.02,.82,.21):0
 let carry=dislodge?s(.38,.62)*(wet?-53:146):0
 if(o.probe)at(798-50*t-38*t*rem,427-25*t+carry,()=>{plank(0,0,144,13,0,true);line('#18242f',10,-70,0,-94,0,-108,-21,-89,-34);line('#c0c7b6',6,-70,0,-94,0,-108,-21,-89,-34)},mix(1.45,-.6,t)+breakage*1.47)
 else at(832-84*t-38*t*rem,427-25*t+carry,()=>{
  glow(3,6,115,'#051323',.91,16);pic('gaff',0,0,188,47)
 },mix(1.45,-.6,t)+breakage*1.47)}
 if(o.water&&wet)wake(x,y,running);else if(wet)spray(x,y+118,running?.6+.33*sin(12*A):1)
 if(breakage>0&&breakage<1)for(let i=0;i<13;i++)plank(x+200*breakage*(hash(i)-.5),y+100+breakage*127*hash(i+5),24,5,i*breakage,true)
 if(!wet&&!o.water){ripple(329,710,79);spray(334,701,.51)}
 frame.angle=rad;frame.blades=paddles.map(q=>[q.i,q.d,q.z]);frame.art.wheel=breakage>.75?'jammed':logIn?'blocked':running?'turning':'clear'
}
function hatch(key){
 let [x,y]=mark('stone'),art=pose.art
 let open=['exposed','undone','released'].includes(art.knot)&&art.mother=='fallen'
 let f=q.open??(key=='M22'?s(.51,.88):open?1:0)
 shadow(x,y,101)
 let layer=open?(art.knot=='released'?'lock':art.knot=='undone'?'void':'bound'):'void'
 pic(layer,x,y,191,160)
 if(f<.98){for(let j=-2;j<=2;j++)plank(x,y+j*26-112*f,148,26,.01,true)
 for(let j of [-1,1])plank(x+j*47,y-112*f,149,13,pi/2)
 e(x,y+38-112*f,14,12,null,'#252028',7);e(x,y+37-112*f,14,12,null,'#cdc199',3)}
 else plank(x,y-79,141,29,0,true)
 frame.art.knot=open&&f>.5?art.knot:'covered'
 if(art.mother=='shelter'&&art.knot=='released'){
 ripple(386,643,93);pic('lock',386,645,161,96)
 frame.art.knot='released'}
}
function mill(key){
 let oldT=T;if(!o.probe&&o.env===false)T=0
 const v=pose.visible,art=pose.art,hidden=!v.includes('wheel')
 frame.art={wheel:'hidden',mother:'hidden',knot:'hidden',flow:'hidden',weather:'rain'}
 if(o.probe)for(let pt of [[740,847],[1085,547],[1320,254],[322,362],[797,147],[1457,741]])lantern(...pt)
 if(hidden){
 glow(765,206,1333,'#0b1a30',.98,782);glow(1225,338,683,'#142338',.83,475)
 glow(591,319,463,'#0b2237',.9)

 glow(651,310,362,'#081b2c',.93)
 if(o.probe&&fx)spray(647,421,.49)
 }else{
 race(art.flow=='bypass')
 paddleWheel(...mark('wheel'),key)
 if(v.includes('stone')){if(o.lid)cover();else hatch(key)}
 }
 if(o.probe)puddles();else wetWalk()
 if(v.includes('pool')){let [x,y]=mark('pool')
 ripple(x,y,134)
 if(fx)for(let i=0;i<5;i++)ripple(170+hash(i)*174,568+hash(i+5)*195,32+hash(i+53)*22,.54)
 if(o.probe)actor('pool',x-10,y,171,.12)
 else waterman(x,y)}
 for(let id of v)if(/^(cat|fed)/.test(id)){
 let [u,b]=mark(id),f=id.startsWith('fed')
 actor(f?'fed':'kat',u,b,o.probe?67:f?59:72,f?-.16:.11)}
 if(v.includes('mom')){
 actor('mom',...mark('mom'),o.probe?116:79,key=='warn'?.27*sin(p*pi):0)
 frame.art.mother='shelter'}
 else if(art.mother=='wolf'){
 let z=key=='M21'?s(.57,.9):1
 for(let j=0;j<4;j++)line('#251816',4,1169+j*9,503,1154+j*10,524+z*35)
 actor('wolf',1204-z*47,476+z*36,136+29*z,.6)
 frame.combat.push('wolf');frame.art.mother='wolf'}
 else if(art.mother=='fallen'){
 actor('stillMother',1193,488,139,.09,0);frame.art.mother='fallen'
 if(art.knot=='undone')actor('stillBride',1216,571,123,-.11,0)}
 if(['servants','shadows','wheelShade'].includes(key)){
 let staff=key=='servants',west=key=='wheelShade'
 let z=s(.02,.54)*(1-s(.8,1))
 for(let i=0;i<(west?1:2);i++)alpha(z,()=>actor(staff?'men':'teeth',west?792:917+i*132,(west?275:337)+z*(west?166:216),staff?157:173,.48-i*.82))
 }
 let dry=art.weather=='clear',low=art.weather=='easing'
 let intensity=dry?0:low?.21:key=='M00'?s(0,.29):1
 if(dry||low){glow(1011,366,868,'#ffcc7d',dry?.24:.105);frame.art.weather=dry?'clear':'easing'}
 if(!hidden&&!o.only)works()
 if(!o.probe){lamps(hidden);T=oldT;if(fx&&o.rain!==false)downpour(intensity);return}
 rain(intensity)
}

'use strict'
const fires=[[685,314],[1022,264],[1136,495],[938,756],[701,752],[543,513],[824,807]]
function wind(force){
 if(!fx)return
 for(let j=0;j<180;j++){
 let x=hash(j+2)*W,y=hash(j+702)*H
 if(hypot(min(x,W-x),min(y,H-y)*1.26)<422||hypot(x-810,y-509)<344||abs(648-x)<93&&y>715)continue
 let q=sin(T*2+x/157)*6+9+20*force
 for(let i=0;i<4;i++)silk(['#a1ccac9a','#efd391b8','#416450bb','#86a88d98'][i],1.7,x+i*2,y,x+i*3,y-13,x+6-q,y-16,x+8-q*1.45+i*7,y-33-hash(j+i)*15)
 }
 for(let i=0;i<37;i++){
 let x=(1800+hash(i+79)*1800-(42+22*hash(i))*T%1800)%1800-77,y=hash(i)*H+23*sin(T+i)
 if(hypot(x-827,y-504)>290)e(x,y,5.5,1.65,i%3?'#f8be6691':'#c4eecc9a',null,1,T*2+i)}
}
function flame(x,y,i,pulse,last){
 let f=.82+.26*hash(21+i)+pulse*.65+(last?.19:0)+(fx?.09*sin(T*6.4+i):0)
 glow(x,y,132*f,'#ff5216',.48)
 glow(x,y,72*f,'#ff9827',.53)
 for(let j=0;j<7;j++){
 let t=T*3+i+j*24
 if(fx){let l=(hash(j+i*7)+T*.56)%1
 glow(x-l*61+9*cos(t*.56),y-l*105,18+28*l,'#a59e98',.146*(1-l))
 e(x-l*50+12*cos(j+t*.7),y-l*112,2,3,'#fff9a4c0')}}
 let j=floor((T*17+i*5)%24)
 at(x,y,()=>c.drawImage(images.get('fire').im,j%6*128,floor(j/6)*160,128,160,-64,-108,128,132),-.05+.08*sin(T*5+i),f)
 glow(x-3,y-7,29,'#fff9a0',.85)
}
// Coordinates are measured in field pixels. First station at Yavdokha, last at the shared board.
const clocks=[[-35,-6],[13,3],[61,-4],[119,5],[168,-6],[216,6],[284,-3]].map(([degrees,rake],i)=>{
 const a=degrees*pi/180,tx=115*cos(a),ty=115*sin(a)
 return {n:i+1,a,tx,ty,grip:a-pi/2,rake:rake*pi/180,
 nearest:fires.map(([x,y],j)=>[hypot(x-840-tx,y-504-ty),j]).sort((a,b)=>a[0]-b[0])[0][1]}
})
const strikeTime=.46
function localPixel(x,y){const q=c.getTransform().transformPoint({x,y});return [q.x,q.y]}
function silver(x,y,a,k,reflect=0,tilt=1,slot=0){
 at(x,y,()=>{
 const d=slot?'pewter':'bowl'
 c.drawImage(images.get(d).im,-200,-240,400,1120)
 if(slot){const {a,b,c:yx,d,e,f}=c.getTransform()
  frame.metal.spoons.push({slot,xy:localPixel(0,-196),matrix:[a,b,yx,d,e,f]})}
 if(reflect>0)alpha(reflect,()=>c.drawImage(images.get('prophecy').im,-200,-240,400,480))
 },a,k*tilt,k)
}
function rimWave(h,z){
 if(z<0||z>=.86||reduced||!fx)return
 c.save();c.beginPath();c.arc(0,0,93,0,TAU);c.clip()
 for(let j=0;j<3;j++){
 let t=(z-j*.079)/.7
 if(t<0||t>=1)continue
 let r=33+t*184
 alpha((1-t)**.81,()=>{
  e(h.tx,h.ty,r+5,r+5,null,'#030e1cc7',6)
  e(h.tx,h.ty,r,r,null,j?'#8fdfecbc':'#d7f3ff',4.2-j)
  e(h.tx,h.ty,r-4,r-4,null,'#f1bd76a4',1.8)
  if(c.globalAlpha>.005)frame.metal.waves.push([r,c.globalAlpha])
 })
 }
 c.restore()
}
function pot(x,y,key){
 const hit=play?.hit||0,t=play?.elapsed||0,slot=clocks[hit-1]
 let mesh=frame.metal={spoons:[],marks:[],flames:[],waves:[]}
 // The falling edge samples the turning point for precisely one presented frame, even at 30 Hz.
 if(hit&&t>=strikeTime&&play.touch===undefined)play.touch=t
 let delta=hit&&t>=strikeTime?t-play.touch:-1
 let n=hit?(delta<0?hit-1:hit):pose.art.spent,last=n===6
 if(delta>=0&&!play.pulsed){
  play.pulsed=true;log('impact',{id:play.to,number:hit,play:play.id,frame:frame.id})
 }
 const kick=delta<0||reduced?0:4.7*sin(delta*68)*Math.exp(-delta*10)
 fires.forEach(([u,v],i)=>{
  let main=slot?.nearest===i,age=delta-(main?0:.065+.013*(i%3))
  let response=age<0||age>.43||reduced||!fx?0:(main?1:.29)*(.56+.44*s(0,.068,age))*(1-s(.08,.43,age))
  flame(u,v,i,response,last)
  if(response>.004){glow(u,v-24,106,'#ffb13e',response*.57);mesh.flames.push([i,response])}
 })
 shadow(x,y,188)
 at(x+(slot?kick*cos(slot.a):0),y+(slot?kick*sin(slot.a):0),()=>{
 for(let i of [-1,1])e(i*132,0,25,36,null,'#1c141a',14)
 pic('pot',0,0,352)
 for(let j=0;j<5;j++)arc(0,0,77+sin(T*1.8+j)*6+j*2,j*1.17,j*1.17+.58,j%2?'#ffd284a3':'#89beccc9',2)
 if(n!==null){
 for(let q of clocks)at(q.tx,q.ty,()=>{
  let spent=q.n<=n
  if(!spent)glow(0,0,last?58:36,last?'#ff3e12':'#ffb133',.96)
  let cell=spent?1:last?2:0
  c.drawImage(images.get('stud').im,cell*112,0,112,128,-23,-25,46,50)
  mesh.marks.push({slot:q.n,spent:cell===1,xy:localPixel(0,0)})
 },q.grip)
 frame.art.spent=mesh.marks.filter(m=>m.spent).length
 }
 if(hit)rimWave(slot,delta)
 if((n!==null&&n<7)||hit===7&&t<1.17){
 let rise=key=='H10'?s(.24,.85):1
 for(let q of clocks){
 if(o.arm&&hit==1&&q.n==1)continue;let active=slot===q,draw=active&&!reduced
 let z=draw?s(.02,.295,t):0,fall=draw?cl((t-.285)/(strikeTime-.285))**2.16:0
 let recoil=delta<0?0:1-Math.exp(-delta*11)*cos(delta*14)
 let alpha7=hit===7?1-s(.87,1.17,t):1
 let gap=(1-rise)*50+30
 let lean=q.rake
 if(draw){
   if(delta<0){gap=(30+40*z)*(1-fall);lean=(q.rake+.28*z)*(1-fall)}
   else {gap=30*recoil;lean=q.rake*recoil-.14*sin(delta*26)*Math.exp(-delta*6)}
 }
 let k=.124*(1+.24*z*(1-fall))
 let r=115+196*k+gap,xx=r*cos(q.a),yy=r*sin(q.a)
 alpha(alpha7,()=>{
 glow(xx-5,yy+7,34,'#0b0709',.86,28)
 if(active&&t>.09&&delta<.35)glow(xx,yy,44,'#ffd491',.31)
 silver(xx,yy,q.grip+lean,k,0,1.08,q.n)
 if(draw&&delta>=0&&delta<.176){
  alpha(1-delta/.176,()=>{glow(q.tx,q.ty,43,'#ffba3a',.91);glow(q.tx,q.ty,15,'#fff2b0',.95)})
 }
 })
 }}
 if(pose.art.gold){
 let q=clocks[6]
 gilt(-30,18,q.tx*1.39,q.ty*1.39,-22,5,-11,-62,1.45)
 glow(-30,18,23,'#ffc335');frame.art.gold=true
 }
 })
}
function hill(key){
 frame.art={spent:null,phase:'gather',gold:false}
 wind(key=='entrance'?windowAt(.24,.86,.18):0)
 let vis=pose.visible,done=pose.art.phase=='complete',body=pose.art.phase=='broken'
 let leaving=q.leave??(key=='H20'?s(.71,.95):0)
 for(let id of vis.filter(x=>x.startsWith('pole'))){
 let [x,y]=mark(id);shadow(x,y,86,32)
 plank(x,y,131,24,.06*sin(x),true)
 for(let a of [-1,1]){plank(x+a*35,y,77,17,a*.99);for(let i=-1;i<2;i++)line('#c39562',3,x+a*29+i*4,y-14,x+a*34+i*4,y+12)}
 }
 if(vis.includes('bucket')){
 let [x,y]=mark('bucket');shadow(x,y,60)
 e(x,y,42,42,grad(x,y-46,x,y+46,'#f3bd72','#70401e','#c89c5b'),'#2c1921',4)
 e(x,y,33,33,radial(x,y,34,'#75c9dc','#abd5d7','#376981','#192e40'),'#613625',3);arc(x,y,37,pi,TAU,'#f2d8ac',4);arc(x+3,y+4,19,0,1.92,'#f9ffef',3);line('#eeddb5',5,x-34,y-11,x+34,y-11);plank(x,y-11,33,9)
 }
 if(vis.includes('pot'))pot(...mark('pot'),key)
 if(frame.art.spent!==null)frame.art.phase='ritual'
 if(done&&!vis.includes('mom')&&frame.art.spent===7)frame.art.phase='complete'
 for(let id of vis){
 if(id=='pot'||id=='bucket'||id.startsWith('pole'))continue
 let [x,y]=mark(id),boy=id.startsWith('boy')
 if(boy&&key=='H02'&&!reduced){x=mix(1400,280,s(0,1));y-=sin(p*pi)*522}
 if(boy&&key=='H10')x+=s(0,.39)*(id=='boy1'?390:-390)
 if(id=='guard')frame.art.phase='guard'
 if(id=='mom'&&body){
 if(q.fall!=null&&q.fall<1){let z=q.fall;alpha(1-z,()=>actor('mom',x,y+6*z,132,.38*z,0));alpha(z,()=>actor('stillMother',x,y,141,.22,0))}else actor('stillMother',x,y,141,.22,0);frame.art.phase='broken';pic('cord',x-24,y+18,18,9,.92);continue}
 let a=id=='w2'?.14*sin(1.8*T):id=='guard'?-.28:id=='w5'?.34:id=='w1'?-.37:0
 if(leaving&&['mom','yav','kat'].includes(id)){let z=q.leave??(id=='yav'?s(.84,.97):leaving);x=mix(x,790,z);y=mix(y,-136,z)}
 if(id=='yav'&&o.arm&&play?.hit===1){heldSpoon(x,y);continue}
 actor(boy?'boy':id,x,y+(id=='guard'?18:id=='w3'?-15:0),({mom:132,kat:143,yav:143,w2:172,w5:165,w1:157,w3:153,w4:149,guard:176}[id]||138),a)
 }
 if(frame.art.spent===6&&vis.includes('kat'))at(919,349,()=>knife(0,0,-2.65,.34),-.1+.04*sin(T*4))
 if(key=='H10')alpha(1-s(.78,1),()=>{for(let i=0;i<15;i++){
 let z=s(.02,.64,p-i*.012),a=i*2.4,r=76+hash(i)*106
 let u=1064+cos(a)*r*z,v=392+sin(a)*r*z-89*sin(z*pi)
 e(u,v,11,10,null,'#732c12',9);e(u,v-2,11,10,null,'#ffc05b',6)}
 })
 if(pose.art.phase=='fight'&&!vis.includes('guard')){
 let t=key=='H03'?s(.08,.85):1
 actor('guard',647+115*t,978-30*t,182+t*42,-.46*t)
 frame.combat.push('guard');frame.art.phase='fight'
 for(let i=0;i<4;i++)line('#b8804a',4,712+i*10,999,686+i*11,1031)}
 if(fx)for(let i=0;i<26;i++){let k=(T*.26+hash(i+19))%1;glow(820+sin(i*87)*62-k*90,480-k*229,14+k*67,'#b0c9cc',.048*(1-k))}
}

function draw(dt){
 if(!ready)return
 let act=play?.key||''
 p=play?play.elapsed/play.duration:1
 pose=q.pose
 if(!reduced){
 T+=dt
 if(pose.art.wheel=='turning'){
 let rate=act=='M13'?s(.49,.8):1;A+=dt*rate*2.86}
 }
 frame={id:++frameId,scene,pixels:[],anchors:[],layers:[],cast:[],combat:[],exits:[],art:{},time:T,angle:A,act,p}
 if(q.sheet==='over'){c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,W,H);c.lineJoin='round';c.lineCap='round';fx=true;story(act);return}
 c.setTransform(rot?-1:1,0,0,rot?-1:1,rot?W:0,rot?H:0);c.lineJoin='round';c.lineCap='round'
 if(scene=='hill')summit()
 else c.drawImage(images.get(o.probe?scene:'riverMoon').im,0,0)
 let original=p
 if(reduced&&play)p=min(.94,floor(p*5)/5+.09)
 fx=o.particles!==false
 if(scene=='hill')assembly(act);else mill(act)
 if(o.visibility){
  c.save();c.fillStyle='#0c1421'
  const cells=o.visibility,unit=layout.grid.cell_px
  for(let [j,row] of cells.entries())for(let [i,f] of row.entries())if(!f)c.fillRect(i*unit,j*unit,unit,unit)
  c.restore()
 }
 
 if(o.markers||o.probe)entryAndExits();else frame.exits=pose.exits
 debug(opt)
 c.setTransform(1,0,0,1,0,0)
 if(!q.quiet)story(act)
 p=original
}

// Arc-length table per lane. Every moving brush, wake, arrow and probe uses sample().
const flowSpeed=118*2.86
const startPath=[[482,978,23],[533,967,42],[598,913,46],[634,847,48],[641,763,49],[641,715,49]]
function streamline(west,lane){
 let path=startPath.concat(west?[[635,674,39],[616,662,26],[582,661,18],[517,665,29],[429,695,33],[348,710,34],[244,703,29]]:[[641,630,49],[641,534,49],[641,422,49],[641,311,48],[635,211,48],[600,157,38],[529,97,24]])
 let pts=[],sum=0
 for(let j=0;j<path.length-1;j++){
  let a=path[max(0,j-1)],b=path[j],d=path[j+1],e=path[min(path.length-1,j+2)]
  for(let k=0;k<48;k++){
   const t=k/48,pt=b.map((v,i)=>v+.5*t*((d[i]-a[i])+t*((2*a[i]-5*v+4*d[i]-e[i])+t*(3*(v-d[i])+e[i]-a[i]))))
   pts.push(pt)
  }
 }
 let nodes=[]
 for(let i=1;i<pts.length-1;i++){
  let [x,y,w]=pts[i],b=pts[i+1],a=pts[i-1],r=Math.atan2(b[1]-a[1],b[0]-a[0]),n=lane*w
  x-=sin(r)*n;y+=cos(r)*n
  let prev=nodes.at(-1)
  if(prev)sum+=hypot(x-prev.x,y-prev.y)
  nodes.push({x,y,d:sum})
 }
 let result=[]
 for(let j=0,k=1;j<sum-1;j++){
  while(nodes[k].d<j)k++
  const a=nodes[k-1],b=nodes[k],u=(j-a.d)/(b.d-a.d)
  result.push([mix(a.x,b.x,u),mix(a.y,b.y,u),Math.atan2(b.y-a.y,b.x-a.x)])
 }
 return result
}
const channels=[0,1].map(w=>Array.from({length:33},(_,i)=>streamline(w,(i-16)/16)))
function sample(table,d){
 const i=max(0,min(table.length-2,floor(d))),u=cl(d-i),a=table[i],b=table[i+1]
 return [mix(a[0],b[0],u),mix(a[1],b[1],u),a[2]]
}
const laneSpeed=i=>flowSpeed*(1-.17*((i-16)/16)**2)
let brushes
function makeBrushes(){
 return Array.from({length:24},(_,j)=>{
  const tex=document.createElement('canvas');tex.width=126;tex.height=34
  const g=tex.getContext('2d',{})
  const foam=j%5===0,dark=j%4===1&&!foam
  for(let k=0;k<(foam?24:9);k++){
   let h=hash(k+18*j),r=hash(7+k*3+j),m=hash(27*k+2*j+12)
   g.lineCap='round';g.strokeStyle=foam?'#e2ffff':dark?'#06223f':k%3?'#80c9df':'#c4f5f5'
   g.globalAlpha=(foam?.37:dark?.21:.26)*(.48+r)
   g.lineWidth=foam?1.4+3*h:k===0?8:1+h*2.6
   let x=8+h*(foam?101:57),y=5+23*m,dx=foam?2+9*r:23+34*r
   g.beginPath();g.moveTo(x,y);g.bezierCurveTo(x+dx*.44,y-5*r,x+dx*.7,y+4*h,x+dx,y+3*r-2);g.stroke()
  }
  return tex
 })
}
let foamLayer
function velocity(a){
 if(!foamLayer){
  let tile=document.createElement('canvas');tile.width=520;tile.height=1000
  foamLayer=tile.getContext('2d',{})
  foamLayer.translate(-214,-48)
 }
 // Clip the painted patch once after the strokes have been accumulated at native scale.
 foamLayer.clearRect(214,48,520,1000)
 const g=foamLayer
 brushes??=makeBrushes()
 frame.gate=a;frame.chips=[]
 for(let w=0;w<=1;w++){
  let opacity=w?a:1-a
  if(opacity<=0)continue
  let lanes=channels[w]
  for(let i=0;i<(w?218:255);i++){
   let lane=1+floor(hash(i+51)*31),tab=lanes[lane]
   let d=(hash(i+17)*tab.length+T*laneSpeed(lane))%tab.length
   let [x,y,r]=sample(tab,d)
   let l=23+hash(i+73)*71,h=5+hash(i+6)*13
   g.save();g.translate(x,y);g.rotate(r)
   g.globalAlpha=.9*opacity*s(0,59,d)*(1-s(tab.length-58,tab.length,d))
   g.drawImage(brushes[i%24],-l/2,-h/2,l,h)
   if(i%11===0){
    g.fillStyle='#dcffffbc'
    for(let j=0;j<5;j++){let a=hash(17*i+j);g.beginPath();g.ellipse(l*.25-j*5,(a-.5)*9,1.4+2.8*a,1.2+a,0,0,TAU);g.fill()}
   }
   g.restore()
  }
 }
 c.drawImage(g.canvas,214,48)
 if(!(o.chips||o.arrows||o.collect))return
 for(let w=0;w<=1;w++){
  let opacity=w?a:1-a
  if(opacity<=0)continue
  let lanes=channels[w]
  if(o.arrows)for(let i of [8,16,24]){
   let tab=lanes[i]
   for(let j=62;j<tab.length-26;j+=112){
    let [x,y,r]=sample(tab,j)
    alpha(opacity,()=>at(x,y,()=>{for(let [col,z] of [['#163346',6],['#acfff3',2.7]])line(col,z,-15,0,15,0,6,-7,15,0,6,7)},r))
   }
  }
  if((o.chips||o.collect)&&(w===Number(a>=.5))){
   // Show only the current destination. Release fresh probes after travel of the gate.
   let phase=q.t+.19
   // In the complete route, let the preceding release clear the fork before each gate swing.
   if(q.route8==="full"){
    const t=q.t,last=t<1.94?-1.1:t<4.86?1.94:t<9.17?4.86:t<12.83?9.17:12.83+3*Math.floor((t-12.83)/3)
    phase=t-last
   }
   if(o.probe)phase=T
   for(let lane of [6,16,26]){
    let tab=lanes[lane]
    const limit=tab.findIndex(([x,y])=>w?x<=272:y<=518)
    let v=laneSpeed(lane),d=(o.probe?phase%2.94:q.route8==='full'?phase:phase%3)*v
    const on=d<limit,passed=tab.slice(0,Math.min(floor(d)+1,limit+1)).some(([x,y])=>w?x<362:y<550)
    const [x,y,r]=sample(tab,min(d,limit))
    frame.chips.push({w,lane,x,y,d:min(d,limit),passed,on})
    if(!o.chips)continue
    let col=lane===16?'#ffdd73':lane<16?'#ffa372':'#bef4b2'
    alpha(1,()=>{
     c.beginPath()
     for(let i=0;i<min(d,limit);i+=5)c.lineTo(...tab[i].slice(0,2))
     stroke(col+'ba',2.3)
     if(on)at(x,y,()=>{line('#332015',9,-9,0,9,0);line(col,5,-9,0,9,0);line('#ffefbe',1.5,-6,-2,8,-2)},r)
    })
   }
  }
 }
}
let turnBase
function drawStream(a){
 c.drawImage(images.get('chute').im,0,0)
 alpha(.77*(1-a),()=>c.drawImage(images.get('sluice').im,0,0))
 if(a)alpha(.77*a,()=>{
  if(!turnBase){
   turnBase=document.createElement('canvas');turnBase.width=772;turnBase.height=1120
   let g=turnBase.getContext('2d',{}),v=g.createLinearGradient(0,610,0,703)
   v.addColorStop(0,'#0000');v.addColorStop(1,'#000')
   g.drawImage(images.get('sluice').im,0,0)
   g.globalCompositeOperation='destination-in';g.fillStyle=v;g.fillRect(0,0,772,1120)
   g.globalCompositeOperation='source-over';g.drawImage(images.get('fork').im,0,0)
  }
  c.drawImage(turnBase,0,0)
 })
 c.save()
 const mask=new Path2D('M422 995 Q421 949 512 922 Q584 899 585 812 L585 682 Q553 680 491 710 Q375 765 245 739 L245 661 Q380 686 472 638 Q552 600 585 600 L585 241 Q580 192 520 163 L478 102 L569 65 Q700 140 698 268 L698 825 Q670 985 522 1021 Z')
 c.clip(mask)
 velocity(a)
 c.restore()
}
function wake(x,y,running){
 const spin=running?(q.rpm??1):0
 const edge=y+123
 for(let i=0;i<32;i++){
  let h=hash(i+61),z=(T*laneSpeed(4+i%24)/115+hash(i+7))%1
  let u=x+(h-.5)*94,v=edge+34-58*z
  alpha(.72*sin(pi*z)*(.75+.23*cos(12*A)),()=>e(u,v,1+hash(i)*2.7,2+h*4,'#deffff'))
 }
 if(spin>0){
  const phase=(A*12/TAU)%1
  alpha(spin*(1-phase),()=>silk('#bff7ff',2.6,x-47,edge+7-21*phase,x-24,edge-21*phase,x+21,edge+15-21*phase,x+46,edge+4-21*phase))
 }
}


function cover(){
 const [x,y]=mark('stone')
 let art=pose.art,open=art.mother=='fallen'&&['exposed','released','undone'].includes(art.knot),f=open?(q.open??1):0
 frame.lid=f
 frame.art.knot=f>.5?art.knot:'covered'
 shadow(x,y,101)
 at(x,y,()=>{
  c.save();c.beginPath();c.roundRect(-76,-66,152,133,3);c.clip()
  c.fillStyle='#130f14';c.fillRect(-77,-68,154,136)
  if(f>0)pic(art.knot==='undone'?'void':art.knot==='released'?'lock':'bound',0,0,167,143)
  let v=65-f*112
  let shade=grad(0,v-1,0,v+18,'#100d12eb','#21151b00')
  c.fillStyle=shade;c.fillRect(-75,v-1,150,21)
  c.restore()
  // The leaf travels north 112 field px. Back boards occlude it in its pocket.
  c.save();c.beginPath();c.roundRect(-88,-78,176,158,3);c.clip()
  let u=-112*f
  c.fillStyle='rgba(25,15,23,.55)';c.fillRect(-78,u-62,150,131)
  c.drawImage(images.get('lid').im,-100,u-100,200,200)
  c.restore()
  line('#381f1bc4',2.6,-78,-76,39,-77,76,-76)
  line('#f4be858a',1.4,-67,-78,-24,-77,19,-78)
  line('#2b1d2197',2,-72,67,-32,66,3,67,72,66)
  line('#ffd09285',1.65,-70,68,-45,68,-36,67,-11,68)
  line('#ffcf8782',1.5,24,68,66,67)
  if(f>0)alpha(f,()=>{line('#261817ce',3,-74,-48,74,-48);line('#f8aa727e',1.2,-71,-49,49,-49)})
 })
 if(art.mother=='shelter'&&art.knot=='released'){
  ripple(386,643,93);pic('lock',386,645,161,96);frame.art.knot='released'
 }
}

// Orthographic, two fixed arm segments and one fixed child transform for the spoon.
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
function poseArm(t,contact=.46){
 const z=t<contact?-1:t-contact
 const up=s(.036,.294,t),fallIn=cl((t-.286)/(.46-.286))**2.25
 let ready=up*(1-fallIn),press=fallIn,hop=0
 if(z>=0){
  hop=sin(min(pi,z*19.8))*(1-s(.05,.16,z))
  press=1-s(.12,.716,z)
  ready=0
 }
 // An apparent lift uses wrist rotation, without changing the utensil or bone lengths.
 let S=[1026,385],target=clocks[0],tx=840+target.tx,ty=504+target.ty
 let a=-2.028+.35*ready-1.46*press+.22*hop
 const scale=.284,lever=(227-9)*scale
 let gx=mix(1031,tx-lever*cos(-3.488),press)-9*ready+4*hop
 let gy=mix(419,ty-lever*sin(-3.488),press)-23*ready-5*hop
 // Solve in 3D, with an elbow pole away from the trunk. The grip is above the shoulder plane on the upstroke.
 const dx=gx-S[0],dy=gy-S[1],dz=23+20*ready+6*hop-5*press
 const D=hypot(dx,dy,dz),l1=38,l2=35
 const off=(D*D+l1*l1-l2*l2)/(2*D),rad=Math.sqrt(l1*l1-off*off)
 const pole=[-1+.99*press,1,-.32],dot=(pole[0]*dx+pole[1]*dy+pole[2]*dz)/D
 const [px,py,pz]=pole.map((a,i)=>a-[dx,dy,dz][i]*dot/D)
 const R=rad/hypot(px,py,pz)
 const ex=S[0]+off*dx/D+px*R,ey=S[1]+off*dy/D+py*R
 const wx=gx+(ex-gx)*.28,wy=gy+(ey-gy)*.28
 const yaw=-.12+.37*press+.27*ready
 return {S,elbow:[ex,ey],wrist:[wx,wy],grip:[gx,gy],a,yaw,scale,dist:D,tip:[tx,ty],z,hop,ready}
}
function brocade(start,end,r,wrist){
 let [x,y]=start,dx=end[0]-x,dy=end[1]-y,L=hypot(dx,dy)
 at(x,y,()=>{
  let shadow=grad(0,-r,0,r,'#461824','#962d40','#802331','#551827','#371728')
  c.beginPath();c.moveTo(-3,-r);c.bezierCurveTo(L*.41,-r*1.22,L*.94,-r*.99,L+3,-r*.81)
  c.bezierCurveTo(L+10,-r*.39,L+9,r*.57,L,r*.79)
  c.bezierCurveTo(L*.52,r*1.11,-10,r*1.36,-10,1);c.quadraticCurveTo(-11,-r*.82,-3,-r)
  c.fillStyle=shadow;c.fill()
  for(let j=0;j<4;j++){
   let u=j*5.6
   silk('#45101eb2',1.8,u+1,-r*.85,u+8,-4,u,3,u+8,r*.65)
   silk(j==1?'#ec8174ae':'#ce676a8c',1.15,u+3,-r*.78,u+6,-5,u+4,3,u+9,r*.56)
  }
  if(wrist){
   e(L-2,0,5,r*.94,grad(0,-r,0,r,'#9b6645','#ffe5a5','#ce9871','#7b4832'))
   e(L+1,0,4,r*.75,'#532227')
   arc(L,-.2,7,2.38,3.86,'#fff3bb',1.1)
  }
 },Math.atan2(dy,dx))
}
function heldSpoon(x,y){
 dancer??=makeDancer()
 const arm=poseArm(play.elapsed,play.touch??.46),{S,elbow,wrist,grip:[gx,gy],a,yaw,scale:k,tip,z,ready,hop}=arm
 let w=359*143/380
 shadow(x,y,w*.74,143*.68)
 frame.cast.push('yav')
 let [ox,oy]=[x-w/2,y-71.5]
 c.drawImage(dancer.body,ox,oy,w,143)
 glow(elbow[0]-3,elbow[1]+8,30,'#160f1a',.66,18)
 brocade(S,elbow,14,false)
 c.drawImage(dancer.face,ox,oy,w,143)
 brocade(elbow,wrist,11,true)
 let angle=a+pi/2
 const point=(u,v)=>{let m=c.getTransform();return [m.a*u+m.c*v+m.e,m.b*u+m.d*v+m.f]}
 at(gx,gy,()=>{
  e(1,0,10.2,9.5,grad(0,-9,0,9,'#b66744','#e4ae7b','#7c3e31'))
  e(-5,-5,6,4.2,'#cf8c64','#824732',.8,-.7)
 },yaw)
 at(gx,gy,()=>{
  let lift=ready+hop*.4
  glow(0,-167,83,'#0b0812',.63,81)
  c.drawImage(images.get('pewter').im,-50,-227,100,280)
  line('#f2c183',8,0,-100,0,44)
  line('#fff3db',1.9,-2,-102,-2,44)
  e(8+17*sin(a*2),-165+lift*7,8,17,'#fffce6a0',null,1,-.4)
  arm.edge=point(0,9-227);arm.handle=point(0,0)
  frame.metal.spoons.push({slot:1,xy:arm.edge})
 },angle,k)
 at(gx,gy,()=>{
  c.drawImage(dancer.hand,-93,-261,359,380)
  arm.fingers=point(.8,.5)
 },yaw-.14,143/380)
 arm.foot=[ox+132*143/380,oy+365*143/380]
 frame.arm=arm
 if(z>=0&&z<.176)alpha(1-z/.176,()=>{glow(...tip,39,'#ffba3a',.79);glow(...tip,13,'#fffbd5',.98)})
}


 let plant
function rearFrame(){
 for(let x of [510,778]){
  glow(x,322,57,'#061325',.84,154)
  at(x,307,()=>{
   let im=images.get('charBlock').im
   for(let i=-1;i<=1;i++)c.drawImage(im,im.width*.31,im.height*.32,.39*im.width,.14*im.height,-70,15*i-8,141,16)
  },pi/2)
 }
}
function works(){
 plant??=machine(images.get('charBlock').im,o.renew)
 const x=o.probe?o.bulb:443,y=374,lit=o.lit!==false
 plant(c,o.probe===1,frame.gate,x,y,lit,pose.visible.includes('lever'),frame.angle,T)
 if(o.probe){
 shadow(x,y,21,12);pic('lampGold',x,y-7,35,58)
 if(lit){glow(x,y,41,'#ff9436',.62);glow(x,y,15,'#fff6c4',1,18)}
 }
}
function waterman(x,y){
 frame.cast.push('pool')
 glow(x-8,y+27,132,'#082941',.86,76)
 pic('Mpool',x-12,y+6,165,137,.041)
 glow(x-16,y+56,105,'#164661',.62,45)
 for(let i=0;i<8;i++){
  let yy=y+44+i*4
  alpha(.055+i*.054,()=>c.drawImage(images.get('riverMoon').im,853+7*sin(T*1.7+i),503+i*6,141,6,x-82,yy,148,4))
 }
 for(let i=0;i<17;i++){
  let a=hash(i)*2-1,v=hash(i+14)
  glow(x+a*73-14,y+65+11*v+3*sin(T*2+i),10+v*15,'#87bfd3',.26,1+v*2)
 }
 for(let j of [0,1,2])pic('sedge',x-126+17*j,y+72+7*j,83-j*11,67-j*6,.14*j)
}
function wetWalk(){
 c.save()
 c.clip(new Path2D('M761 843 Q810 821 862 841 L912 856 890 887 940 912 952 949 931 1001 934 1082 866 1110 789 1098 776 1033 808 986 780 938 794 903Z'))
 for(let j=0;j<39;j++){
  const x=856+48*cos(2*j)+12*sin(j+T),y=847+j*7.1,v=hash(j+81)
  glow(x,y,53+v*69,'#69cbd9',.14+v*.2,6+v*18)
  glow(x+18,y-2,35+21*v,'#c6f4ff',.17,2.3)
 }
 for(let j=0;j<65;j++){
  let y=832+j*4.45,x=852+31*sin(j*.142)+8*sin(j*.47+T*1.74)
  if(sin(y*.177+2)<-.69||hash(j)<.095)continue
  glow(x,y,12,'#3e1c32',.82,5)
  glow(x+1,y,7,'#f34528',.87,4.4)
  if(hash(j+4)>.57)glow(x+4,y-1,9,'#ffbf83',.61,1.6)
 }
 c.restore()
}
function lamps(hidden){
 for(let [x,y,k,a,r] of [[443,374,'lit',.63,225],[1310,240,'jetty',.79,271],[1087,551,'south',.52,185],[759,842,'path',.62,178]]){
  const on=o[k]!==false,f=on?a*(.97+.035*sin(5.2*T+x)+.023*sin(9*T)):0
  if(on){
   c.save()
   if(k==='lit'){c.clip(new Path2D('M200 145 L469 198 483 390 464 573 330 666 166 573Z'))}
   if(x==1310)c.clip(new Path2D('M1018 122 L1168 66 1474 93 1551 565 1114 568 1130 400 1175 324 1160 266 1044 275Z'))
   if(k==='path')c.clip(new Path2D('M716 804L967 799 998 1050H750Z'))
   c.globalCompositeOperation='screen'
   glow(x,y,r,'#f88730',f*(k==='lit'?.21:.61),r*.83)
   for(let i=0;i<7;i++)glow(x+12*cos(i*67),y+i*12,51+sin(i)*20,'#ffbd60',f*(1-i/8)*.2,5)
   c.restore()
  }
  glow(x-3,y+14,48,'#100d13',.97,18)
  pic('lampGold',x,y-7,36,59)
  if(on){
   glow(x,y,63,'#ff8117',f)
   glow(x,y,18,'#ffc33f',1,23);glow(x,y,9,'#fff5c8',1,15)
   for(let i=0;i<3;i++)glow(x-5+5*i,y,4,'#fff6b6',.97,11)
  }
 }
}
function downpour(v){
 if(!v)return
 for(let i=0;i<4;i++){
  c.beginPath()
  for(let j=0;j<64*v;j++){
   let h=i*81+j,u=hash(h*7),y=(hash(h+75)*1245+T*(750+97*i))%1245-65,x=(1768+hash(h)*1681-y*.23)%1672-38
   let d=12+u*16+3*i
   c.moveTo(x,y);c.lineTo(x-d*.23,y+d)
  }
  stroke(['#b2d7fd2a','#c9edff38','#7eb2d439','#e0f6ff4a'][i],1.13+i*.22)
 }
 for(let i=0;i<58*v;i++){
  let a=hash(i+72),x=182+1210*hash(i+122),y=260+825*hash(i*2+12),t=(T*(1.06+a)+hash(i+53))%1
  if(x>467&&x<855&&y<515)continue
  alpha((1-t)*.38,()=>at(x,y,()=>{c.scale(1,.52);arc(0,0,3+t*(6+16*a),a*5,a*5+4,'#d2fcff',1.9)}))
 }
 for(let i=0;i<21*v;i++){
  let x=i>11?1062+hash(i)*255:176+hash(i)*269,h=i>11?186:344,k=(T*(.73+hash(i))+hash(i*2+1))%1
  if(k<.76)glow(x-6*k,h+k*k*101,2.6,'#cdedff',.78,4+12*k)
  else glow(x-4,h+59,19*(k-.76)*4,'#bde6ff',(1-k)*2.7,3)
 }
}
let basalt
function summit(){
 if(!basalt){
  basalt=document.createElement('canvas');basalt.width=W;basalt.height=H
  const g=basalt.getContext('2d'),rock=images.get('ridge').im
  g.drawImage(rock,0,0)
  // Reuse unlit relief for the seven footprints of D6 campfires, with feathered edges.
  let field=g.getImageData(0,0,W,H),out=field.data,ref=out.slice()
  for(let y=0;y<H;y++)for(let x=0;x<W;x++){
   let index=(y*W+x)*4,dx=x-824,dy=y-498
   let ratio=Math.sqrt(dx*dx+dy*dy),u=dx*.003,v=dy*.003
   let n=ref[index]*.35+ref[index+1]*.53+ref[index+2]*.12
   let r=(x*153.36+y*133.37)%17
   let i=(floor(425+(y%137)+7*sin(x*.04))*W+floor(761+(x%136)+7*sin(y*.03)))*4
   let w=ref[i]*.43+ref[i+1]*.57
   let f=cl((ref[index]-ref[index+2]+29)/86)*s(135,228,ratio)*(1-s(530,680,ratio))
   let m=1-s(493,699,ratio),t=m*.8
   let k=mix(n,w*.72,f)*(.84+.113*u-.16*v)+r*.15
   out[index]=mix(ref[index]*.86,k*.79,t)
   out[index+1]=mix(ref[index+1]*.91,k*.91,t)
   out[index+2]=mix(ref[index+2],k*1.048+8,t)
  }
  g.putImageData(field,0,0)
  for(let [x,y] of [[404,475],[502,737],[653,321],[988,247],[1198,480],[1168,765],[805,817]]){
   let p=g.createRadialGradient(x,y,34,x,y,155);p.addColorStop(0,'#142033a2');p.addColorStop(1,'#13203300')
   g.fillStyle=p;g.fillRect(x-166,y-166,332,332)
  }
  for(let i=0;i<87;i++){
   let a=i*2.4,r=i<25?220+hash(i)*42:391+hash(i*2)*137,k=i<25?105+73*hash(34*i):47+102*hash(i+34)
   let x=824+r*cos(a),y=508+sin(a)*r*.87
   if(y>890&&x<810&&x>478)continue
   g.save();g.translate(x,y);g.rotate(a+.45);g.globalAlpha=i<25?.54:.31
   g.drawImage(images.get('grit').im,-k/2,-k*.33,k,k*.66);g.restore()
  }
 }
 c.drawImage(basalt,0,0);if(o.moon===false){c.fillStyle='#050b2577';c.fillRect(0,0,W,H)}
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
 ['kat','Lkat',139,0,0,'',1,17,-10]]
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
let POT9S=.274
const STAND9=[-26,15,62,116,164,211,269].map(a=>[840+291*Math.cos(a*Math.PI/180),504+291*Math.sin(a*Math.PI/180)])
const clamp9=(v,a,b)=>v<a?a:v>b?b:v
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
const RITE9=['kat','yav','mom','w1','w2','w3','w4','w5','pot','bucket']
function assembly(key){
 let v=pose.visible,phase=pose.art.phase,hit=play?.hit||0,age=(play?.elapsed||0)-.46
 let n=hit?hit-Number(age<0):+pose.art.spent||0,stopped=n===7&&phase==='struck'
 const wind=stopped?1-s(0,.24,hit?age:1):1
 const t=o.env!==false?T:0
 frame.art={phase,spent:n,gold:!!pose.art.gold};frame.rigs=[]
 if(q.whole)swayingGrass(wind)
 let given=v.filter(k=>RITE9.includes(k)&&!(k==='kat'&&q.katLeave!=null||q.leave&&['mom','yav','kat'].includes(k)||k==='mom'&&(phase==='broken'||q.fall!=null)))
 let brought=q.ritual&&(hit||q.whole)?q.ritual(c,hit,age+.46,given,+pose.art.spent||0):null
 if(brought){frame.way=brought.way;if(brought.thread&&(q.quiet||!['jerk','HW','HG'].includes(key)))gilt(...brought.thread,1.45);v=v.filter(k=>!given.includes(k))}
 if(!brought&&!q.whole)swayingGrass(wind)
 let people=[],lying=null
 for(let [i,[id,k,h,sx,sy,ink,flip,dx,dy]] of rosters.entries()){
  if(!v.includes(id))continue
  let [x,y]=mark(id),z=id==='kat'&&q.katLeave!=null?q.katLeave:['mom','yav','kat'].includes(id)?q.leave||0:0
  if(q.whole&&i<7){x=STAND9[i][0]-sx-dx;y=STAND9[i][1]-sy-dy}
   x=mix(x+dx,791+dx,z);y=mix(y+dy,-146,z)
  if(id==='mom'&&phase==='broken'&&q.fall!==0&&!(q.fall<1)){lying=[x,y];continue}
  let {tex,sil}=figure(id,k)
  let w=h*tex.width/tex.height
  let lean9=0;if(hit===i+1){let te=age+.46,far=clamp9(hypot(840-x,504-y)-172,14,58),g9=Math.atan2(504-y,840-x);lean9=s(.05,.43,te)*(1-s(.24,.80,age));x+=far*lean9*cos(g9);y+=far*lean9*sin(g9)}people.push({i,id,k,w,h,x,y,sx,sy,ink,flip,tex,sil,z,lean:lean9*.10*Math.sign(840-x)*(y>560?.55:1)})
 }
 let marks=rosters.slice(0,7).map(([id,k,h,sx,sy,col,f,dx,dy],i)=>{
  let [x,y]=xy[id],a=q.whole?Math.atan2(STAND9[i][1]-504,STAND9[i][0]-840):Math.atan2(y+dy+sy-504,x+dx+sx-840)
  return {a,x:840+184*POT9S*cos(a),y:504+184*POT9S*sin(a)}
 })
 if(v.includes('pot')){
  mark('pot')
  glow(834,514,150,'#060a13',1,142);glow(840,508,118,'#05081a',.99,108)
  if(o.ember!==false)embers8()
  pic('sacred',840,504,399*POT9S,402*POT9S)
  c.save();c.beginPath();c.arc(840,504,42,0,TAU);c.clip();c.globalCompositeOperation='screen'
  for(let j=0;j<7;j++){let a=marks[j].a,X=840+30*cos(a),Y=504+30*sin(a)+1.4*sin(3*t+j),w=people[j];if(w)at(X,Y,()=>{c.globalAlpha=.31;c.drawImage(w.tex,-6,-10,12,25)},a+pi*.5)}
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
  if(pose.art.gold&&v.includes('mom'))gilt(810,522,878,376,818,509,829,442,1.45)
 }
 if(v.includes('bucket')){let [x,y]=mark('bucket');shadow(x,y,47,36);pic('Lbucket',x,y,66)}
 for(let id of v.filter(k=>k.startsWith('pole')||k.startsWith('boy')||k==='guard')){
  let [x,y]=mark(id)
  let k9=play?.key,p9=play?cl(play.elapsed/play.duration):1,z=1,a=id=='guard'?0:.13
  if(k9==='H01'&&(id==='guard'||id.startsWith('pole'))){// убирает лапу, поворачивается и сгребает жерди в сторону
   let m=s(id==='guard'?.05:.12+.08*(x%3),.93,p9),side=id==='guard'?-1:x<647?-1:1
   x+=side*(id==='guard'?196:120)*m;y+=(id==='guard'?64:30)*m;a+=id==='guard'?-.42*sin(pi*m):side*1.1*m;z=1-s(.74,1,p9)}
  if(id==='boy2'&&k9==='H02'&&p9<1){let m=s(0,1,p9),h=sin(p9*pi);// высота видна по отставшей тени, а не по скольжению
   x=mix(1400,x,m);let g=y;y-=h*430;glow(x-h*30,g+34,46+22*h,'#070b18',.8-.45*h,24);a=-.34*cos(p9*pi);z=1
   alpha(z,()=>pic('boy',x,y,115*(1+.2*h),115*(1+.2*h)*.92,a));continue}
  if(id.startsWith('boy')&&k9==='H10'){let m=s(0,.39,p9);x+=(id=='boy1'?390:-390)*m;z=1-s(.25,.39,p9)}
  if(id.startsWith('pole'))alpha(z,()=>pic('beam',x,y,136,59,a))
  else alpha(z,()=>actor(id=='guard'?'guard':'boy',x,y,id=='guard'?152:115,id=='guard'?a:0))
 }
 if(phase==='fight'&&!v.includes('guard')){
  let on=play?.key==='H03',p9=on?cl(play.elapsed/play.duration):1,r=on?s(.30,.72,p9):1
  if(on)for(let [i,[u,w]] of [[391,952],[503,952],[616,952],[784,952],[896,952],[1008,952]].entries()){// одна жердь за другой летит в темноту
   let m=cl((p9-.04-i*.055)/.30);if(m>=1)continue
   let d=i%2?1:-1;alpha(1-m**3,()=>pic('beam',u+d*330*m,w-190*sin(m*pi*.8)+160*m*m,136,59,.13+d*m*5.2))}
  let hop=sin(pi*cl((p9-.30)/.42))*(on?1:0)
  glow(647+115*r,978+58,92,'#070b18',.85,34)
  actor('guard',647+115*r,978-30*r-34*hop,152+66*r,-.46*r)
  for(let i=0;i<4;i++)alpha(r,()=>line('#b8804a',4,712+i*10,999,686+i*11,1031))
  frame.combat?.push('guard')
 }
 if(play?.key==='H10'){let p9=cl(play.elapsed/play.duration),[bx,by]=q.whole?[1120,399]:mark('yav')
  alpha(1-s(.78,1,p9),()=>{for(let i=0;i<15;i++){let z=s(.02,.64,p9-i*.012),a=i*2.4,r=70+hash(i)*106,u=bx+cos(a)*r*z,w=by+30+sin(a)*r*z*.8-89*sin(z*pi)
   if(z<=0)continue
   glow(u,by+36+sin(a)*r*z*.8,13,'#070b18',.7,7)
   e(u,w,11,10,null,'#5a230e',9);e(u,w-1.5,11,10,null,'#e8a64a',6);e(u-1,w-3,10,8,null,'#ffd98f',1.6)}})
 }
 if(!o.publicOnly||v.includes('kat'))alpha(q.whole?.34:.41,()=>q.whole?pic('trace',944,331,44,41,-.08):pic('trace',819,284,52,56,-.08))
 for(let a of people){
  let {id,x,y,w,h,sil,flip}=a
  if(id==='kat'&&q.kat)continue
  glow(x,y+h*.38,w*.98,'#080d1f',.97,h*.23)
  if(o.moon===false)continue
  let kat=id==='kat',progress=hit?(hit-1)+s(hit===1?.13:0,.69,age):n
  let advance=kat&&pose.visible.includes('mom')?cl(progress/6):0
  let toX=kat?mix(x+108,711,advance):x-124,toY=kat?mix(y-105,123,advance):y-121
  if(kat)frame.shadow=[toX,toY,advance]
  let dx=toX-x,dy=toY-y-h*.44,d=hypot(dx,dy)
  at(x,y+h*.44,()=>{c.globalAlpha=kat?.83:.46;c.drawImage(sil,-w*.60,-d,w*1.2,d+9)},Math.atan2(dy,dx)+pi/2,flip,1)
 }
 if(v.includes('mom')&&v.includes('kat')&&!q.leave&&!q.whole){
  glow(902,312,112,'#171022',.81,22)
  at(903,307,()=>{c.transform(1,.03,0,1,0,0);pic('clothRed',0,0,153,36)},-.08)
 }
 if(q.kat)for(let {id,x,y,h} of people)if(id==='kat')q.kat(c,x,y+.44*h,min(6,hit?hit-Number(age<0):n))
 if(lying)actor('stillMother',...lying,127,.23,0)
 for(let a of people){
  const {x,y,w,h,id,tex,i,flip}=a
  frame.cast.push(id)
  if(id==='kat'&&q.kat)continue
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
  if(i<7&&pose.visible.includes('pot')&&fade===0)held8(a,marks[i],hit===i+1?age+.46:-1)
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
 images={get:k=>{const im=bank[k];if(!im)throw Error('Missing layer '+k);return {im}}}
 let frameId=0,opt={},afterDraw=null
 'use strict'
function art(k,x=784,y=548,w=1040,a=1,angle=0,h){
 if(a<=.001)return
 frame.layers.push(k)
 alpha(a,()=>{glow(x,y,w*.63,'#08121c',.96,w*.5);pic(k,x,y,w,h,angle)})
}
function vision(k,a,b,shift=0,w=1060){
 let t=s(a,b)
 art(k,784+shift*(t-.5),552-8*sin(t*pi),w,windowAt(a,b,min(.05,(b-a)*.25)))
}
function knife(x,y,ang,z=1){
 at(x,y,()=>c.drawImage(images.get('knife').im,-84,-412,168,636),ang,z*.544)
}
function reflection(key){
 let knock=key=='knock',smooth=key=='look3_0',high=key=='look4_0'
 let f=windowAt(0,1,.09)
 alpha(f,()=>{
 glow(784,544,796,'#020d18',1,599)
 e(784,544,572,357,radial(784,544,562,'#1e4255','#122331','#080915ed'),'#80532c',11)
 e(784,544,579,365,null,'#e8bc79',3)
 for(let i of [-1,1]){
 at(784,548,()=>{
 let z=smooth?0:sin(T*2.42)
 pic(key=='look1_0'?'sleep':'hand',-228,0,480,496+z*3)
 if(!smooth){
 for(let j=0;j<8;j++){let v=j*55-193+5*sin(T+j)
 silk('#97efff30',2,-455,v,-346,v+11,-141,v-8,-14,v+1)}
 }
 if(high){
 let fall=55*s(.18,.6)
 at(-265,-216+fall,()=>{
 path([-134,-186,-38,-144,-8,-22,30,6,36,31,27,59,-13,50,-59,10],'#080919de')
 for(let j=0;j<4;j++)line('#0b101bef',15,-19+j*11,17,-12+j*11,48,2+j*11,51)
 line('#ffebc8',5,20,31,87,4);glow(89,5,25,'#feecb4',.87)
 },-.27)}
 },0,i,1)}
 line('#aed3dc',2,784,233,772,405,790,491,778,584,792,718,782,850)
 if(knock)for(let [start,x,force] of [[.12,784,1],[.1762,784,1],[.3283,366,.54],[.4453,1202,1],[.5015,1202,1]].filter(k=>!q.mute||k[1]===784)){
 let z=cl((p-start)/.19);if(!z||z>=1)continue
 alpha((1-z)*force,()=>{
 glow(x,563,84,'#ede1b2',.83)
 for(let j=0;j<3;j++)e(x,563,12+z*force*(220-j*51),12+z*force*(220-j*51),null,'#f7ffff',5-j)})
 }
 })
}
function gilt(x,y,ex,ey,cx,cy,dx,dy,w=4){
 // A twist catching the fire on the upper surface.
 // Solid twisted core and a thin ridge avoid a first-use gradient stall.
 silk('#47200990',w*2,x,y+1,cx,cy+2,dx,dy+2,ex,ey+1)
 silk('#cc7c25',w*1.23,x,y,cx,cy,dx,dy,ex,ey)
 silk('#fff0a5',w*.73,x,y-.66,cx,cy-.66,dx,dy-.66,ex,ey-.66)
 for(let i=0;i<5;i++){
  let t=(T*.46+.2*i)%1,l=1-t
  glow(x*l**3+3*l*l*t*cx+3*l*t*t*dx+t**3*ex,y*l**3+3*l*l*t*cy+3*l*t*t*dy+t**3*ey,w*4,'#ffe085',.72)
 }
}
function refract(name,x,y,width,h,v,tm){
 let src=images.get(name).im;frame.layers.push('surface-'+name)
 let n=Math.round(h/2)
 if(v<.002)c.drawImage(src,x-width/2,y-h/2,width,h)
 else for(let i=0;i<n;i++){
 let k=i/n,amp=v*(.21+Math.exp(-((k-.94*tm)**2)/.029))
 let off=amp*(6.8*sin(k*54-tm*32)+4.9*sin(k*29+7*tm)+2.4*sin(k*87-tm*23))
 let d=amp*(1.9*sin(k*47-tm*30)+sin(k*61-tm*12))
 let r=Math.round(y-h/2+k*h),b=Math.round(y-h/2+(i+1)/n*h)
 c.drawImage(src,0,max(0,k*src.height+d),src.width,src.height/n,x-width/2+off,r,width,b-r)
 }
 c.save();c.globalCompositeOperation='screen'
 alpha(.68*v,()=>pic('caustic',x+31*sin(3*tm),y-92+168*tm,width*(.58+tm*.56),h*(.42+.67*tm)))
 c.restore()
}
function gild(key){
 let wash=key=='HW',jerk=key=='jerk',z=wash?s(.22,.71):jerk?windowAt(.08,.58,.18):0
 let u=key=='HG'?s(.24,.38):1
 alpha(u,()=>{
 glow(682,524,603,'#061322',.9,517)
 let flow=wash?windowAt(.09,.9,.13):0
 alpha(1-s(.84,1,z),()=>refract('sleep',671,530,692,692,flow,p))
 alpha(z,()=>refract('turn',671-69*z,531,692,692,flow,p))
 let bob=jerk?windowAt(.38,.57,.082):0
 let right=1101+bob*24,high=479+9*sin(T*2.7)
 glow(right,high,206,'#0b111c',.85)
 silver(right,high,-.3-.06*sin(4*p),.67,0,.98+.04*cos(T*2))
 let reach=key=='HG'?s(.371,.712):1
 alpha(1-(wash?s(.31,.59):0),()=>{
 let sx=621-54*z,sy=527
 let xx=mix(sx,right-34,reach),yy=mix(sy,high+21,reach)
 let bend=reach*(1-bob)
 if(reach>0)gilt(sx,sy,xx,yy,mix(sx,xx,.27),sy+bend*(112+26*sin(T*3)),mix(sx,xx,.72),yy-98*bend,4.7)
 glow(xx,yy,52,'#ffb73a',.91)
 })
 if(wash&&flow)alpha(flow,()=>{
 for(let j=0;j<68;j++){
 let t=cl((p-.14-.29*hash(j))/.35)
 if(t>0&&t<1)glow(555+hash(13+j)*490+sin(7*t+j)*24,540+85*t*t-56*hash(j+3),2+7*hash(j+10),j%4?'#dceefa':'#ffe899',1-t)}
 })
 })
}
function wrist(){
 let a=.507,b=.759,t=s(a,b),w=1060,f=windowAt(a,b,.05)
 if(!f)return
 // The wrist and the front turns share the local coordinates of the painted plate.
 at(784+37*(t-.5),552-8*sin(t*pi),()=>{
  art('burden',0,0,w,f)
  alpha(f*s(.524,.575),()=>{
   let pull=s(.54,.691),width=mix(123,98,pull)
   at(-182,(-57+17*pull),()=>{
    glow(0,7,width*.49,'#2f0709',.61,18)
    pic('cord',0,0,width,width*.59)
   },-.222)
  })
 })
}
function rite(key){
 let bad=key!='H20'
 vision(bad?'turn':'awake',.139,.289,-56,734)
 if(bad)ripple(782,529,298,windowAt(.159,.28))
 vision('blade',.235,.438,49)
 if(!bad){
 glow(784,543,686,'#030616',windowAt(.394,.52,.055),492)
 vision('grip',.451,.771,-67)
 alpha(windowAt(.735,.976,.055),()=>{
 let z=s(.74,.956)
 glow(764,533,603,'#09131d',.94,654)
 glow(544,726,392,'#612718',.44,450)
 let angle=.41-.19*z,open=s(.775,.852)*(1-s(.905,.977))
 at(783+36*z,429+34*z,()=>{
 silver(0,0,0,1.43,open,.84+.18*sin(pi*z))
 c.save();c.globalCompositeOperation='screen'
 glow(-173+33*z,-41+z*72,39,'#ffae46',.59,97);c.restore()
 },angle)
 })}else{
 vision('unclench',.394,.567,28)
 let z=cl((p-.389)/.181)
 alpha(windowAt(.391,.566,.028),()=>knife(578+z*61,639+118*z+z*z*527,-.399-1.42*z-.58*z*z,1.72-.49*z))
 wrist()
 vision('fall',.704,.956,28)
 }
}
function ring(x,y,mass,a,t,hand){
 at(x,y,()=>{
 let damp=.018*s(.25,.36)+.152*windowAt(.26,.86,.17)
 glow(0,181,189,'#061219',.86,242)
 pic('keyring',0,0,236)
 for(let i of [-1,1,0]){
 let angle=-i*.34+sin(21*t+i*1.41)*damp-.57*a
 at(i*56,i?49:71,()=>{pic('ward',0,146,152,358)},angle)
 }
 if(hand>0)alpha(hand,()=>{
 c.save()
 // Painted forefinger in front of the upper rim.
 c.beginPath();c.moveTo(-64,-94);c.bezierCurveTo(-62,-58,-31,-15,2,16)
 c.bezierCurveTo(23,-17,1,-57,-11,-100);c.closePath();c.clip()
 c.drawImage(images.get('keys').im,-370,-318,736,736);c.restore()
 })
 },a,mass*(1-.09*sin(t*pi)),mass)
}
function offer(w){
 // Dissolve the painted teeth into the moving wards separately from the fingers.
 let plate=images.get('keys')
 if(!plate.hand){
  let m=plate.hand=document.createElement('canvas'),g=m.getContext('2d')
  m.width=m.height=736;g.drawImage(plate.im,0,0)
  let v=g.createRadialGradient(368,580,207,368,580,317)
  v.addColorStop(0,'#000');v.addColorStop(1,'#0000')
  g.globalCompositeOperation='destination-out';g.fillStyle=v;g.fillRect(0,0,736,736)
 }
 let f=windowAt(0,.307,.083),u=s(.205,.221)
 alpha(f,()=>{
   glow(782,506,w*.63,'#08121c',.96,w*.5)
   frame.layers.push('keys')
   if(u<1)alpha(1-u,()=>pic('keys',782,506,w))
   if(u>0)alpha(u,()=>c.drawImage(plate.hand,782-w/2,506-w/2,w,w))
 })
}
function contract(key){
 let live=s(.202,.221)*(1-s(.899,.964)),u=key=='M17'?0:s(.46,.764)
 let pickup=s(.268,.443),d=sin(u*pi),a=-.16*sin(pickup*TAU)+.2*sin(u*TAU)
 let k=mix(784,548,pickup)+u*486,b=447+93*pickup-d*(key=='M19'?269:114)
 let w=876
 if(p<.307)offer(w)
 art('katAir',521,473,562,windowAt(.214,.967,.073))
 art('fedAir',1042,473,562,windowAt(.21,.468,.083))
 art('fedEase',1042,473,562,windowAt(.407,.967,.078))
 if(key=='M19'&&p>.69)art('gateClose',518,641,323,windowAt(.694,.952,.06))
 alpha(live,()=>ring(k,b,mix(1.19,.86,pickup),a,p,1-s(.224,.268)))
}
function yarn(which,degree,w){
 let cols=which=='a'||which=='b'?4:6,size=which=='a'||which=='b'?14:36
 let value=cl(degree)*size,i=floor(value)
 function layer(n){
 if(!n){pic('bound',0,0,w);return}
 let img=images.get('yarn-'+which).im
 c.drawImage(img,(n-1)%cols*680,floor((n-1)/cols)*544,680,544,-w/2,-.4*w,w,w*.8)
 }
 layer(i)
 if(i<size&&value>i)alpha(value-i,()=>layer(i+1))
 frame.layers.push(which+'·'+i)
}
function tangle(key){
 let tryA=key=='ta',tryB=key=='tb',ok=key=='M23',bad=key=='M24',test=tryA||tryB
 let tens=test?windowAt(.093,.89,.208):0,part=bad?s(.035,.39):0,off=ok?s(.079,.625):0
 let u=test?windowAt(.174,.892,.142):0
 alpha((ok||bad?1-s(bad?.369:.609,bad?.498:.749):1),()=>{
 at(784-u*232,543,()=>{
 glow(0,0,619,'#06141d',.96,490)
 if(test||bad||ok)yarn(test?(tryA?'a':'b'):ok?'free':'split',tens||part||off,1090-256*u)
 else art('bound',0,0,1090)
 if(off>.77)alpha(windowAt(.47,.697,.065),()=>pic('caustic',-381,234,342,216))
 })})
 if(test){
 let f=windowAt(.29,.728,.101)
 art(tryA?'fedAir':'katAir',1091,514,636,u*(1-f))
 art(tryA?'fedEase':'katGasp',1091,514,636,u*f)
 for(let i=0;i<4;i++){let z=(i/4+T*1.08)%1
 alpha(u*f*(1-z),()=>glow(1130+z*155,500-79*z,39+z*62,tryA?'#bae8ed':'#963332',tryA?.62:.19))}
 }
 if(ok)for(let i of [-1,1])art(i<0?'fedEase':'katAir',784+i*236,523,625,windowAt(.675,.985))
 if(bad){
 vision('child',.402,.677,0,789);vision('loose',.62,.993,0,1040)
 alpha(windowAt(.672,.97,.04),()=>glow(743+44*sin(T*5),724,116,'#f59638',.18,49))
 }
}
function storyBig(k){
 if(!play)return
 frame.layers.push('time:'+k)
 let opacity=windowAt(0,1,.058)
 alpha(opacity,()=>{
 if(k=='entrance'){
 vision('bear',0,.385,41);vision('low',.29,.556,15);vision('watch',.467,.789,-47);vision('head',.717,1,0,938)
 for(let i=0;i<9;i++){let z=(T*.68+i*.11)%1
 alpha((1-z)*windowAt(.194,.532),()=>glow(863-z*116,552+32*sin(i)-z*72,16+z*76,'#c2edef',.3))}
 for(let i=0;i<32;i++){let x=379+hash(i)*802,l=sin(T*4.8+i)*24+63*windowAt(.254,.59,.11)
 silk(i%2?'#b19b55b8':'#8eb7a2aa',3,x,861,x+7,812,x-l,805,x-28-l,791-62*hash(i+5))}
 }
 if(k.startsWith('look')||k=='knock')reflection(k)
 if(['HG','jerk','HW'].includes(k))gild(k)
 if(['H20','H21','H22'].includes(k))rite(k)
 if(k=='M00'||k=='M01'){
 vision('waterman',.066,.592,-43)
 vision('waterroot',.497,.99,37)
 ripple(780,746,347,.73)}
 if(k=='M14'){
 vision('past',0,.39,-68)
 vision('bend',.318,.546,62)
 vision('lift',.49,.82,-45)
 alpha(windowAt(.66,.856,.04),()=>{art('fedEase',452,525,434,.94);art('katAir',1122,525,434,.94)})
 alpha(windowAt(.08,.356,.047),()=>gilt(507,447,949,563,535,445,628,685-164*sin(p*8),3.7))
 alpha(windowAt(.73,.991,.055),()=>{glow(784,543,532,'#061321',.89,435);refract('lock',784,536,884,611,.255,p*3-2.1)})
 }
 if(['M17','M18','M19'].includes(k))contract(k)
 if(k=='warn')vision('mother',0,1,-66)
 if(k=='M21'){
 vision('mother',0,.33,47);vision('bend',.23,.58,-33);vision('claw',.475,.778,34);vision('wolfFace',.68,1,34)
 for(let i=0;i<4;i++){let d=s(.505,.876);alpha(d,()=>{line('#140f1c',9,639+i*22,731,639+i*22-58*d,735+95*d);line('#ffb15d',2,644+i*22,731,644+i*22-57*d,736+95*d)})}
 }
 if(k=='M22'){vision('wolfFace',0,.31,17);vision('claw',.207,.51,-50);vision('ground',.401,.967,33)}
 if(['inspect','ta','tb','M23','M24'].includes(k))tangle(k)
 })
}

function story(k){
 if(!o.mod)return
 let z=q.extra||k
 if((o.detail||o.big!==false&&!["inspect"].includes(z))&&play&&!play.hit){storyBig(z);return}
 if(scene==='hill'){
 if(z==='entrance'||z==='bear'){
 let [x,y]=mark('guard')
 alpha(1-s(.58,.83),()=>{glow(x-112,y+4,105,'#0e0e18',.82,54);pic('bear',x-112,y-21,164,154,-.06+.09*sin(T*3))})}
 if(pose.art.phase==='fight'||q.combat){let [x,y]=mark('guard');if(!pose.visible.includes('guard'))actor('guard',x,y,152);frame.combat.push('guard')}
 if(z.startsWith('look')||z==='knock'){
 at(840,496,()=>{c.beginPath();c.ellipse(0,0,130,86,0,0,Math.PI*2);c.clip();at(-183,-127,()=>reflection(z),0,.233)})
 }
 if(z==='jerk'||z==='HW'||z==='HG'){
 let w=z==='HW'?1-s(.22,.71):z==='HG'?s(.24,.55):1
 let [a,b,X,Y,d,h,C,D]=frame.way||[817,543,888,367,831,461,906,442]
 alpha(w,()=>gilt(a,b,X+(z==='jerk'?24*sin(T*11):0),Y,d,h,C,D,3))}
 }else{
 if(['inspect','ta','tb','M23','M24'].includes(z)){
 let a=z==='ta'?s(.21,.48):0,b=z==='tb'?s(.21,.48):0
 for(let [x,y,d] of (q.near===false?[[386,643,-1]]:q.near===true?[[1204,364,1]]:[[1204,364,1],[386,643,-1]]))at(x,y,()=>{
 alpha((1-s(.78,.94))*.91,()=>{glow(0,0,99,'#131120',.8,68)
 silk('#e7b86f',4,-44,-11,12,-77-29*a,47,43,-27,22)
 silk('#ecdfc2',3,34,-46-37*b,19,26,-7,20,-59,49)})},0,1,d)}
 if(z==='keys'||/^M1[789]$/.test(z)){
 alpha(s(.32,.72),()=>{let x=431+92*s(.38,.77),y=527-59*s(.26,.67);glow(x,y,61,'#120a17',.94);pic('keyring',x,y,66,62,.13+sin(T*6)*.18)})}
 }
}

 ready=true
 const renderField=(input,options)=>{
 q=input;o=options;T=q.t;A=q.angle||0;opt.grid=o.grid
 scene=q.scene;layout=MAPS[scene]
 xy=Object.fromEntries(layout.placements.map(({id,xy})=>[id,xy.map(a=>(a+.5)*layout.grid.cell_px)]))
 current=q.key;POT9S=q.whole?1:.274
 play=q.act?{...q.act,touch:q.touch,elapsed:q.local}:null
 draw(0)
 return frame
 }
 renderField.dispose=()=>plant?.dispose?.();return renderField
}

export { fieldRenderer8 };
