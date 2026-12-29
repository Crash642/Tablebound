/* Made by tools/scene/witches_engine.py out of the accepted pictures; not to be edited by hand. */
// Сцена Клода: один WebGL2-холст на три постановки. Любой кадр — функция времени, поэтому работают шаг, ¼× и перемотка.
const W9=1568,H9=1120,TAU9=Math.PI*2
const cl9=(x,a=0,b=1)=>x<a?a:x>b?b:x,ss9=(a,b,x)=>{x=cl9((x-a)/(b-a));return x*x*(3-2*x)},mx9=(a,b,k)=>a+(b-a)*k,hs9=i=>{let u=Math.sin(i*127.1+11.7)*43758.5453;return u-Math.floor(u)}
// Плавная траектория через ключи [время, ...значения] (кубический Эрмит, без остановки в каждом ключе)
function track9(keys,t){
 if(t<=keys[0][0])return keys[0].slice(1)
 let n=keys.length-1;if(t>=keys[n][0])return keys[n].slice(1)
 let i=0;while(t>keys[i+1][0])i++
 let a=keys[i],b=keys[i+1],p=keys[i-1]||a,q=keys[i+2]||b,h=b[0]-a[0],u=(t-a[0])/h,u2=u*u,u3=u2*u
 return a.slice(1).map((_,j)=>{j++
  let m0=(b[j]-p[j])/((b[0]-p[0])||1)*h,m1=(q[j]-a[j])/((q[0]-a[0])||1)*h
  if(a[j]===b[j]||p[j]===a[j]&&i>0)m0=0;if(a[j]===b[j]||q[j]===b[j]&&i<n-1)m1=0
  return (2*u3-3*u2+1)*a[j]+(u3-2*u2+u)*m0+(-2*u3+3*u2)*b[j]+(u3-u2)*m1})
}
const NOISE9=`
float h21(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float fbm(vec2 p){float s=0.,a=.5;for(int i=0;i<4;i++){s+=a*vn(p);p=p*2.03+17.1;a*=.5;}return s;}
float box(vec2 p,vec2 c,vec2 r,float s){vec2 d=abs(p-c)-r;return 1.-smoothstep(-s,s,max(d.x,d.y));}
`
function stageGL(){
 let C=Object.assign(document.createElement('canvas'),{width:W9,height:H9}),g=C.getContext('webgl2',{alpha:true,premultipliedAlpha:true,antialias:false,preserveDrawingBuffer:true})
 if(!g)return null
 let S={C,g,lost:false,tex:{},prog:{}}
 C.addEventListener('webglcontextlost',e=>{e.preventDefault();S.lost=true})
 C.addEventListener('webglcontextrestored',()=>{S.lost=false;S.tex={};S.prog={};S.fbo={};setup();S.reset?.()})
 const VS=`#version 300 es
precision highp float;in vec2 p;in vec4 uv;out vec2 P;out vec4 U;uniform float flip,px;uniform vec4 cam;
void main(){P=p;U=uv;vec2 q=(p-cam.xy)*cam.z+cam.xy+vec2(cam.w,0);vec2 c=q/vec2(1568.,1120.)*2.-1.;gl_Position=vec4(c.x,-c.y*flip,0,1);gl_PointSize=uv.z*cam.z*px;}`
 let vb,ib
 function setup(){vb=g.createBuffer();ib=g.createBuffer();g.enable(g.BLEND);g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA)
  g.bindBuffer(g.ARRAY_BUFFER,vb);g.enableVertexAttribArray(0);g.enableVertexAttribArray(1);g.vertexAttribPointer(0,2,g.FLOAT,false,24,0);g.vertexAttribPointer(1,4,g.FLOAT,false,24,8);g.bindBuffer(g.ELEMENT_ARRAY_BUFFER,ib)}
 setup();S.fbo={}
 S.make=(name,fs)=>{
  if(S.prog[name])return S.prog[name]
  let p=g.createProgram()
  for(let [k,src]of[[g.VERTEX_SHADER,VS],[g.FRAGMENT_SHADER,`#version 300 es
precision highp float;in vec2 P;in vec4 U;out vec4 o;uniform float t;`+NOISE9+fs]]){let s=g.createShader(k);g.shaderSource(s,src);g.compileShader(s);if(!g.getShaderParameter(s,g.COMPILE_STATUS))throw Error(name+': '+g.getShaderInfoLog(s));g.attachShader(p,s)}
  g.bindAttribLocation(p,0,'p');g.bindAttribLocation(p,1,'uv');g.linkProgram(p)
  if(!g.getProgramParameter(p,g.LINK_STATUS))throw Error(name+': '+g.getProgramInfoLog(p))
  let u={};for(let i=0;i<g.getProgramParameter(p,g.ACTIVE_UNIFORMS);i++){let a=g.getActiveUniform(p,i);u[a.name.replace('[0]','')]=[g.getUniformLocation(p,a.name),a.type,a.size]}
  return S.prog[name]={p,u}}
 S.load=(k,im,mip=true)=>{
  if(S.tex[k])return S.tex[k];let x=g.createTexture();g.bindTexture(g.TEXTURE_2D,x)
  g.pixelStorei(g.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);g.texImage2D(g.TEXTURE_2D,0,g.RGBA,g.RGBA,g.UNSIGNED_BYTE,im)
  if(mip)g.generateMipmap(g.TEXTURE_2D)
  for(let [a,b]of[[g.TEXTURE_MIN_FILTER,mip?g.LINEAR_MIPMAP_LINEAR:g.LINEAR],[g.TEXTURE_MAG_FILTER,g.LINEAR],[g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE],[g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE]])g.texParameteri(g.TEXTURE_2D,a,b)
  x.w=im.width;x.h=im.height;return S.tex[k]=x}
 S.target=(name,w,h)=>{
  if(!name){g.bindFramebuffer(g.FRAMEBUFFER,null);g.viewport(0,0,C.width,C.height);S.flip=1}
  else{w=Math.round(w*S.k);h=Math.round(h*S.k);let f=S.fbo[name];if(!f){f=S.fbo[name]=g.createFramebuffer();let x=S.tex[name]=g.createTexture();g.bindTexture(g.TEXTURE_2D,x);g.texImage2D(g.TEXTURE_2D,0,g.RGBA8,w,h,0,g.RGBA,g.UNSIGNED_BYTE,null)
    for(let [a,b]of[[g.TEXTURE_MIN_FILTER,g.LINEAR],[g.TEXTURE_MAG_FILTER,g.LINEAR],[g.TEXTURE_WRAP_S,g.CLAMP_TO_EDGE],[g.TEXTURE_WRAP_T,g.CLAMP_TO_EDGE]])g.texParameteri(g.TEXTURE_2D,a,b)
    g.bindFramebuffer(g.FRAMEBUFFER,f);g.framebufferTexture2D(g.FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.TEXTURE_2D,x,0);f.w=w;f.h=h}
   g.bindFramebuffer(g.FRAMEBUFFER,f);g.viewport(0,0,f.w,f.h);S.flip=-1}
  g.clearColor(0,0,0,0);g.clear(g.COLOR_BUFFER_BIT)}
 S.k=1;S.size=k=>{if(k===S.k)return;S.k=k;C.width=Math.round(W9*k);C.height=Math.round(H9*k);for(let n in S.fbo){g.deleteFramebuffer(S.fbo[n]);g.deleteTexture(S.tex[n]);delete S.tex[n]}S.fbo={}}
 S.cam=[0,0,1,0]
 S.use=(name,u={})=>{let q=S.prog[name],n=0;g.useProgram(q.p);u={flip:S.flip,px:S.k,cam:S.cam,t:S.t||0,...u}
  for(let k in u){let a=q.u[k];if(!a)continue;let [l,ty]=a,v=u[k]
   if(ty===g.SAMPLER_2D){g.activeTexture(g.TEXTURE0+n);g.bindTexture(g.TEXTURE_2D,typeof v==='string'?S.tex[v]:v);g.uniform1i(l,n++)}
   else if(ty===g.FLOAT)v.length?g.uniform1fv(l,v):g.uniform1f(l,v)
   else if(ty===g.FLOAT_VEC2)g.uniform2fv(l,v);else if(ty===g.FLOAT_VEC3)g.uniform3fv(l,v);else if(ty===g.FLOAT_VEC4)g.uniform4fv(l,v)}}
 S.tri=(v,idx,mode)=>{g.bindBuffer(g.ARRAY_BUFFER,vb);g.bufferData(g.ARRAY_BUFFER,v,g.DYNAMIC_DRAW)
  if(idx){g.bindBuffer(g.ELEMENT_ARRAY_BUFFER,ib);g.bufferData(g.ELEMENT_ARRAY_BUFFER,idx,g.DYNAMIC_DRAW);g.drawElements(g.TRIANGLES,idx.length,g.UNSIGNED_SHORT,0)}
  else g.drawArrays(mode??g.TRIANGLE_STRIP,0,v.length/6)}
 S.full=(name,u)=>{S.use(name,u);S.tri(new Float32Array([0,0,0,0,0,0,W9,0,1,0,0,0,0,H9,0,1,0,0,W9,H9,1,1,0,0]))}
 // спрайт: точка привязки (ax,ay) в долях картинки ложится в (x,y)
 S.sprite=(name,u,x,y,w,h,r=0,ax=.5,ay=.5,sx=1)=>{S.use(name,u);let c=Math.cos(r),s=Math.sin(r),v=[]
  for(let [i,j]of[[0,0],[1,0],[0,1],[1,1]]){let X=(i-ax)*w*sx,Y=(j-ay)*h;v.push(x+X*c-Y*s,y+X*s+Y*c,i,j,i,j)}S.tri(new Float32Array(v))}
 S.points=(name,u,list)=>{if(!list.length)return;S.use(name,u);g.blendFunc(g.ONE,u.add?g.ONE:g.ONE_MINUS_SRC_ALPHA);S.tri(new Float32Array(list.flat()),null,g.POINTS);g.blendFunc(g.ONE,g.ONE_MINUS_SRC_ALPHA)}
 return S
}
const SPRITE_FS=`uniform sampler2D a;uniform vec4 tint;uniform vec2 rim;uniform vec3 rimc;uniform float soft;
void main(){vec4 c=texture(a,U.xy);float r=clamp(c.a-texture(a,U.xy+rim).a,0.,1.);c.rgb=c.rgb*tint.rgb+rimc*r*c.a;o=c*tint.a;}`
const POINT_FS=`uniform vec3 col;uniform vec3 col2;void main(){vec2 q=gl_PointCoord*2.-1.;float d=dot(q,q);float a=exp(-d*4.)*(1.-smoothstep(.7,1.,d));o=vec4(mix(col2,col,U.y)*a*U.x,a*U.x*U.w);}`

// Отлёт Катруси. Она не прыгает: её забирает тяга печи. До последнего она смотрит на Фёдора, а тень уходит первой.
const POSE9=[
[[512,39],[473,209],[597,140],[450,155],[528,225],[543,481],[473,256],[597,248],[427,419],[411,590],[411,667],[600,400],[600,540],[600,610],[504,496],[613,489],[354,1024],[574,1032],[760,981],[535,1140],[434,1175],[559,1179],[597,1133],[559,1164],[616,1175],[582,171],[628,357],[667,590],[574,465],[667,706]],
[[489,47],[450,217],[574,140],[416,163],[504,240],[543,465],[465,272],[590,279],[427,442],[349,528],[230,582],[644,403],[706,559],[714,597],[504,497],[621,450],[368,1009],[574,1024],[888,807],[512,1109],[411,1167],[535,1125],[714,1024],[683,1140],[745,1047],[551,163],[652,334],[729,535],[613,450],[690,683]],
[[453,47],[419,214],[540,147],[380,163],[481,233],[497,450],[419,295],[574,248],[396,442],[295,520],[214,577],[636,349],[729,442],[850,481],[434,473],[559,442],[163,861],[512,977],[1024,745],[419,1071],[334,1130],[442,1071],[582,1078],[504,1145],[608,1078],[528,171],[690,272],[853,365],[551,450],[815,582]],
[[411,161],[372,335],[493,250],[318,281],[465,335],[559,498],[396,382],[543,335],[318,521],[248,645],[194,739],[450,521],[334,622],[225,731],[493,545],[613,483],[248,785],[512,932],[884,700],[597,1010],[559,1108],[621,1018],[698,1018],[683,1142],[726,1026],[473,165],[559,95],[683,71],[621,475],[861,614]],
[[380,188],[380,343],[473,265],[318,296],[465,335],[566,514],[419,382],[559,312],[326,498],[248,630],[178,715],[465,506],[334,622],[256,715],[512,537],[621,459],[276,847],[504,1010],[853,839],[605,1080],[605,1173],[624,1095],[667,1064],[636,1176],[690,1080],[450,180],[528,87],[628,64],[628,451],[838,622]],
[[419,265],[403,410],[497,343],[349,382],[481,397],[574,529],[434,428],[574,335],[419,568],[388,707],[357,797],[582,227],[551,126],[528,43],[520,552],[621,506],[393,855],[574,968],[776,844],[559,1064],[559,1161],[574,1072],[605,1064],[602,1161],[624,1072],[489,351],[613,382],[706,490],[613,498],[776,614]]]
const BONES9=[[0,1],[2,3],[4,5],[6,7],[6,8],[8,9],[9,10],[7,11],[11,12],[12,13],[14,15],[14,16],[5,17],[15,18],[16,17],[17,18],[19,20],[20,21],[22,23],[23,24],[25,26],[26,27],[28,29]]
const POLAR9={8:6,9:8,10:9,11:7,12:11,13:12,26:25,27:26,29:28,20:19,21:19,23:22,24:22}
const GX9=40,GY9=48,X09=60,X19=1130,Y09=0,Y19=1216
function skel9(i,k){
 let A=POSE9[i],B=POSE9[i+1]||A,out=[]
 for(let j=0;j<A.length;j++){let r=POLAR9[j]
  if(r===undefined){out[j]=[mx9(A[j][0],B[j][0],k),mx9(A[j][1],B[j][1],k)];continue}
  let ax=A[j][0]-A[r][0],ay=A[j][1]-A[r][1],bx=B[j][0]-B[r][0],by=B[j][1]-B[r][1],a=Math.atan2(ay,ax),d=Math.atan2(by,bx)-a;while(d>Math.PI)d-=TAU9;while(d<-Math.PI)d+=TAU9
  let l=mx9(Math.hypot(ax,ay),Math.hypot(bx,by),k);out[j]=[out[r][0]+Math.cos(a+d*k)*l,out[r][1]+Math.sin(a+d*k)*l]}
 return out}
// Рука, которая перелетает через туловище, в каждой картине остаётся в своей позе: иначе она тянет за собой юбку и рвёт её
const CROSS9={2:[11,12,13],4:[11,12,13]}
function own9(S,i,p){let c=CROSS9[i],P=POSE9[p];if(!c||!P)return S;let o=S.slice();for(let j of c)o[j]=[S[7][0]+P[j][0]-P[7][0],S[7][1]+P[j][1]-P[7][1]];return o}
// Бейер и Нили: каждая точка промежуточной позы ищет своё место в обеих картинах по отрезкам скелета
function field9(from,to){
 let L=BONES9.map(([a,b])=>{let [px,py]=from[a],[qx,qy]=from[b],[rx,ry]=to[a],[sx,sy]=to[b],dx=qx-px,dy=qy-py,l2=dx*dx+dy*dy||1,ex=sx-rx,ey=sy-ry,m=Math.hypot(ex,ey)||1;return {px,py,dx,dy,l2,l:Math.sqrt(l2),rx,ry,ex,ey,m,w:Math.pow(l2,.07)}})
 return (x,y)=>{let sx=0,sy=0,W=0
  for(let b of L){let u=((x-b.px)*b.dx+(y-b.py)*b.dy)/b.l2,v=((x-b.px)*-b.dy+(y-b.py)*b.dx)/b.l
   let d=u<0?Math.hypot(x-b.px,y-b.py):u>1?Math.hypot(x-b.px-b.dx,y-b.py-b.dy):Math.abs(v),w=b.w/(11+d);w=w*w*w
   sx+=w*(b.rx+u*b.ex-v*b.ey/b.m-x);sy+=w*(b.ry+u*b.ey+v*b.ex/b.m-y);W+=w}
  return [x+sx/W,y+sy/W]}}
const grids9={}
function grid9(i,j){// j — номер ключа деформации 0..6 внутри перехода i
 let key=i+':'+j;if(grids9[key])return grids9[key]
 let S=skel9(i,j/6),fa=field9(own9(S,i,i),POSE9[i]),fb=field9(own9(S,i,i+1),POSE9[i+1]||POSE9[i]),v=new Float32Array((GX9+1)*(GY9+1)*4),n=0
 for(let y=0;y<=GY9;y++)for(let x=0;x<=GX9;x++){let X=mx9(X09,X19,x/GX9),Y=mx9(Y09,Y19,y/GY9),[a,b]=fa(X,Y),[c,d]=fb(X,Y);v[n++]=a/1024;v[n++]=b/1216;v[n++]=c/1024;v[n++]=d/1216}
 return grids9[key]=v}
const QUADS9=(()=>{let a=[];for(let y=0;y<GY9;y++)for(let x=0;x<GX9;x++){let i=y*(GX9+1)+x;a.push(i,i+1,i+GX9+1,i+1,i+GX9+2,i+GX9+1)}return new Uint16Array(a)})()
const FL={
 d:8,marks:[[.9,'До: взгляд'],[3.2,'Отрыв'],[3.6,'Середина'],[4.5,'Уход'],[6.25,'После: туфелька']],
 poses:[[1.25,0],[2.15,1],[2.38,1],[3.08,2],[3.72,3],[3.98,4],[4.28,5],[9,5]],
 // таз: x, y, масштаб, поворот
 path:[[0,930,409,.63,0],[1.25,930,409,.63,0],[2.15,918,407,.63,-.012],[2.55,918,404,.63,-.01],[3.08,930,368,.628,.02],[3.66,982,318,.614,.10],[4.02,1078,304,.606,.24],[4.34,1160,304,.596,.42],[4.56,1196,276,.588,.46],[4.70,1212,140,.58,.38],[4.80,1220,-70,.57,.28],[4.90,1226,-350,.565,.2],[5.02,1227,-700,.56,.2]],
 // туфли: рука раскрылась, но они не падают. Одну забирает дымоход, вторая виснет в воздухе
 slip:[[1.62,848,566,1.36,1],[1.95,836,592,1.2,1],[2.35,806,618,.8,1],[2.9,760,640,.2,1],[3.5,732,606,-.5,1],[4.1,752,560,-1.0,1],[4.7,838,538,-1.35,1],[5.0,924,528,-1.6,1],[5.22,980,520,-1.8,1]],
 slip2:[[1.62,874,572,1.62,1],[2.0,880,604,1.5,1],[2.5,866,655,1.0,1],[2.95,935,700,.3,1],[3.35,1062,664,-.9,.95],[3.75,1172,520,-2.4,.9],[4.05,1220,300,-4,.8],[4.35,1226,-60,-6,.7]],
 rest:[1012,853,.14]
}
function poseAt9(t){let P=FL.poses,i=0;if(t<=P[0][0])return [0,0];while(t>P[i+1][0])i++;let [a,p]=P[i],[b,q]=P[i+1],u=(t-a)/(b-a);if(p===q)return [p,0];u=p<1?ss9(0,1,u):.62*u+.38*ss9(0,1,u);return [p,u]}
function figure9(t){// сетка фигуры в координатах сцены
 let [i,k]=poseAt9(t),S=skel9(i,k),[px,py,s,r]=track9(FL.path,t),a=Math.cos(r)*s,b=Math.sin(r)*s,[ox,oy]=S[5]
 let f=k*6,j=Math.min(5,Math.floor(f)),q=f-j,A=grid9(i,j),B=k?grid9(i,j+1):A,v=new Float32Array((GX9+1)*(GY9+1)*6),n=0,m=0
 // рывок вверх: тело выгибается дугой, ноги отстают и тянутся за ним. Прямое тело с опущенными ступнями читалось как повешенное
 let rush=ss9(4.58,4.82,t),arc=ss9(3.72,4.36,t),air=ss9(2.4,3.3,t),waist=S[5][1],still=.25+.75*air
 let bow=(dx,dy)=>{let g=Math.max(0,dy)/560,u=Math.max(0,-dy)/420;return [(dx-arc*(250*g**1.55-46*u*u))*(1-.08*rush),dy*(1+.18*rush)*(1-.17*arc*Math.min(1.2,g))]}
 for(let y=0;y<=GY9;y++)for(let x=0;x<=GX9;x++){
  let X=mx9(X09,X19,x/GX9),Y=mx9(Y09,Y19,y/GY9),low=ss9(waist+60,waist+520,Y),side=ss9(120,420,Math.abs(X-ox))
  let w=Math.sin(t*5.2-Y*.0105+X*.004)*(4+15*still)*low+Math.sin(t*7.4+X*.012)*(2+9*air)*side
  let ww=Math.cos(t*4.6-X*.009)*(1+9*air)*Math.max(low*.6,side)
  let [dx,dy]=bow(X+w-ox,Y+ww-oy);v[n++]=px+dx*a-dy*b;v[n++]=py+dx*b+dy*a
  for(let h=0;h<4;h++,m++)v[n++]=A[m]+(B[m]-A[m])*q}
 return {v,i,k,S,at:([X,Y])=>{let [dx,dy]=bow(X-ox,Y-oy);return [px+dx*a-dy*b,py+dx*b+dy*a]}}}
const ROOM_FS=`uniform sampler2D room,blaze,cold,shade;uniform float wb,wc,sh,fall,fl,lift,calm;uniform vec3 spot;
void main(){vec2 q=P;
 float br=sin(t*1.75)*(1.-smoothstep(.2,1.,length((P-vec2(700.,960.))/vec2(430.,190.))));q.y+=2.6*br;
 float f=box(P,vec2(1184.,752.),vec2(58.,48.),16.),up=box(P,vec2(1218.,300.),vec2(108.,286.),14.);
 vec2 d=vec2(vn(vec2(P.x*.031,P.y*.022+t*3.6))-.5,vn(vec2(P.x*.027+9.,P.y*.02+t*4.3))-.5);
 vec2 e=f*d*vec2(22.,30.)*(1.+wb*.7)+up*wb*(vec2(vn(vec2(P.x*.05,P.y*.012+t*5.))-.5,vn(vec2(P.x*.04+5.,P.y*.01+t*6.))-.5)*vec2(9.,70.));e.x-=f*wb*10.*sin(t*9.);
 vec2 uv=(q+e)/vec2(1568.,1120.);
 vec3 a=texture(room,uv).rgb,b=texture(blaze,uv).rgb,c=texture(cold,uv).rgb;
 vec3 k=a*(1.-wb-wc)+b*wb+c*wc;
 float n=vn(vec2(t*6.1,3.))*.6+vn(vec2(t*13.7,8.))*.4;k+=(b-c)*.16*(n-.5)*(1.-wc);
 float wall=box(P,vec2(735.,470.),vec2(330.,400.),26.)*(1.-box(P,vec2(1090.,470.),vec2(150.,900.),12.)*.55);
 float s=0.;for(int i=0;i<12;i++){float g=float(i)*2.4;s+=texture(shade,(P+vec2(cos(g),sin(g))*(5.+float(i)*1.9))/vec2(1568.,1120.)).a;}s/=12.;
 k*=1.-sh*s*mix(vec3(.60,.52,.42),vec3(.5),.4)*(.35+.65*wall);
 k*=1.-lift*.5*exp(-dot((P-vec2(930.,846.))/vec2(120.,13.),(P-vec2(930.,846.))/vec2(120.,13.)));
 k*=1.-calm*.52*exp(-dot((P-vec2(250.,950.))/vec2(560.,330.),(P-vec2(250.,950.))/vec2(560.,330.)));
 float r=length((P-spot.xy)/vec2(1.25,1.))/250.;k*=mix(1.,.30+1.0*exp(-r*r),spot.z);
 k+=vec3(.16,.21,.34)*spot.z*exp(-r*r*3.2)*.55;
 k=mix(k,k*vec3(.55,.5,.46),fall*smoothstep(500.,0.,abs(P.x-1218.))*fbm(P*.011+vec2(0.,-t*1.9)));
 o=vec4(k,1.);}`
const MESH_FS=`uniform sampler2D a,b;uniform float w,warm,flue,dark,shadow;uniform vec2 fire;
void main(){vec4 A=texture(a,U.xy),B=texture(b,U.zw);vec4 c=mix(A,B,w);float al=smoothstep(.22,.72,c.a);vec3 k=c.rgb/max(c.a,.02);
 vec2 inA=step(vec2(0.),U.xy)*step(U.xy,vec2(1.));vec2 inB=step(vec2(0.),U.zw)*step(U.zw,vec2(1.));al*=mix(inA.x*inA.y,inB.x*inB.y,w);
 if(shadow>.5){o=vec4(0,0,0,al);return;}
 vec2 l=normalize(fire-P);vec2 e=l*vec2(1./1024.,1./1216.)*15.;
 float rim=clamp(c.a-mix(texture(a,U.xy+e).a,texture(b,U.zw+e).a,w),0.,1.);
 float near=exp(-length(fire-P)/520.);
 k*=mix(vec3(.60,.70,.98),vec3(1.10,.98,.82),clamp(.25+warm*(.35+near),0.,1.));
 k+=vec3(1.,.46,.12)*rim*rim*warm*(.45+near)*.66;
 k*=1.-dark*smoothstep(520.,-40.,P.y)*.86;k+=vec3(.75,.24,.05)*dark*rim*.6;
 float inside=smoothstep(1090.,1101.,P.x)*(1.-smoothstep(1334.,1346.,P.x)),body=1.-smoothstep(560.,604.,P.y);
 al*=mix(1.,mix(1.,inside,body),flue);
 o=vec4(k*al,al);}`
const POST_FS=`uniform sampler2D s,m;uniform float open,close,shake,zoom,born;uniform vec3 iris;uniform vec2 eye;
void main(){vec2 z=eye;vec2 uv=((P-z)/zoom+z+vec2(sin(t*71.),cos(t*57.))*shake)/vec2(1568.,1120.);vec3 k=texture(s,uv).rgb;
 float v=length((P-vec2(784.,540.))/vec2(1000.,760.));k*=1.-.34*smoothstep(.55,1.15,v);
 float a=texture(m,P/vec2(1568.,1120.)).a;
 vec3 q=mix(vec3(.018,.012,.022),k,open);q+=vec3(1.,.5,.16)*4.*a*(1.-a)*born;
 float r=length((P-iris.xy)/vec2(1.12,1.)),c=smoothstep(iris.z,iris.z*.86-9.,r);
 q=mix(q,vec3(1.,.62,.24),close*.5*smoothstep(iris.z*.82-14.,iris.z*.95,r));
 a*=mix(1.,c,close);o=vec4(q*a,a);}`
function initFlight(S){S.make('room',ROOM_FS);S.make('mesh',MESH_FS);S.make('post',POST_FS);S.make('spr',SPRITE_FS);S.make('pt',POINT_FS)}
function drawFlight(S,t,o={}){
 S.t=t;S.cam=[0,0,1,0]
 let blaze=ss9(2.2,3.1,t)*(1-ss9(5.16,5.32,t)),cold=ss9(5.2,5.62,t),warm=(.55+.45*blaze)*(1-cold)+.05
 let F=figure9(t),gone=t>5.02
 // 1. Тень: та же фигура, но на четверть секунды раньше тела
 S.target('shade',392,280)
 if(!gone){let G=figure9(t+.25),v=G.v.slice();for(let i=0;i<v.length;i+=6){let x=v[i],y=v[i+1];v[i]=1195+(x-1195)*1.62+18;v[i+1]=720+(y-720)*1.24-40}
  S.use('mesh',{a:'f_'+G.i,b:'f_'+Math.min(5,G.i+1),w:ss9(.41,.59,G.k),shadow:1});S.tri(v,QUADS9)}
 // 2. Комната
 let [rx,ry,rr]=FL.rest,focus=ss9(6.12,6.7,t),push=ss9(6.3,7.0,t)
 S.target('scene',W9,H9)
 S.full('room',{room:'f_room',blaze:'f_blaze',cold:'f_cold',shade:'shade',wb:blaze,wc:cold,calm:ss9(.95,1.7,t)*(1-ss9(5.3,5.9,t)),sh:(.62+.25*blaze)*(1-ss9(4.7,4.95,t)),lift:1-ss9(2.8,3.3,t),fall:ss9(5.2,5.4,t)*(1-ss9(5.9,6.7,t)),spot:[rx,ry-10,focus]})
 // 3. Фигура и туфли
 let P=[],amber=[]
 const slip=(K,big)=>{let [x,y,r,s]=track9(K,t),l=big*s
  S.sprite('spr',{a:'f_slip',tint:[...(cold>.5?[.86,.9,1.06]:[1.05,.95,.84]),1],rim:[.03,.02],rimc:[.5*warm,.24*warm,.06*warm]},x,y,l,l*220/360,r)}
 const hold=(dx,dy,r)=>{let [x,y]=F.at([F.S[10][0]+dx,F.S[10][1]+dy]);S.sprite('spr',{a:'f_slip',tint:[.98,.9,.8,1],rim:[.03,.02],rimc:[.3*warm,.14*warm,.03*warm]},x,y,96,59,r,.86,.42)}
 const back=t>1.62&&t<4.36,front=t>1.62&&t<5.22
 if(t<=1.62)hold(4,-8,-1.36)
 if(back&&t>2.2)slip(FL.slip2,96)
 if(!gone){S.use('mesh',{a:'f_'+F.i,b:'f_'+Math.min(5,F.i+1),w:ss9(.41,.59,F.k),warm,fire:[1190,735],flue:ss9(4.60,4.74,t),dark:ss9(4.62,4.95,t),shadow:0});S.tri(F.v,QUADS9)}
 if(t<=1.62)hold(-10,-4,-1.62)
 if(back&&t<=2.2)slip(FL.slip2,96)
 if(front)slip(FL.slip,96)
 if(t>=5.22){// падение, один отскок, покой
  let a=5.22,b=5.62,c=5.9,x=mx9(980,rx,ss9(a,b,t)),y,r
  if(t<b){let u=(t-a)/(b-a);y=mx9(520,ry-26,u*u);r=mx9(-1.8,-.35,u)}else{let u=cl9((t-b)/(c-b));y=ry-26-30*4*u*(1-u);r=mx9(-.35,rr,ss9(0,1,u))}
  let sh=ss9(5.35,5.62,t);S.sprite('spr',{a:'f_slip',tint:[0,0,0,.55*sh],rim:[0,0],rimc:[0,0,0]},x+6,ry+9,120,18,rr)
  S.sprite('spr',{a:'f_slip',tint:[mx9(1.0,1.16,focus),mx9(.93,1.1,focus),mx9(.86,1.12,focus),1],rim:[-.02,-.05],rimc:[.2*focus,.26*focus,.4*focus]},x,y,118,72,r)}
 // 4. Искры: втягиваются в дымоход, после удара гаснут и осыпаются сажей
 for(let i=0;i<84;i++){let b=2.1+hs9(i)*3.1,l=.75+hs9(i+99)*.7,u=(t-b)/l;if(u<0||u>1||t>5.5)continue
  let sx=mx9(880,1330,hs9(i+7)),sy=mx9(560,930,hs9(i+31)),k=u*u,x=mx9(sx,1218+60*(hs9(i+3)-.5),k)+Math.sin(u*9+i)*20*(1-u),y=mx9(sy,-30,u*k*.6+u*.4)
  amber.push([x,y,ss9(0,.12,u)*(1-ss9(.8,1,u)),hs9(i+5),5+9*hs9(i+17),0])}
 for(let i=0;i<24;i++){let u=(t*.33+hs9(i+300))%1;if(t>5.3)break;amber.push([1130+110*hs9(i+41)+Math.sin(t*2+i)*8,800-150*u,.55*(1-u)*(t<2.2?1:.4),.8,4+4*hs9(i),0])}
 // полоса искр за окном, уже над крышами
 for(let i=0;i<150;i++){let k=i/149,b=5.62+k*.46,u=(t-b)/.58;if(u<0||u>1)continue
  let x=16+k*250,y=330-150*Math.sin(k*2.35+.12)+u*u*26+5*(hs9(i)-.5);if(x>91&&x<131)continue;let head=Math.exp(-u*9);amber.push([x,y,(.42+.62*head)*(1-u),.12+.5*head,7+10*head+5*hs9(i+9)-4*u,0])}
 // язык огня идёт следом за ней в трубу
 for(let i=0;i<150;i++){let b=4.62+.44*hs9(i+500),u=(t-b)/.36;if(u<0||u>1)continue;amber.push([1218+70*(hs9(i+510)-.5)*(1-.4*u),690-820*u*u*(.6+.5*hs9(i+520))-120*u,.36*Math.sin(Math.PI*u),.1+.35*hs9(i+530),22+44*hs9(i+540),0])}
 S.points('pt',{col:[1,.78,.36],col2:[1,.36,.08],add:1},amber)
 for(let i=0;i<60;i++){let u=(t-5.24-hs9(i)*.35)/(.7+hs9(i+8)*.9);if(u<0||u>1)continue;P.push([1120+200*hs9(i+60)+30*Math.sin(u*4+i),160+430*hs9(i+70)*u+120*u,.3*(1-u),0,16+40*u*hs9(i+4),1])}
 S.points('pt',{col:[.05,.045,.05],col2:[.05,.045,.05]},P)
 // 5. Раскрытие изнутри её тени и возврат к карте
 let grow=ss9(0,.78,t),k0=Math.exp(mx9(Math.log(.13),Math.log(17),grow*grow*.25+grow*.75)),mk=o.from||[616,392]
 S.target('mask',392,280)
 if(t<.8){let v=[];let w=1024*k0,h=1216*k0;S.sprite('spr',{a:'f_0',tint:[0,0,0,1],rim:[0,0],rimc:[0,0,0]},mx9(mk[0],784,grow),mx9(mk[1],600,grow),w,h,0,.53,.42)}
 else{S.g.clearColor(0,0,0,1);S.g.clear(S.g.COLOR_BUFFER_BIT)}
 // камера подходит вместе с ней: фигура на вершине дуги не мельче, чем в крупном плане D5.1
 let near=.16*ss9(2.5,3.9,t)*(1-ss9(5.25,5.95,t))
 let end=ss9(7.5,7.96,t),to=o.to||[385,485]
 S.target(null);S.t=t
 S.full('post',{s:'scene',m:'mask',zoom:1+.42*push+near,eye:push>0||t>6?[1012,840]:[900,96],born:1-ss9(.55,.8,t),open:ss9(.26,.8,t),close:t>6.8?1:0,shake:5*ss9(5.2,5.24,t)*(1-ss9(5.24,5.6,t)),iris:[mx9(rx,to[0],end),mx9(ry,to[1],end),mx9(1200,1,end)]})
}

// Лысая гора. Седьмой удар останавливает ветер. Вода становится зеркалом, и смотреть начинает она.
const POT9=[780,568,428]
const HILL={d:9.8,marks:[[.3,'До касания'],[.46,'Седьмой контакт'],[1.95,'Глаза'],[2.5,'Она с ножом'],[3.75,'Мать перехватила'],[5.5,'Строка #3'],[7.1,'Ложка Явдохи'],[8.7,'Кулак']],
 at:[-26,164,62,15,116,211,269].map(a=>a*Math.PI/180),
 // `z` is the size of the close picture (1 = as painted), `k` how much closer the map is; `x`,`y` is the point that stands still
 near:(t,map)=>{let z0=map[2]/420,z=track9([[0,z0],[.1,z0+.018],[.28,z0+.128],[.46,z0+.25],[.95,.85],[2.2,1]],t),q=1-z0
  return {z,k:z/z0,x:780+(map[0]-780)/q,y:568+(map[1]-568)/q}},
 // how far the picture has come out of the rim, how soft its edge is, how much of it is there; and the hands with their spoons
 lead:t=>[...track9([[0,436,18],[.07,440,24],[.2,540,90],[.46,1000,300],[.64,2600,500]],t),ss9(.0,.066,t)],hands:t=>ss9(.03,.15,t)}
const HILL_FS=`uniform sampler2D pot,shut,open,moonw;uniform float wind,hit,face,eyes,out9,seen,notch,cold;uniform vec2 kat;uniform float ang[7];uniform vec3 lead;
const vec2 C=vec2(780.,568.);
void main(){vec2 d=P-C;float r=length(d),a=atan(d.y,d.x);
 vec3 k=texture(pot,1.-abs(1.-mod(P/vec2(1568.,1120.),2.))).rgb;
 // over and under the painting its ground goes on: mirrored at first, then with the rock of its sides, for a mirror would show a second cauldron
 float e=max(-P.y,P.y-1120.);if(e>0.){float g=250.-abs(mod(e,500.)-250.);k=mix(k,textureLod(pot,vec2(P.y<0.?1568.-g:g,1120.-abs(1120.-mod(P.x+170.,2240.)))/vec2(1568.,1120.),0.).rgb,smoothstep(0.,95.,e));}
 k*=1.28;
 float fog=r<330.?0.:fbm(vec2(P.x*.0042-wind*.95,P.y*.0062+wind*.12))*fbm(vec2(P.x*.0021-wind*.42,P.y*.004)+7.);
 k=mix(k,vec3(.27,.34,.47),smoothstep(.16,.46,fog)*.62*smoothstep(330.,470.,r));
 // вода: рябь от ветра, кольцо от удара, потом ровное зеркало
 float in9=1.-smoothstep(352.,366.,r);
 float rip=(vn(vec2(P.x*.018-wind*3.2,P.y*.045+wind))-.5)*(1.-face)*1.;
 vec2 src=C+vec2(cos(ang[6]),sin(ang[6]))*362.;float q=length(P-src),front=hit*760.;
 float ring=hit>0.?sin((q-front)*.075)*exp(-pow((q-front)/74.,2.))*exp(-hit*1.7):0.;
 vec2 w=normalize(P-src+.01)*ring*17.+vec2(rip*22.,rip*9.)+face*vec2(sin(d.y*.045+t*2.1)*3.4,sin(d.x*.03-t*1.6)*2.);
 vec2 fuv=(d+w)/772.+vec2(.505,.462);
 vec3 f0=vec3(0.),f1=f0;if(face>0.&&out9<1.){f0=texture(shut,fuv).rgb;f1=texture(open,fuv).rgb;}
 float ey=smoothstep(0.,1.,eyes*1.5-abs(d.y+100.)/420.);
 vec3 f=mix(f0,f1,ey);
 float glow=1.-smoothstep(120.,355.,r);
 float rd=0.,rd2=0.;if(r<367.){vec2 g9=d*.0068;g9+=.55*vec2(vn(g9*1.9+vec2(wind*1.6,3.)),vn(g9*1.6-vec2(wind*1.2,7.)));rd=1.-abs(2.*vn(g9*vec2(1.5,2.7)-vec2(wind*1.9,0.))-1.);rd2=1.-abs(2.*vn(g9*vec2(3.1,5.2)+vec2(-wind*2.6,9.))-1.);}
 vec3 water=vec3(.012,.018,.028)+(vec3(.15,.21,.33)*smoothstep(.80,.99,rd)+vec3(.08,.11,.18)*smoothstep(.86,1.,rd2))*(1.-face)*smoothstep(-.75,.55,(P.x-C.x-(P.y-C.y)*.35)/360.);
 water+=vec3(.55,.68,.9)*max(ring,0.)*.42;
 float fade=face*(1.-smoothstep(0.,1.,out9*1.35-glow*.35));
 // отражение спящего: тёплый свет свечи с одной стороны и живая вода поверх, иначе лицо читается мёртвым
 float side=smoothstep(-260.,250.,d.x+d.y*.25);f=mix(f*vec3(.80,.86,1.02),f*vec3(1.18,1.0,.80),side);
 f+=vec3(.20,.24,.32)*smoothstep(.86,1.,rd)*.34*(1.-glow*.75);
 water=mix(water,f*(.46+.74*glow),fade);
 water*=mix(1.,.0,smoothstep(300.,362.,r)*.55);
 k=mix(k,water,in9);
 // обод: семь следов, последний ещё горячий
 if(r>300.)for(int i=0;i<7;i++){if(i==6&&notch<=0.)continue;vec2 n=C+vec2(cos(ang[i]),sin(ang[i]))*396.;vec2 e=P-n;vec2 u=vec2(dot(e,vec2(cos(ang[i]),sin(ang[i]))),dot(e,vec2(-sin(ang[i]),cos(ang[i]))));
  float m=(1.-smoothstep(3.,6.,abs(u.y)-(u.x+24.)*.07))*step(abs(u.x),25.);k=mix(k,vec3(.005,.006,.01),m*.92);k+=vec3(.42,.5,.62)*(1.-smoothstep(0.,2.2,abs(abs(u.y)-(u.x+24.)*.07-5.5)))*step(abs(u.x),25.)*.5;
  if(i==6)k+=(vec3(1.,.56,.16)*exp(-length(e)/22.)*2.4+vec3(1.,.35,.06)*exp(-length(e)/90.)*.55)*notch;}
 k*=1.-.42*smoothstep(560.,1010.,length((P-C)*vec2(1.,1.15)));
 k*=mix(vec3(1.),vec3(.72,.82,1.05),cold);
 o=vec4(k,1.)*lead.z*(1.-smoothstep(lead.x,lead.x+lead.y,r));}`
const REFL_FS=`uniform sampler2D a;uniform float k,wave;void main(){vec2 u=U.xy+vec2(sin(P.y*.05+t*3.)*wave,0.);vec4 c=texture(a,u);float r=length(P-vec2(780.,568.));float m=1.-smoothstep(330.,356.,r);float rim=clamp(c.a-.5*texture(a,u+vec2(.0028,-.0032)).a-.5*texture(a,u+vec2(.006,-.0068)).a,0.,1.);
 vec3 q=mix(vec3(.012,.018,.032),c.rgb*vec3(.28,.34,.5),.45)*c.a+vec3(.42,.55,.8)*rim*.65*c.a;o=vec4(q,c.a)*m*k;}`
const BLADE_FS=`uniform sampler2D a;uniform float k;void main(){vec4 c=texture(a,U.xy+vec2(sin(P.y*.05+t*3.)*.004,0.));float m=1.-smoothstep(330.,352.,length(P-vec2(780.,568.)));float l=dot(c.rgb,vec3(.3,.5,.2));o=vec4(vec3(.36,.46,.72)*(l*1.5+.05*c.a),c.a)*m*k;}`
const PLATE_FS=`uniform sampler2D a;uniform vec3 tint;uniform float k,wind,mode;void main(){vec2 uv=P/vec2(1568.,1120.);
 if(mode<.5){uv.x+=(vn(vec2(P.x*.01,P.y*.05+t*.9))-.5)*.012;}
 else{float g=smoothstep(330.,760.,P.y-P.x*.235);uv.x+=sin(P.x*.021+P.y*.013-wind*3.1)*.0042*g*(.5+vn(vec2(P.x*.006-wind*.8,2.)));}
 vec3 c=texture(a,uv).rgb*tint;float v=length((P-vec2(784.,560.))/vec2(1060.,800.));c*=1.-.45*smoothstep(.5,1.2,v);o=vec4(c*k,k);}`
const CATCH_FS=`uniform sampler2D a;uniform vec3 cam9;uniform vec4 jolt;uniform float k;void main(){vec2 R=vec2(1568.,1120.),q=P-R*.5;float s=sin(jolt.z),n=cos(jolt.z);q=vec2(q.x*n-q.y*s,q.x*s+q.y*n)/cam9.z+cam9.xy+jolt.xy;
 vec2 h=smoothstep(vec2(0.),vec2(90.,140.),q-vec2(120.,560.))*(1.-smoothstep(vec2(420.,1050.),vec2(520.,1300.),q));q.x+=9.*h.x*h.y*sin(t*2.7-q.y*.009);
 vec2 z=1.-abs(1.-mod(q/R,2.));vec3 c=texture(a,z).rgb;c=mix(c,c*vec3(.72,.84,1.10),.55)*1.06;
 float v=length((P-R*.5)/vec2(1060.,800.));c*=1.-.5*smoothstep(.45,1.2,v);o=vec4(c*k,k);}`
const RIDGE_FS=`uniform sampler2D a;uniform float k,wind;void main(){float y=P.y-(368.+P.x*.226)-10.*sin(P.x*.05)-9.*vn(vec2(P.x*.11,3.));float g=smoothstep(330.,760.,P.y-P.x*.235);vec2 uv=P/vec2(1568.,1120.);uv.x+=sin(P.x*.021+P.y*.013-wind*3.1)*.0042*g*(.5+vn(vec2(P.x*.006-wind*.8,2.)));
 vec3 c=texture(a,uv).rgb;float v=length((P-vec2(784.,560.))/vec2(1060.,800.));c*=1.-.45*smoothstep(.5,1.2,v);float m=smoothstep(-2.,16.,y)*k;o=vec4(c*m,m);}`
const SPOON_FS=`uniform sampler2D a,b,wheel;uniform float w,k,turn,see,thr;uniform vec2 ca,cb;
void main(){vec4 A=texture(a,U.xy),B=texture(b,U.xy);vec4 c=mix(A,B,w);
 vec2 e=mix(ca,cb,w),q=U.xy*vec2(1568.,1120.)-e;float s=sin(.13),n=cos(.13);q=vec2(q.x*n+q.y*s,-q.x*s+q.y*n)/vec2(140.,226.);float r=length(q);
 if(r<1.&&see>0.){vec2 f=q*(1.+.55*r*r);vec2 z=f*vec2(.98,1.02);z.y=z.y*1.32;float cs=cos(turn),sn=sin(turn);vec2 m=vec2(z.x*cs-z.y*sn,z.x*sn+z.y*cs)*.36+.5;
  vec4 W=texture(wheel,m)*step(0.,m.x)*step(m.x,1.)*step(0.,m.y)*step(m.y,1.);
  vec3 base=vec3(.10,.14,.19)+.16*vec3(.5,.65,.85)*smoothstep(.2,-.9,q.y)+vec3(.62,.34,.12)*exp(-length((q-vec2(.62,.05))*vec2(1.,.8))*4.2);float wl=smoothstep(.50,.56,q.y);vec3 k3=base*(1.-W.a)+W.rgb*vec3(1.0,1.06,1.10)*(1.15-.55*r*r)*W.a/max(W.a,.01);k3=mix(k3,vec3(.05,.08,.11)+vec3(.34,.42,.5)*smoothstep(.62,.95,vn(vec2(q.x*7.+t*.9,q.y*26.))),wl*.86);
  float ty=q.y-.10-.20*q.x-.05*sin(q.x*5.+t*1.6),l=1.-smoothstep(.013,.028,abs(ty));vec3 red=vec3(.62,.05,.04)*(1.1-.5*r*r)*(.80+.25*sin(q.x*44.+ty*30.));
  k3=mix(k3,red,l*thr*step(q.x,-1.+2.2*thr));k3+=vec3(.9,.95,1.)*pow(max(0.,1.-length(q-vec2(-.42,-.5))*2.1),2.)*.5;
  float m9=(1.-smoothstep(.80,.99,r))*see;c.rgb=mix(c.rgb,k3*c.a,m9);}
 o=c*k;}`
function initHill(S){S.make('pot',HILL_FS);S.make('refl',REFL_FS);S.make('blade',BLADE_FS);S.make('plate',PLATE_FS);S.make('ridge',RIDGE_FS);S.make('catch',CATCH_FS);S.make('spoon',SPOON_FS);S.make('post',POST_FS);S.make('spr',SPRITE_FS);S.make('pt',POINT_FS)}
// the ground with the cauldron, as far as it is seen: within the screen and within what has come out of the rim
function pot9(S,lead,u){
 let [x,y,z]=S.cam,R=lead[0]+lead[1],[cx,cy]=POT9,l=Math.max(cx-R,x-x/z),r=Math.min(cx+R,x+(W9-x)/z),a=Math.max(cy-R,y-y/z),b=Math.min(cy+R,y+(H9-y)/z)
 S.use('pot',u);S.tri(new Float32Array([l,a,0,0,0,0,r,a,0,0,0,0,l,b,0,0,0,0,r,b,0,0,0,0]))}
function drawHill(S,t,o={}){
 S.t=t;let hit=t-.46,[cx,cy]=POT9
 // ветер стоит с удара до того, как мать сжала запястье
 let wind=t<.46?t:t<3.1?.46+(1-Math.exp(-(t-.46)*7))*.09:.55+(t-3.1)*ss9(3.1,3.9,t)
 let near=HILL.near(t,o.map||[840,504,195]),lead=HILL.lead(t),hands=HILL.hands(t)
 S.cam=[0,0,1,0]
 if(t<3.32){
  S.target(null)
  let face=ss9(.95,1.5,t),out=ss9(2.08,2.34,t),dive=ss9(2.62,3.3,t)
  S.cam=dive?[cx,cy,1+dive*dive,0]:[near.x,near.y,near.z,0]
  pot9(S,lead,{pot:'h_pot',shut:'h_fed2',open:'h_fed4',wind,hit:hit>0?hit:0,face,eyes:ss9(1.72,1.94,t),out9:out,notch:hit<0?0:.32+.68*Math.exp(-hit*2.4),cold:ss9(.46,1.2,t)*.6,ang:HILL.at,lead})
  // встречный план в той же воде: теперь видно то, что видит он. Она стоит над ним против луны
  let up=ss9(2.18,2.42,t)*(1-ss9(2.98,3.28,t))
  if(up>0){let s=.98,x=742,y=636+8*Math.sin(t*2.1),bx=x+(528-419)*s-3,by=y+(43-265)*s+26
   S.points('pt',{col:[.42,.54,.82],col2:[.3,.4,.66],add:1},[[790,520,.95*up,.9,560,0],[800,470,.7*up,.8,330,0]])
   S.sprite('blade',{a:'h_knife',k:up},bx,by,166,172,-2.05+.03*Math.sin(t*2.4),.12,.1)
   S.sprite('refl',{a:'f_5',k:up,wave:.0016},x,y,1024*s,1216*s,.03,419/1024,265/1216)}
  // семь рук: шесть уже ударили, седьмая падает
  for(let i=0;i<7;i++){let a=HILL.at[i],u=Math.cos(a),v=Math.sin(a),last=i===6,go=last?ss9(2.1,2.7,t):ss9(2.05+i*.05,2.7+i*.05,t)
   let j=hit>0?Math.sin(hit*62+i)*Math.exp(-hit*9)*(last?0:5):0,r=386+j+go*go*560,k=.66,lean=.05*Math.sin(i*4.1)
   if(!last)r+=10+3*Math.sin(t*1.3+i*2)*(hit<0?1:0)
   let lift=0
   if(last){let up2=ss9(0,.24,t),f=cl9((t-.27)/.19),fall=f*f*f;lift=up2*(1-fall);r+=26*(1-up2)*0+92*lift+(hit>0?13*Math.exp(-hit*10)*Math.sin(hit*34)+8*ss9(0,.2,hit):0);k*=1+.13*lift;lean+=.12*lift-(hit>0?.05*Math.sin(hit*30)*Math.exp(-hit*8):0)}
   let im=S.tex['h_b'+(i+1)],w=im.w*k*1.12,h=im.h*k*1.12,x=cx+u*r,y=cy+v*r,rot=a-Math.PI/2+lean
   S.sprite('spr',{a:'h_b'+(i+1),tint:[0,0,0,(.52-.2*lift)*hands],rim:[0,0],rimc:[0,0,0]},x+9+40*lift,y+14+52*lift,w,h,rot,.5,0)
   S.sprite('spr',{a:'h_b'+(i+1),tint:[.74,.80,.98,hands],rim:[-.02*Math.cos(rot+.8),.012],rimc:[.16,.22,.34]},x,y,w,h,rot,.5,0)}
  let ash=[]
  for(let i=0;i<46;i++){let x=((hs9(i)*1800+wind*(150+120*hs9(i+9)))%1800)-110,y=hs9(i+50)*1120+Math.sin(wind*3+i)*26;ash.push([x,y,ss9(.1,.5,t)*.34*(.4+.6*hs9(i+2)),.5,4+7*hs9(i+22),1])}
  S.points('pt',{col:[.44,.52,.66],col2:[.3,.36,.5]},ash)
  if(hit>0&&hit<.5){let sp=[],a=HILL.at[6];for(let i=0;i<30;i++){let q=a+Math.PI*(.5+hs9(i)*1.0),l=hit*(180+420*hs9(i+8))*Math.exp(-hit*2.6),x=cx+Math.cos(a)*396+Math.cos(q)*l,y=cy+Math.sin(a)*396+Math.sin(q)*l+hit*hit*220;sp.push([x,y,(1-hit/.5),hs9(i),5+7*hs9(i+4),0])}
   S.points('pt',{col:[1,.86,.5],col2:[1,.4,.08],add:1},sp)}
 }else S.target(null)
 S.t=t
 // Удар остановлен: рывок, резкая остановка на запястье, потом отъезд показывает, кто держит
 if(t>2.98&&t<4.6){let q=ss9(2.98,3.26,t)*(1-ss9(4.47,4.6,t)),d=t-3.36,go=1-ss9(3.02,3.36,t)**2,j=d>0?Math.exp(-d*8)*Math.sin(d*50):0,e=ss9(3.55,4.15,t),z=mx9(1.72,1.05,e)
  S.cam=[0,0,1,0];S.full('catch',{a:'h_catch',k:q,cam9:[Math.max(784/z,mx9(690,784,e)),Math.max(560/z,mx9(330,560,e)),z],jolt:[-70*go+j*9,-54*go+j*14,-.07*go+j*.008,0]})}
 // Запястье крупно: клинок уводят от воды
 if(t>4.28&&t<5.4){let q=ss9(4.28,4.46,t)*(1-ss9(5.12,5.4,t)),grab=1,j=0,br=Math.sin(t*2.2)*2.4
  S.cam=[784,560,1.05+.05*ss9(4.2,5.4,t),0]
  S.full('plate',{a:'h_gripbg',k:q,tint:[1.05,1.1,1.2],mode:0,wind})
  let pull=ss9(4.34,4.5,t)*(1-ss9(4.6,4.8,t)),tr=pull*Math.sin(t*46)*2.2,x=-6+j*6+30*pull+tr,y=-10+j*7+br-24*pull+tr*.6
  for(let [n,a]of[['h_grip0',1],['h_grip',ss9(.35,.65,grab)]])if(a>0)S.sprite('spr',{a:n,tint:[.90*q,.92*q,1.02*q,a*q],rim:[-.006,.006],rimc:[.10,.15,.26]},x,y,1568,1120,j*.006-.013*pull-.13*ss9(4.56,5.05,t),0,0)
  let g=ss9(4.5,4.7,t)*(1-ss9(4.7,5.05,t));if(g>0)S.points('pt',{col:[.9,.96,1],col2:[.7,.82,1],add:1},[[x+1040+150*ss9(4.5,5.0,t),y+745+30*ss9(4.5,5.0,t),g*q,1,70,0],[x+1040+150*ss9(4.5,5.0,t),y+745+30*ss9(4.5,5.0,t),g*q,1,20,0]])}
 // Строка #3: они уходят по склону, Явдоха видит в ложке мельничное колесо
 if(t>5.3){let q=ss9(5.3,5.62,t)*(o.stay?1:1-ss9(9.42,9.8,t)),w2=t-5
  S.cam=[784,560,1.03,0]
  S.full('plate',{a:'h_spoonbg',k:q,tint:[1.12,1.14,1.2],mode:1,wind:w2})
  let u=cl9((t-5.4)/4.2),x=mx9(985,1235,u),s=mx9(.52,.38,u),step=t*5.4,ground=368+x*.226+mx9(26,140,u*u)
  S.sprite('spr',{a:'h_walk',tint:[.62*q,.68*q,.86*q,q],rim:[-.01,.012],rimc:[.22,.3,.45]},x+3*Math.sin(step*.5),ground-4*Math.abs(Math.sin(step*.5)),615*s,760*s,.014*Math.sin(step*.5),.5,1)
  S.full('ridge',{a:'h_spoonbg',k:q,wind:w2})
  let inn=ss9(5.55,6.15,t),leave=ss9(8.75,9.4,t),fist=ss9(8.12,8.34,t),j=fist*Math.exp(-(t-8.2)*6)*Math.sin((t-8.2)*40)
  let hx=mx9(1568+420,1568+14,inn)+520*leave*leave+j*5,hy=mx9(420,30,inn)+620*leave*leave+4*Math.sin(t*1.9)
  S.sprite('spoon',{a:'h_spoon',b:'h_fist',w:fist,k:q,wheel:'m_wheel',turn:-(t-5.9)*1.55,see:ss9(6.25,6.9,t)*(1-ss9(8.3,8.75,t)),thr:ss9(6.9,7.5,t),ca:[863,316],cb:[880,326]},hx,hy,1568,1120,.05*(1-inn)-.10*leave,0,0,-1)}
 S.cam=[0,0,1,0]
}
const DISC_FS=`void main(){float r=length(P-U.xy);float a=1.-smoothstep(U.z-10.,U.z,r);o=vec4(0,0,0,a);}`
const ZOOM_FS=`uniform sampler2D s,m;uniform vec2 from,to;uniform float k;void main(){vec2 q=(P-to)/k+from;vec2 z=q/vec2(1568.,1120.);z=1.-abs(1.-mod(z,2.));vec4 c=texture(s,z);float a=texture(m,P/vec2(1568.,1120.)).a;o=vec4(c.rgb*a,a);}`
function full9(S){S.g.clearColor(0,0,0,1);S.g.clear(S.g.COLOR_BUFFER_BIT)}

// Мельница. Вода сначала шумит мимо, потом получает работу: принимает лопасть, тяжесть, скрип, срыв и ровный стук.
const HUB9=[795,645],WR9=420,WS9=1024*420/406
const MILL={d:9,marks:[[.55,'Стоит'],[1.12,'Затвор'],[1.72,'Вода взяла лопасть'],[2.42,'Срыв с места'],[5.05,'Первый оборот'],[7.6,'Второй оборот']],
 contact:1.72,go:2.42,w:2.5,T:.95}
// Угол колеса против часовой стрелки: провис под грузом, отдача, срыв, разгон до ровного хода
function millTurn(t){let c=t-MILL.contact,a=0
 if(c>0){a=.034*(1-Math.exp(-c*5))+.017*Math.sin(c*15)*Math.exp(-c*3.2);let b=t-2.12;if(b>0&&t<MILL.go+.3)a-=.022*Math.exp(-Math.pow((b-.09)/.07,2))}
 let q=t-MILL.go;if(q>0)a+=MILL.w*(q-MILL.T*(1-Math.exp(-q/MILL.T)));return a}
function millSpeed(t){let q=t-MILL.go;return q>0?MILL.w*(1-Math.exp(-q/MILL.T)):0}
const FALLFN=`
float fallT(float y,float v0,float g){return (sqrt(v0*v0+2.*g*max(y,0.))-v0)/g;}
float strands(float x,float T,float tm){float a=vn(vec2(x*.16,(T-tm)*7.)),b=vn(vec2(x*.42+9.,(T-tm)*13.+4.));return smoothstep(.30,.86,a*.62+b*.5);}
`
const MBG_FS=FALLFN+`uniform sampler2D bg,wheel;uniform float spill,gate,load,rush,turn,pond;
float lineY(float x,vec4 a,vec4 b){return x<a.x?a.y:x<a.z?mix(a.y,a.w,(x-a.x)/(a.z-a.x)):x<b.x?mix(a.w,b.y,(x-a.z)/(b.x-a.z)):mix(b.y,b.w,clamp((x-b.x)/(b.z-b.x),0.,1.));}
void main(){vec3 c=texture(bg,P/vec2(1568.,1120.)).rgb*1.34;vec3 src=c;
 float leaf=smoothstep(.015,.07,src.g-src.b)*step(P.x,232.);
 // тень колеса на стене: фонарь справа, значит тень уходит влево и вниз
 vec2 q=P-vec2(795.-44.,645.+26.);float cs=cos(turn),sn=sin(turn);vec2 w=vec2(q.x*cs-q.y*sn,q.x*sn+q.y*cs)/${WS9.toFixed(1)}+.5;
 float sh=0.;for(int i=0;i<5;i++){vec2 e=vec2(float(i-2)*.007,float(i*i%3-1)*.007);sh+=textureLod(wheel,w+e,2.5).a;}
 sh*=step(0.,w.x)*step(w.x,1.)*step(0.,w.y)*step(w.y,1.)*.2;c*=1.-.62*sh*smoothstep(330.,470.,P.x);
 // жёлоб: вода стоит у затвора, потом идёт дальше
 float yb=lineY(P.x,vec4(0.,282.,163.,257.),vec4(324.,231.,540.,204.)),yf=lineY(P.x,vec4(0.,310.,163.,284.),vec4(324.,253.,548.,213.));
 float lim=mix(462.,560.,gate);
 float in9=smoothstep(-1.5,1.5,P.y-yb)*(1.-smoothstep(-2.,1.,P.y-yf))*(1.-smoothstep(lim-8.,lim,P.x));
 {float v=(P.y-yb)/max(4.,yf-yb),sp=P.x*.013-rush;float n=vn(vec2(sp*2.2,v*3.+P.x*.004))*.6+vn(vec2(sp*6.,v*9.))*.5;
  vec3 wa=vec3(.055,.085,.115)+vec3(.50,.62,.74)*smoothstep(.55,.98,n)+vec3(.24,.32,.42)*smoothstep(.75,1.,v)*(.4+.6*n);c=mix(c,wa,in9*.92);}
 // перелив через борт: шумит, пока вода не работает
 {float x0=118.+6.*sin(P.y*.013),x1=196.-5.*sin(P.y*.017),top=yf-3.,h=P.y-top;float T=fallT(h,60.,1500.);
  float edge=smoothstep(x0,x0+9.,P.x)*(1.-smoothstep(x1-9.,x1,P.x));float thin=smoothstep(1.-spill,1.12-spill,vn(vec2(P.x*.11,3.))+.10);
  float s=strands(P.x,T,t)*mix(1.,.8,smoothstep(0.,300.,h));float m=edge*step(0.,h)*(1.-smoothstep(818.,836.,P.y))*thin*(1.-leaf);
  c=mix(c,vec3(.60,.71,.82)*(.55+.6*s),m*(.20+.66*s)*step(.02,spill));}
 // запруда у ивы и второй порог
 {float m=smoothstep(806.,822.,P.y+(P.x-180.)*-.05)*(1.-smoothstep(838.,850.,P.y))*smoothstep(172.,196.,P.x)*(1.-smoothstep(318.,350.,P.x))*(1.-leaf);
  float n=vn(vec2(P.x*.05-t*2.6,P.y*.22+sin(t*3.)))*.7+vn(vec2(P.x*.13+t*3.,P.y*.4))*.4;c=mix(c,vec3(.20,.27,.34)+vec3(.55,.62,.68)*smoothstep(.5,.95,n)*spill,m*pond*.8);
  float x0=212.,x1=302.,h=P.y-845.;float T=fallT(h,70.,1500.);float s=strands(P.x+31.,T,t);float ed=smoothstep(x0,x0+8.,P.x)*(1.-smoothstep(x1-8.,x1,P.x)),thin=smoothstep(1.-pond,1.14-pond,vn(vec2(P.x*.13,8.))+.10);
  c=mix(c,vec3(.56,.67,.78)*(.5+.65*s),ed*step(0.,h)*(1.-smoothstep(1008.,1022.,P.y))*thin*(.18+.66*s)*step(.02,pond));}
 o=vec4(c,1.);}`
const CROP_FS=`uniform sampler2D a;uniform vec4 rect;uniform float dim;void main(){vec2 e=min(U.xy,1.-U.xy);vec3 c=texture(a,rect.xy+rect.zw*U.xy).rgb*dim;c=dot(c,vec3(.33))*vec3(1.30,.94,.60);c*=.95+.05*sin(U.x*26.+1.5*sin(U.y*5.));float b9=max(1.-smoothstep(.035,.05,abs(U.y-.27)),1.-smoothstep(.035,.05,abs(U.y-.74)));c=mix(c,c*.62+vec3(.05,.035,.02),b9);c*=.62+.38*smoothstep(0.,.06,min(e.x,e.y));c+=vec3(.16,.21,.28)*(1.-smoothstep(0.,.045,U.y));o=vec4(c,1.);}`
const WHEEL_FS=`uniform sampler2D a,nm;uniform float turn,load,wet,lamp;
void main(){vec4 c=texture(a,U.xy);if(c.a<.01)discard;vec3 n0=texture(nm,U.xy).rgb*2.-1.,n1=textureLod(nm,U.xy,3.4).rgb*2.-1.;vec3 n=mix(n1,n0,.30);float cs=cos(turn),sn=sin(turn);n=normalize(vec3(n.x*cs-n.y*sn,n.x*sn+n.y*cs,n.z*1.15));
 vec2 L2=vec2(1454.,540.)-P;float d=length(L2);vec3 L=normalize(vec3(L2.x,-L2.y,170.));float at=1./(1.+pow(d/520.,2.));
 vec3 M=normalize(vec3(-.55,.72,.42));vec3 b=c.rgb/c.a;
 vec3 k=b*(vec3(.20,.225,.27)+vec3(.36,.47,.64)*max(0.,dot(n,M))*.72+vec3(1.75,1.12,.55)*max(0.,dot(n,L))*at*1.55*lamp);
 vec3 V=vec3(0.,0.,1.);float s1=pow(max(0.,dot(normalize(L+V),n)),26.),s2=pow(max(0.,dot(normalize(M+V),n)),22.);
 k+=vec3(1.,.72,.38)*s1*at*1.1*wet*lamp+vec3(.40,.52,.68)*s2*.42*wet;
 vec2 q=P-vec2(795.,645.);float r=length(q)/420.,an=atan(-q.y,q.x);an=an<0.?an+6.2832:an;
 float zone=smoothstep(1.98,2.2,an)*(1.-smoothstep(3.75,4.15,an))*smoothstep(.74,.84,r);
 float film=vn(vec2(P.x*.06,P.y*.018-t*7.))*.7+vn(vec2(P.x*.19,P.y*.05-t*11.))*.4;k=mix(k,vec3(.52,.62,.72)*(.35+.75*film),zone*load*smoothstep(.45,.85,film)*.62);
 k*=1.-.45*smoothstep(860.,1040.,P.y);o=vec4(k*c.a,c.a);}`
// вода, лежащая в ковшах левой стороны, и короткая струя с жёлоба
const HELD_FS=`uniform float turn,load;void main(){vec2 q=P-vec2(795.,645.);float r=length(q)/420.,an=atan(-q.y,q.x);an=an<0.?an+6.2832:an;
 float zone=smoothstep(2.02,2.14,an)*(1.-smoothstep(3.55,4.05,an))*smoothstep(.79,.82,r)*(1.-smoothstep(.955,.985,r));
 float u=fract((an-turn-.049)/.3927);float f=.66*load*(1.-smoothstep(3.2,3.95,an));float lie=smoothstep(1.-f-.09,1.-f+.07,u);
 float n=vn(vec2(P.x*.07,P.y*.07-t*5.))*.6+vn(vec2(P.x*.2,P.y*.2-t*9.))*.4;float top=1.-smoothstep(0.,.13,abs(u-(1.-f)));vec3 k=vec3(.14,.19,.23)+vec3(.24,.30,.35)*smoothstep(.25,.95,n)+vec3(.42,.50,.56)*top*smoothstep(.25,.7,n);
 float a=zone*lie*(.60+.30*top);o=vec4(k*a,a);}`
const JET_FS=FALLFN+`uniform float k;void main(){float e=1.-pow(abs(U.x*2.-1.),2.6);float n=strands(U.x*60.+7.,U.y*.36,t);float a=e*k*(.42+.55*n);a*=smoothstep(0.,.05,U.y);o=vec4(mix(vec3(.24,.32,.40),vec3(.82,.90,.97),n)*a,a);}`
const STREAK_FS=`uniform vec3 col;void main(){float a=(1.-pow(abs(U.y*2.-1.),2.))*smoothstep(0.,.35,U.x)*(1.-smoothstep(.72,1.,U.x))*U.z;o=vec4(col*U.w*a,a*.8);}`
const RIVER_FS=`uniform sampler2D s;uniform float flow,run,spill,foam;
void main(){vec2 R=vec2(1568.,1120.);vec4 c=texture(s,P/R);
 float L=P.x<222.?mix(1056.,1030.,smoothstep(60.,222.,P.x)):P.x<1415.?1015.-(P.x-240.)*.0515:954.5+(P.x-1415.)*.93;
 L+=2.2*sin(P.x*.03-flow*.05)+1.6*sin(P.x*.071+t*2.);float d=P.y-L;
 if(d>0.){float pz=1.+d*.012;
  float n1=vn(vec2((P.x-flow)*.011/pz*1.6,d*.10)),n2=vn(vec2((P.x-flow*1.25)*.034/pz,d*.23+5.)),n=n1*.62+n2*.45;
  vec2 rf=vec2(P.x+(n-.5)*46.*(.4+run*.6),L-d*2.3-(n2-.5)*34.);vec3 r=texture(s,vec2(rf.x,max(rf.y,0.))/R).rgb;
  vec3 k=mix(vec3(.018,.030,.040),r*vec3(.62,.72,.80),.62);k=mix(k,c.rgb*.6,.34*exp(-d/26.));
  k+=vec3(.20,.27,.34)*smoothstep(.66,.95,n)*(.35+.55*run);
  // тёплая дорожка фонаря
  k+=vec3(.70,.40,.13)*exp(-pow((P.x-1400.+(n-.5)*150.)/80.,2.))*smoothstep(.42,.8,n)*exp(-d/110.)*.8;
  // пена: у подножия порога и за колесом, только по течению вправо
  float e1=exp(-pow((P.x-258.)/88.,2.)-d/34.)*spill,e2=smoothstep(520.,650.,P.x)*(1.-smoothstep(1000.,1440.,P.x))*exp(-pow((d-26.-(P.x-900.)*.03)/30.,2.))*foam;
  float f=vn(vec2((P.x-flow*1.1)*.030,d*.16+2.))*.6+vn(vec2((P.x-flow*1.1)*.085,d*.34))*.5;k=mix(k,vec3(.60,.68,.74),smoothstep(.50,.80,f+.42*(e1+e2)-.12)*clamp(e1+e2*1.05,0.,1.)*.86);
  // точки дождя
  vec2 g=vec2(P.x/26.,d/(9.*pz)),id=floor(g);float ph=fract(h21(id)+t*1.7);vec2 z=fract(g)-.5;float ring=exp(-pow((length(z*vec2(1.,1.5))-ph*.45)/.07,2.))*(1.-ph)*step(.62,h21(id+3.));k+=vec3(.32,.40,.48)*ring*.42;
  c.rgb=mix(c.rgb,k,smoothstep(0.,3.,d));}
 // водяная пыль у колеса
 float m=fbm(vec2(P.x*.006-t*.35,P.y*.008+t*.18));c.rgb+=vec3(.30,.38,.46)*smoothstep(.30,.75,m)*exp(-pow((P.x-690.)/300.,2.)-pow((P.y-985.)/105.,2.))*foam*.55;
 o=vec4(c.rgb,1.);}`
const MPOST_FS=`uniform sampler2D s,m;uniform vec3 cam9;uniform vec2 jolt;uniform float rain,k,lamp,key;
float drops(vec2 p,float n,float sp,float ln){p.x+=p.y*.07;float id=floor(p.x/n);float h=h21(vec2(id,n));float y=fract((p.y/1120.)*.62-t*sp*(.85+.3*h)+h*17.);float x=abs(fract(p.x/n)-.5-.3*(h-.5));return smoothstep(.055,.0,x)*smoothstep(0.,ln*.2,y)*(1.-smoothstep(ln*.6,ln,y))*step(.34,h21(vec2(id,n+4.)));}
void main(){vec2 R=vec2(1568.,1120.),q=(P-R*.5-jolt)/cam9.z+cam9.xy;q=clamp(q,vec2(1.),R-1.);vec3 c=texture(s,q/R).rgb;
 float l=length((q-vec2(1454.,540.))*vec2(1.,.9));c+=vec3(1.,.60,.24)*(exp(-l/70.)*.34+exp(-l/240.)*.12)*lamp;
 vec3 rc=vec3(.42,.50,.60)+vec3(.9,.5,.16)*exp(-l/230.)*1.3;
 c+=rc*(drops(q,17.,1.9,.10)*.16+drops(q*1.0+300.,31.,2.5,.17)*.26+drops(q+700.,73.,3.3,.26)*.30)*rain;
 c*=1.14+key*(.24+.95*exp(-dot((q-vec2(505.,170.))/vec2(170.,120.),(q-vec2(505.,170.))/vec2(170.,120.))));
 float v=length((P-R*.5)/vec2(1060.,800.));c*=1.-.42*smoothstep(.5,1.2,v);c=c/(1.+.12*c);
 float a=texture(m,P/R).a*k;o=vec4(c*a,a);}`
function initMill(S){S.make('mbg',MBG_FS);S.make('crop',CROP_FS);S.make('mwheel',WHEEL_FS);S.make('held',HELD_FS);S.make('jet',JET_FS);S.make('streak',STREAK_FS);S.make('river',RIVER_FS);S.make('mpost',MPOST_FS);S.make('pt',POINT_FS);S.make('disc',DISC_FS)}
function streaks9(S,col,list){if(!list.length)return;let v=[];for(let [x,y,vx,vy,w,ln,a,b=1]of list){let l=Math.hypot(vx,vy)||1,ux=vx/l,uy=vy/l,L=Math.max(w*1.4,Math.min(ln,l*.022)),p=[[0,0],[1,0],[0,1],[1,0],[0,1],[1,1]];for(let [i,j]of p)v.push(x+ux*L*(i-.5)*2-uy*w*(j-.5)*2,y+uy*L*(i-.5)*2+ux*w*(j-.5)*2,i,j,a,b)}S.use('streak',{col});S.tri(new Float32Array(v),null,S.g.TRIANGLES)}
function drawMill(S,t,o={}){
 let [hx,hy]=HUB9,G=1500,turn=millTurn(t),om=millSpeed(t),run=om/MILL.w
 let gate=ss9(1.05,1.40,t),lift=mx9(0,64,cl9((t-1.05)/.36)**.8)+(t>1.05?3*Math.sin((t-1.05)*38)*Math.exp(-(t-1.05)*7):0)
 let spill=1-ss9(1.5,3.3,t),pond=1-ss9(2.3,5.2,t),jet=ss9(1.36,1.48,t),load=ss9(1.72,2.5,t),rush=t*1.15+(t>1.2?(t-1.2)*1.5:0)
 let flow=t*46+(t>MILL.go?170*((t-MILL.go)-1.3*(1-Math.exp(-(t-MILL.go)/1.3))):0),foam=.12+.88*ss9(2.5,4.2,t),lamp=1+.05*Math.sin(t*11)+.04*Math.sin(t*23.7)
 // стук: четыре раза за оборот по всему срубу проходит короткая дрожь
 let beat=turn/(Math.PI/2),lastBeat=0,bt=9;for(let u=t;u>Math.max(MILL.go,t-1);u-=.01)if(Math.floor(millTurn(u)/(Math.PI/2))!==Math.floor(millTurn(u-.01)/(Math.PI/2))){bt=t-u;break}
 let knock=bt<1?Math.exp(-bt*16)*Math.sin(bt*70)*run:0,thud=t>MILL.contact?Math.exp(-(t-MILL.contact)*9)*Math.sin((t-MILL.contact)*55):0,snap=t>MILL.go?Math.exp(-(t-MILL.go)*8)*Math.sin((t-MILL.go)*48):0
 S.t=t;S.cam=[0,0,1,0]
 S.target('scene',W9,H9)
 S.full('mbg',{bg:'m_bg',wheel:'m_wheel',spill,gate,load,rush,turn,pond})
 {let v=[],x0=463,x1=526;for(let [i,j]of[[0,0],[1,0],[0,1],[1,1]]){let x=mx9(x0,x1,i),y=(j?mx9(212,207,i):mx9(126,96,i))-lift;v.push(x,y,i,j,i,j)}S.use('crop',{a:'m_bg',rect:[372/1568,800/1120,62/1568,150/1120],dim:4.1});S.tri(new Float32Array(v))}
 // верёвка затвора: натягивается, потом тянет доску вверх
 {let ten=ss9(.62,.95,t),sag=(1-ten)*9*Math.sin(t*3)+ten*2*Math.sin(t*60)*Math.exp(-Math.max(0,t-.95)*5);streaks9(S,[.21,.165,.11],[[494+sag,20-lift*.5,0,-9000,4.6,150,1,.55],[493+sag,20-lift*.5,0,-9000,2.6,150,1,1.25]])}
 S.full('held',{turn,load})
 S.sprite('mwheel',{a:'m_wheel',nm:'m_norm',turn,load,wet:.75+.25*load,lamp},hx+thud*1.6,hy+thud*2.4+snap*2+knock*1.2,WS9,WS9,-turn)
 // струя с жёлоба: ускоряется, поэтому книзу тоньше
 let hit=[597,284],T0=.30,fr=cl9((t-1.40)/T0)
 if(jet>0){let v=[],n=14;for(let i=0;i<=n;i++){let q=i/n*fr,tm=q*T0,x=541+175*tm+30*tm*tm,y=207+45*tm+.5*G*tm*tm,w=(33-9*q)*(1+.05*Math.sin(t*31+q*9));for(let s of[0,1])v.push(x+(s?w:-w),y,s,q,s,q)}S.use('jet',{k:jet});S.tri(new Float32Array(v))}
 let D=[],W=[]
 // удар струи о лопасть
 if(t>1.68)for(let i=0;i<64;i++){let life=.38+.34*hs9(i+3),b=t-((t*1+hs9(i)*life)%life),q=t-b;if(b<1.68)continue;let sd=Math.floor(b/life)*7+i,k=mx9(1.25,.62,run),a=Math.PI*(1.08+.84*hs9(sd+20)),sp=(110+330*hs9(sd+40))*k,vx=Math.cos(a)*sp-70*run,vy=Math.sin(a)*sp;D.push([hit[0]+vx*q,hit[1]+vy*q+.5*G*q*q,vx,vy+G*q,1.6+1.6*hs9(sd),24,.75*(1-q/life),.95])}
 // пролив с лопастей: летит с их скоростью, потом падает
 if(t>1.9)for(let i=0;i<150;i++){let life=.55+.3*hs9(i+5),q=(t+hs9(i)*life)%life,b=t-q;if(b<1.95)continue;let sd=Math.floor((t+hs9(i)*life)/life)*13+i,a=mx9(2.25,3.7,Math.pow(hs9(sd+2),.7)),r=WR9*(.90+.09*hs9(sd+6)),o9=millSpeed(b),x=hx+r*Math.cos(a),y=hy-r*Math.sin(a),vx=-Math.sin(a)*o9*r*.9-30*hs9(sd+7),vy=-Math.cos(a)*o9*r*.9;let Y=y+vy*q+.5*G*q*q;if(Y>1010)continue;D.push([x+vx*q,Y,vx,vy+G*q,1.4+1.5*hs9(sd+1),26,.62*load*(1-.5*q/life),.85])}
 // правая сторона поднимается и роняет воду, взятую из реки
 if(run>.05)for(let i=0;i<110;i++){let life=.5+.35*hs9(i+15),q=(t+hs9(i+60)*life)%life,b=t-q,sd=Math.floor((t+hs9(i+60)*life)/life)*17+i,a=mx9(-.92,.35,hs9(sd+2)**1.6),r=WR9*(.9+.1*hs9(sd+6)),o9=millSpeed(b);if(o9<.2)continue;let x=hx+r*Math.cos(a),y=hy-r*Math.sin(a),vx=-Math.sin(a)*o9*r*.92,vy=-Math.cos(a)*o9*r*.92,X=x+vx*q,Y=y+vy*q+.5*G*q*q;if(Y>992)continue;let warm=Math.exp(-Math.hypot(X-1454,Y-540)/330);W.push([X,Y,vx,vy+G*q,1.3+1.5*hs9(sd+1),24,.62*run*(1-.6*q/life),1+warm])}
 // из-под доски вырывается вода
 if(t>1.06&&t<2)for(let i=0;i<130;i++){let life=.34+.3*hs9(i+700),q=(t+hs9(i+710)*life)%life,b=t-q;if(b<1.06||b>1.6)continue;let vx=170+260*hs9(i+720),vy=-(10+150*hs9(i+730))*(1.2-.8*cl9((b-1.06)/.5));D.push([522+vx*q,203+vy*q+.5*G*q*q,vx,vy+G*q,1.8+2.6*hs9(i+740),30,.95*(1-q/life),1.05])}
 // тяжёлая пена у щели: вода идёт массой, а не россыпью
 if(t>1.06&&t<2.3){let F=[],on=ss9(1.06,1.2,t)*(1-ss9(1.7,2.3,t));for(let i=0;i<70;i++){let life=.26+.2*hs9(i+800),q=(t+hs9(i+810)*life)%life;if(t-q<1.05)continue;let vx=190+200*hs9(i+820),vy=-30-90*hs9(i+830);F.push([516+vx*q,206+vy*q+.5*G*q*q,.12*on*(1-q/life),hs9(i),20+30*hs9(i+840)*(.6+q/life),.6])}S.points('pt',{col:[.92,.96,1],col2:[.55,.66,.78]},F)}
 streaks9(S,[.80,.89,.98],D);streaks9(S,[.95,.86,.72],W)
 // со стропил на каждый стук срываются капли
 if(bt<.75){let R=[],n=Math.floor(beat);for(let i=0;i<34;i++){let q=bt-.2*hs9(i+n*9);if(q<0)continue;let x=600+hs9(i*3+n)*820,y0=mx9(226,150,(x-560)/900)+16,Y=y0+.5*G*q*q;R.push([x,Y,-20,G*q,1.7,24,.8*run*(1-bt/.8),1])}streaks9(S,[.86,.90,.95],R)}
 S.target('wet',W9,H9);S.full('river',{s:'scene',flow,run,spill:pond,foam})
 // камера сначала рядом с затвором, потом отступает вместе с тяжестью колеса
 let e=ss9(1.78,3.1,t),z=mx9(1.72,1.0,e)+.035*ss9(5,9,t),half=[784/z,560/z],c=[Math.max(half[0],mx9(590,784,e)),Math.max(half[1],mx9(330,560,e))]
 let zin=ss9(0,.46,t),mp=o.map||[784,560,190];S.target('mask',392,280)
 if(t<.47){let v=[],r=mp[2]*(1+zin*2)+Math.max(0,(zin-.45)/.55)**2*1500;S.use('disc',{});for(let i=0;i<4;i++)v.push(i%2?W9:0,i>1?H9:0,mx9(mp[0],784,zin),mx9(mp[1],560,zin),r,0);S.tri(new Float32Array(v))}else full9(S)
 S.target(null)
 S.full('mpost',{s:'wet',m:'mask',cam9:[c[0],c[1],z],jolt:[0,(thud*3+snap*4+knock*1.6)],rain:1-.35*ss9(5,8.6,t),k:o.stay?1:1-ss9(8.62,9,t),lamp,key:1-ss9(1.8,3.2,t)})
}

export { stageGL, initFlight, drawFlight, initHill, drawHill, initMill, drawMill, FL, HILL, MILL };
