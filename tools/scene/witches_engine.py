"""B5: the drawing code of the accepted pictures of «The Seventh Spoon», cut out of the review pages for the game.

    python tools/scene/witches_engine.py <folder with the frozen sources>

The sources are not in the repository (they are hundreds of megabytes of review pages); `sources.json` beside the modules
names every file this was made of. The corrections («Исправлено») are already in `fixed.js`, once: nothing is patched here
except what turns a review page into a layer of the board. Every replacement must meet its text exactly as often as said.

What goes away: the words of the script, the rehearsal routes, the dice, the shelves of the review page, the party that
stood in for the heroes. What is added: a sheet of its own for the pictures over the board (`sheet`), and the word of the
board about who stands on the map now (`who`, `now`).
"""
import hashlib, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'frontend/src/game/scene/witches/engine'
DEC = json.JSONDecoder()


def js(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'))


class Text:
    def __init__(self, name, s):
        self.name, self.s = name, s

    def sub(self, old, new, n=1):
        had = self.s.count(old)
        if had != n:
            raise SystemExit(f'{self.name}: «{old[:90]}» is met {had} times, {n} expected')
        self.s = self.s.replace(old, new)
        return self

    def cut(self, a, b, new=''):
        """Everything from the first `a` up to the next `b` (which stays)."""
        i = self.s.index(a)
        j = self.s.index(b, i + len(a))
        self.s = self.s[:i] + new + self.s[j:]
        return self

    def table(self, name, fn):
        """A JSON table `name=...` goes through `fn`."""
        i = self.s.index(name + '=') + len(name) + 1
        v, j = DEC.raw_decode(self.s, i)
        self.s = self.s[:i] + js(fn(v)) + self.s[j:]
        return self


# The knock of the watch is one and the same everywhere: two blows 264 ms apart and, where there is an answer, the answer
# 715 ms after the second one. The hand comes off the wood between the two blows: a third of the way, as a wrist does it.
def knocks(t):
    t.sub(""" for(let b of beats){
 let t=(p-b)*span
 if(t>-.24&&t<.55){
 let hit=t<0?s(-.24,0,t):1-s(0,.35,t)
 dip+=hit;reply(""", """ for(let [j,b] of beats.entries()){
 let t=(p-b)*span,near=j?(b-beats[j-1])*span/2:1,far=j<beats.length-1?(beats[j+1]-b)*span/2:1
 if(t>-.24&&t<.55){
 let up=min(.24,near),down=min(.35,far),low=t<0?near<.24?.34:0:far<.35?.34:0
 let hit=t<0?t<-up?0:low+(1-low)*s(-up,0,t):t>down?0:low+(1-low)*(1-s(0,down,t))
 dip=max(dip,hit);reply(""")
    # at Fyodor's bed: two blows, and once a weak answer
    t.sub(" alpha(win(.091,.54,.116),()=>clicks(-67,0,[.2,.36]))\n alpha(win(.515,.94,.13),()=>{if(!v)pose(164,2,()=>clicks(0,0,[.69],true,.92,true),.524)",
          " alpha(v?win(.091,.54,.116):win(.091,.42,.09),()=>clicks(-67,0,[.2,.2433]))\n alpha(v?win(.515,.94,.13):win(.27,.76,.08),()=>{if(!v)pose(164,2,()=>clicks(0,0,[.3605],true,.92,true),.524)")
    t.sub("clicks(651,553,[.2,.36]);if(!v)clicks(917,521,[.69],true,.92,true)", "clicks(651,553,[.2,.2433]);if(!v)clicks(917,521,[.3605],true,.92,true)")
    # and when nobody answers any more
    t.sub("clicks(0,0,[.613,.761])", "clicks(0,0,[.613,.6638])").sub("clicks(765,761,[.613,.761],false,.75)", "clicks(765,761,[.613,.6638],false,.75)")


def block(lines, a, b):
    return '\n'.join(lines[a - 1:b])


def find(lines, start, begin=0):
    return next(i + 1 for i in range(begin, len(lines)) if lines[i].startswith(start))


# The blue leaf of the picture `door` turns on its hinges as a stiff board: the hinge edge (L) and the ground (Y) stay, the face
# (up to F) opens out by the cosine, the narrow side of the board (F to R) goes out of sight, the handle keeps its round rose.
# In the picture it stands open towards the one who looks; shut it meets the other post (E). `u` is how far it has turned.
LEAF = """let boards9=null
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
"""
# A gate is one picture of two boards that meet in the middle, their hinges at its outer ends. Each board stands upright on
# its own hinge: its foot goes round, its height stays its height, its shadow falls the way every shadow falls there.
GATES = """function gates(k,x,y,w,h,u,A=1.26,sx=8,sy=11,a=.66){
 const th=A*u,half=(im,z,dx,dy)=>{c.save();c.translate(x+z*w/2+dx,y+dy);c.transform(cos(th),z*sin(th),0,1,0,0);c.drawImage(im,z<0?0:im.width/2,0,im.width/2,im.height,z<0?0:-w/2,-h/2,w/2,h);c.restore()}
 for(let z of [-1,1])alpha(a,()=>half(shape(k),z,sx,sy))
 for(let z of [-1,1]){half(tex(k),z,0,0);alpha(.34*sin(th),()=>half(shape(k),z,0,0))}}
"""
# The painted wattle of the yard runs on under its gate. Between the hinges the ground goes on instead (the same painting,
# mirrored down from the line of the gate), and the painted post stands at either hinge.
WAY = """let way9=null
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
"""


# Two large pictures that follow one another: each used to be half there at the change, and the board with the heroes looked through
# both. The one that goes stays whole until the next one is. Which one is next is known from the frame before: every frame of a
# show names all its pictures.
RELAY = """let wins9=[],now9=[],mark9=''
function relay9(){let k=id+'.'+v;wins9=mark9===k?now9:[];now9=[];mark9=k}
function hold9(a,b,w){
 w=min(w,(b-a)*.39);let i=now9.push([a,b,w]),z=b-w,e=b
 for(let q of wins9.slice(i))if(q[0]<b&&q[1]>b){z=max(z,q[0]+q[2]);e=max(b,z+.6*w);break}
 return s(a,a+w)*(1-s(z,e))}
"""


def follow(t) -> None:
    t.sub("function vision(k,a=0,b=1,w=920,x=784,y=544,fade=.062){\n let f=win(a,b,fade),", RELAY + "function vision(k,a=0,b=1,w=920,x=784,y=544,fade=.062){\n let f=hold9(a,b,fade),")
    t.sub("alpha(win(a,b,fade),()=>{", "alpha(hold9(a,b,fade),()=>{")
    t.sub(" frame={scene,id,v,p,pins:{},people:[],layers:[],exits:[],guests:[],events:[],t:T}", " relay9()\n frame={scene,id,v,p,pins:{},people:[],layers:[],exits:[],guests:[],events:[],t:T}")


# The gates of the wedding, the same text as in the hand-over's sunset (`fair.mjs`): a pair of boards between two posts each.
CUTS, BOARDS = Path(__file__).with_name('fair_gates.js').read_text('utf8').split('//---- every frame\n')


def hill(s: str) -> str:
    """The seventh blow comes out of the cauldron of the map itself: one dolly towards one point that does not move (`HILL.near`).
    The rim of the picture lies on the rim of the map from the first frame to the last, the board under it comes closer by the
    same measure, and the seven spoons strike where they strike on the map: the mother from above. Nothing goes by way of a
    second sheet, so a weak card fills the screen once instead of three times."""
    t = Text('claude_hill.js', s)
    # the hand that was stopped stays until the wrist is whole: the board and its heroes do not look through the change
    t.sub("if(t>2.98&&t<4.5){let q=ss9(2.98,3.26,t)*(1-ss9(4.3,4.48,t)),", "if(t>2.98&&t<4.6){let q=ss9(2.98,3.26,t)*(1-ss9(4.47,4.6,t)),")
    # the marks of the map, clockwise from the right; the sleeves in the order of those who stand there
    t.sub(" at:[71,123,174,226,277,329,20].map(a=>a*Math.PI/180)}", """ at:[-26,164,62,15,116,211,269].map(a=>a*Math.PI/180),
 // `z` is the size of the close picture (1 = as painted), `k` how much closer the map is; `x`,`y` is the point that stands still
 near:(t,map)=>{let z0=map[2]/420,z=track9([[0,z0],[.1,z0+.018],[.28,z0+.128],[.46,z0+.25],[.95,.85],[2.2,1]],t),q=1-z0
  return {z,k:z/z0,x:780+(map[0]-780)/q,y:568+(map[1]-568)/q}},
 // how far the picture has come out of the rim, how soft its edge is, how much of it is there; and the hands with their spoons
 lead:t=>[...track9([[0,436,18],[.07,440,24],[.2,540,90],[.46,1000,300],[.64,2600,500]],t),ss9(.0,.066,t)],hands:t=>ss9(.03,.15,t)}""")
    t.sub("uniform float ang[7];\nconst vec2 C", "uniform float ang[7];uniform vec3 lead;\nconst vec2 C")
    t.sub(" vec3 k=texture(pot,P/vec2(1568.,1120.)).rgb*1.28;\n float fog=", " vec3 k=texture(pot,1.-abs(1.-mod(P/vec2(1568.,1120.),2.))).rgb;\n"
          " // over and under the painting its ground goes on: mirrored at first, then with the rock of its sides, for a mirror would show a second cauldron\n"
          " float e=max(-P.y,P.y-1120.);if(e>0.){float g=250.-abs(mod(e,500.)-250.);k=mix(k,textureLod(pot,vec2(P.y<0.?1568.-g:g,1120.-abs(1120.-mod(P.x+170.,2240.)))/vec2(1568.,1120.),0.).rgb,smoothstep(0.,95.,e));}\n"
          " k*=1.28;\n float fog=r<330.?0.:")
    # the water is reckoned only where it is seen, the two faces only when they are
    t.sub(" vec3 f0=texture(shut,fuv).rgb,f1=texture(open,fuv).rgb;", " vec3 f0=vec3(0.),f1=f0;if(face>0.&&out9<1.){f0=texture(shut,fuv).rgb;f1=texture(open,fuv).rgb;}")
    t.sub(" vec2 g9=d*.0068;g9+=.55*vec2(vn(", " float rd=0.,rd2=0.;if(r<367.){vec2 g9=d*.0068;g9+=.55*vec2(vn(")
    t.sub("float rd=1.-abs(2.*vn(g9*vec2(1.5,2.7)-vec2(wind*1.9,0.))-1.),rd2=1.-abs(2.*vn(g9*vec2(3.1,5.2)+vec2(-wind*2.6,9.))-1.);", "rd=1.-abs(2.*vn(g9*vec2(1.5,2.7)-vec2(wind*1.9,0.))-1.);rd2=1.-abs(2.*vn(g9*vec2(3.1,5.2)+vec2(-wind*2.6,9.))-1.);}")
    t.sub(" for(int i=0;i<7;i++){if(i==6&&notch<=0.)continue;", " if(r>300.)for(int i=0;i<7;i++){if(i==6&&notch<=0.)continue;")
    t.sub(" k*=mix(vec3(1.),vec3(.72,.82,1.05),cold);\n o=vec4(k,1.);}", " k*=mix(vec3(1.),vec3(.72,.82,1.05),cold);\n o=vec4(k,1.)*lead.z*(1.-smoothstep(lead.x,lead.x+lead.y,r));}")
    t.sub(" S.t=t;let hit=t-.46,z=ss9(0,.34,t),[cx,cy]=POT9\n", " S.t=t;let hit=t-.46,[cx,cy]=POT9\n")
    t.sub(" let m0=o.map||[840,504,176],enter=t<.4\n", " let near=HILL.near(t,o.map||[840,504,195]),lead=HILL.lead(t),hands=HILL.hands(t)\n")
    t.sub("  S.target('scene',W9,H9)\n", "  S.target(null)\n")
    t.sub("  S.cam=[cx,cy,1+.05*ss9(.5,2.2,t)+.95*dive*dive,0]\n  S.full('pot',{", "  S.cam=dive?[cx,cy,1+dive*dive,0]:[near.x,near.y,near.z,0]\n  pot9(S,lead,{")
    t.sub("cold:ss9(.46,1.2,t)*.6,ang:HILL.at})", "cold:ss9(.46,1.2,t)*.6,ang:HILL.at,lead})")
    t.sub("tint:[0,0,0,.52-.2*lift]", "tint:[0,0,0,(.52-.2*lift)*hands]").sub("tint:[.74,.80,.98,1],rim:[-.02*Math.cos(rot+.8),.012],rimc:[.16,.22,.34]", "tint:[.74,.80,.98,hands],rim:[-.02*Math.cos(rot+.8),.012],rimc:[.16,.22,.34]")
    t.sub("ash.push([x,y,.34*(.4+.6*hs9(i+2))", "ash.push([x,y,ss9(.1,.5,t)*.34*(.4+.6*hs9(i+2))")
    t.sub("{let f=initHill;initHill=S=>{f(S);S.make('disc',DISC_FS);S.make('zoomin',ZOOM_FS)}}\n", "")
    a, b = t.s.index("  // общий вход: котёл карты вырастает в большой котёл\n"), t.s.index(" }else S.target(null)\n S.t=t\n")
    t.s = t.s[:a] + t.s[b:]
    t.sub("function drawHill(S,t,o={}){", """// the ground with the cauldron, as far as it is seen: within the screen and within what has come out of the rim
function pot9(S,lead,u){
 let [x,y,z]=S.cam,R=lead[0]+lead[1],[cx,cy]=POT9,l=Math.max(cx-R,x-x/z),r=Math.min(cx+R,x+(W9-x)/z),a=Math.max(cy-R,y-y/z),b=Math.min(cy+R,y+(H9-y)/z)
 S.use('pot',u);S.tri(new Float32Array([l,a,0,0,0,0,r,a,0,0,0,0,l,b,0,0,0,0,r,b,0,0,0,0]))}
function drawHill(S,t,o={}){""")
    return t.s


def build(src: Path):
    eng = src / 'engine'
    L = (eng / 'fixed.js').read_text('utf8').split('\n')
    at = {k: find(L, k) for k in ('function program8', 'function fieldRenderer8', 'function courtRenderer8', 'function rooms9', 'function grove9', 'function fair9', 'const options9', 'function publicPose', 'const shots=', 'const smooth=', 'const ramp=')}
    out = {}

    # ---------------------------------------------------------------- the hill and the mill
    t = Text('field', block(L, at['function program8'], at['function courtRenderer8'] - 1))
    t.table('const MAPS', lambda m: {k: {'grid': v['grid'], 'points': v['points'], 'placements': [{'id': x['id'], 'xy': x['xy']} for x in v['placements']]} for k, v in m.items()})
    t.table(', CASES', lambda m: {'M10': {'art': {'flow': 'race'}}, 'M11': {'art': {'flow': 'bypass'}}, 'M12': {'art': {'flow': 'bypass'}}})
    i = t.s.index('ROUTES=')
    _, j = DEC.raw_decode(t.s, i + 7)
    t.s = t.s[:i] + 'ROUTES=0' + t.s[j:]
    t.cut('function choose()', 'function draw(dt)').sub('pose=q.pose||choose()', 'pose=q.pose')
    t.sub('$=id=>document.getElementById(id)', '$=()=>({checked:false,value:0})').sub("c=board.getContext('2d',{alpha:false})", "c=board.getContext('2d')")
    t.s = re.sub(r'^.*\b(?:party8|isolate)\(.*$\n', '', t.s, flags=re.M)
    # one renderer, two sheets: the board under the grid, or only the picture over it
    t.sub(" c.setTransform(rot?-1:1,0,0,rot?-1:1,rot?W:0,rot?H:0);c.lineJoin='round';c.lineCap='round'\n if(scene=='hill')summit()",
          " if(q.sheet==='over'){c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,W,H);c.lineJoin='round';c.lineCap='round';fx=true;story(act);return}\n"
          " c.setTransform(rot?-1:1,0,0,rot?-1:1,rot?W:0,rot?H:0);c.lineJoin='round';c.lineCap='round'\n if(scene=='hill')summit()")
    t.sub(' story(act)\n p=original', ' if(!q.quiet)story(act)\n p=original')
    # an early knock is answered by nobody: only the two blows of the players are seen
    t.sub("if(knock)for(let [start,x,force] of [[.12,784,1],[.23,784,1],[.43,366,.54],[.64,1202,1],[.75,1202,1]]){", "if(knock)for(let [start,x,force] of [[.12,784,1],[.1762,784,1],[.3283,366,.54],[.4453,1202,1],[.5015,1202,1]].filter(k=>!q.mute||k[1]===784)){")
    # the bank says which picture is asked for: one that is not there is named instead of an error of nothing
    t.sub("for(let [k,im] of Object.entries(bank))images.set(k,{im})", "images={get:k=>{const im=bank[k];if(!im)throw Error('Missing layer '+k);return {im}}}")
    # without a hand-over that stands all the time the cauldron keeps to its cell (7,4) with its rim and its fire; with one
    # (`whole`) everything round it is measured by the large one, the same from the first look at the hill to the last
    t.sub('const POT9S=.42,clamp9=(v,a,b)=>v<a?a:v>b?b:v', 'let POT9S=.274\nconst STAND9=[-26,15,62,116,164,211,269].map(a=>[840+291*Math.cos(a*Math.PI/180),504+291*Math.sin(a*Math.PI/180)])\nconst clamp9=(v,a,b)=>v<a?a:v>b?b:v')
    t.sub(' current=q.key\n', ' current=q.key;POT9S=q.whole?1:.274\n')
    # its fire and the faces in the water as in D10.1, so that a blow of the hand-over begins and ends on the same picture
    t.sub("glow(766,562,92,'#ff661c'", "glow(800,540,72,'#ff661c'").sub('glow(771+14*sin(i)-40*k,556+12*cos(i)-56*k', 'glow(800+14*sin(i)-30*k,543+12*cos(i)-56*k')
    t.sub("  glow(842,522,124*POT9S,'#05101d',.6,82*POT9S)\n",
          "  c.save();c.beginPath();c.arc(840,504,42,0,TAU);c.clip();c.globalCompositeOperation='screen'\n"
          "  for(let j=0;j<7;j++){let a=marks[j].a,X=840+30*cos(a),Y=504+30*sin(a)+1.4*sin(3*t+j),w=people[j];if(w)at(X,Y,()=>{c.globalAlpha=.31;c.drawImage(w.tex,-6,-10,12,25)},a+pi*.5)}\n"
          "  for(let i=0;i<6;i++)arc(839,505,22+i*3,3.8+.05*sin(3*t+i),4.63+.13*sin(t+2*i),'#a2cde73f',1.33)\n"
          "  c.restore()\n  glow(842,510,124*POT9S,'#05101d',.6,82*POT9S)\n")
    # a hand-over may bring the whole circle of a blow, and Katrusya with the shadow the moon gives her
    t.sub("function assembly(key){\n let v=pose.visible,phase=pose.art.phase,hit=play?.hit||0,age=(play?.elapsed||0)-.46\n",
          "function assembly(key){\n let v=pose.visible,phase=pose.art.phase,hit=play?.hit||0,age=(play?.elapsed||0)-.46\n")
    # it stands in the place of exactly those it is given; who flies away or has fallen is drawn as ever, and so is everybody
    # else on the hill; the thread is ours alone. A whole one leaves the grass to the map, whose wind never starts anew
    t.sub(' swayingGrass(wind)\n', " if(q.whole)swayingGrass(wind)\n"
          " let given=v.filter(k=>RITE9.includes(k)&&!(k==='kat'&&q.katLeave!=null||q.leave&&['mom','yav','kat'].includes(k)||k==='mom'&&(phase==='broken'||q.fall!=null)))\n"
          " let brought=q.ritual&&(hit||q.whole)?q.ritual(c,hit,age+.46,given,+pose.art.spent||0):null\n"
          " if(brought){frame.way=brought.way;if(brought.thread&&(q.quiet||!['jerk','HW','HG'].includes(key)))gilt(...brought.thread,1.45);v=v.filter(k=>!given.includes(k))}\n"
          " if(!brought&&!q.whole)swayingGrass(wind)\n").sub('function assembly(key){\n', "const RITE9=['kat','yav','mom','w1','w2','w3','w4','w5','pot','bucket']\nfunction assembly(key){\n")
    # those of the circle whom the map draws itself start from the very place they have in it
    t.sub("x=mix(x+dx,791+dx,z);y=mix(y+dy,-146,z)", "if(q.whole&&i<7){x=STAND9[i][0]-sx-dx;y=STAND9[i][1]-sy-dy}\n   x=mix(x+dx,791+dx,z);y=mix(y+dy,-146,z)")
    t.sub("let [x,y]=xy[id],a=Math.atan2(y+dy+sy-504,x+dx+sx-840)", "let [x,y]=xy[id],a=q.whole?Math.atan2(STAND9[i][1]-504,STAND9[i][0]-840):Math.atan2(y+dy+sy-504,x+dx+sx-840)")
    t.sub("[bx,by]=mark('yav')", "[bx,by]=q.whole?[1120,399]:mark('yav')")
    t.sub("alpha(.41,()=>pic('trace',819,284,52,56,-.08))", "alpha(q.whole?.34:.41,()=>q.whole?pic('trace',944,331,44,41,-.08):pic('trace',819,284,52,56,-.08))")
    # the cloth between the two belongs to the circle: once one of them flies or lies there it is gone with the hands that held it
    t.sub("if(v.includes('mom')&&v.includes('kat')&&!q.leave){", "if(v.includes('mom')&&v.includes('kat')&&!q.leave&&!q.whole){")
    # who lies there lies on the shadows, not under them
    t.sub("{actor('stillMother',x,y,127,.23,0);continue}", "{lying=[x,y];continue}").sub(" let people=[]\n", " let people=[],lying=null\n")
    t.sub("kat&&v.includes('mom')?cl(progress/6)", "kat&&pose.visible.includes('mom')?cl(progress/6)")
    t.sub("if(i<7&&v.includes('pot')&&fade===0)", "if(i<7&&pose.visible.includes('pot')&&fade===0)")
    t.sub("  if(pose.art.gold)gilt(810,522,878,376,818,509,829,442,1.45)\n }\n if(v.includes('bucket'))", "  if(pose.art.gold&&v.includes('mom'))gilt(810,522,878,376,818,509,829,442,1.45)\n }\n if(v.includes('bucket'))")
    t.sub("let {id,x,y,w,h,sil,flip}=a\n", "let {id,x,y,w,h,sil,flip}=a\n  if(id==='kat'&&q.kat)continue\n")
    t.sub(" for(let a of people){\n  const {x,y,w,h,id,tex,i,flip}=a\n", " if(q.kat)for(let {id,x,y,h} of people)if(id==='kat')q.kat(c,x,y+.44*h,min(6,hit?hit-Number(age<0):n))\n for(let a of people){\n  const {x,y,w,h,id,tex,i,flip}=a\n")
    # (Katrusya comes with the shadow of hers in one picture)
    t.sub("min(6,hit?hit-Number(age<0):n))\n", "min(6,hit?hit-Number(age<0):n))\n if(lying)actor('stillMother',...lying,127,.23,0)\n")
    t.sub("const {x,y,w,h,id,tex,i,flip}=a\n  frame.cast.push(id)\n", "const {x,y,w,h,id,tex,i,flip}=a\n  frame.cast.push(id)\n  if(id==='kat'&&q.kat)continue\n")
    t.sub("alpha(w,()=>gilt(817,543,888+(z==='jerk'?24*sin(T*11):0),367,831,461,906,442,3))", "let [a,b,X,Y,d,h,C,D]=frame.way||[817,543,888,367,831,461,906,442]\n alpha(w,()=>gilt(a,b,X+(z==='jerk'?24*sin(T*11):0),Y,d,h,C,D,3))")
    t.s += "\nexport { fieldRenderer8 };\n"
    out['field.js'] = t.s

    # ---------------------------------------------------------------- the house, the cellar, the slope, the court, the dawn
    t = Text('rooms', block(L, at['function rooms9'], at['function grove9'] - 1))
    t.table('const MAP', lambda m: {k: {'unit': v['unit'], 'rows': v['rows'], 'spots': v['spots'], 'points': v['points']} for k, v in m.items()})
    t.table('BOOK', lambda m: {k: [v[0]] for k, v in m.items()})
    t.table('PEOPLE', lambda m: {})
    t.table('HERO', lambda m: {k: 1 for k in m})
    t.table('DAWN', lambda m: {k: len(v) for k, v in m.items()})
    t.s = t.s.replace('DAWN[id].length', 'DAWN[id]')
    t.sub("pieces=['Засов','Ставня','Пёс','Свеча']", 'pieces=[]')
    t.sub("c=board.getContext('2d',{alpha:false})", "c=board.getContext('2d')")
    t.sub('Object.assign(images,bank);tabletop()', 'Object.setPrototypeOf(images,bank);tabletop()')
    # a figure stands on the board only when the board says it is there
    t.sub("function actor(name,k,x,y,size,ang=0,gait=0,breath=1,look=1){\n", "function actor(name,k,x,y,size,ang=0,gait=0,breath=1,look=1){\n if(onMap&&o.who&&!o.who(name))return\n")
    t.sub("onMap=true;floorLight()", "if(o.sheet==='over'){c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,W,H);\n"
          "  if(scene==='slope'){onMap=true;c.save();c.beginPath();c.rect(0,0,0,0);c.clip();watchmen();c.restore();onMap=false}\n"
          "  if(active||o.rest){stories[scene]()}else if(scene==='dawn'&&spoilers)lastPlate();return}\n onMap=true;floorLight()")
    t.sub("if(large()&&(active||inspection()))stories[scene]()\n else if(scene==\"dawn\"&&large()&&spoilers&&mode===2)lastPlate()", "")
    # `now`: the open facts of the map; `go`: a gesture runs. A gesture animates only what it is about (`busy` names its
    # card), everything else on the map stays what the facts say
    t.sub("function large(){", "const busy=(...k)=>!!o.go&&k.includes(no())\nfunction large(){")
    # the house
    t.sub("let n=no(),late=n>=10||is(9,2)&&p>.48,gone=n===12||n===11&&p>=.63", "const N=o.now;let n=N&&!o.go?1:no(),late=n>=10||is(9,2)&&p>.48,gone=n===12||n===11&&p>=.63")
    t.sub(" let heat=(n==11?1-.54*win(.085,.812,.147):1)-.22*after", " if(N&&!busy(9,11)){late=N.night;gone=!N.kat;sett=N.asleep?1:0;after=N.away?1:0}\n let heat=(n==11?1-.54*win(.085,.812,.147):1)-.22*after")
    t.sub(" let dark=n>=10?1:n==9&&v==2?s(.36,.88):0\n", " let dark=N&&!busy(9)?(N.night?1:0):n>=10?1:n==9&&v==2?s(.36,.88):0\n")
    t.sub("let shift=n==9? (v==0?s(0,.15):1):n>9?1:0", "let shift=N&&!busy(9)?(N.bench?1:0):n==9? (v==0?s(0,.15):1):n>9?1:0")
    t.sub("let draft=n>=12?1:n===11?s(.04,.18):0", "let draft=N&&!busy(11)?(N.away?1:0):n>=12?1:n===11?s(.04,.18):0")
    t.sub(" let [cx,cy]=spot('cellar');if(reveal>.65)pin('cellar')", " if(N&&!(busy(8,12)&&v)){reveal=N.cellar||N.hatch?1:0;opened=N.hatch?1:0}\n let [cx,cy]=spot('cellar');if(reveal>.65)pin('cellar')")
    t.sub("let seat=n>3||is(3)&&p>.26", "let seat=N&&!busy(3)?!!N.boot:n>3||is(3)&&p>.26")
    t.sub("let u=n==4?(v==0?s(.08,.84):v==1?1-s(.08,.84):v==2?1:0):0", "let u=N&&!(busy(4)&&v<2)?(N.kat==='kat2'?1:0):n==4?(v==0?s(.08,.84):v==1?1-s(.08,.84):v==2?1:0):0")
    t.sub("u>0&&u<1?'kat':'sew'", "u>0&&u<1||N&&N.bench?'kat':'sew'")
    t.sub("let prior=c.globalAlpha,portrait=active&&large()?", "let prior=c.globalAlpha,portrait=0&&active&&large()?")
    t.sub("let cover=!large()?0:", "let cover=1?0:")
    t.sub("if(n==2&&active&&large())c.globalAlpha*=1-win(0,v?.49:1)", "")
    # the watch: the cells they really stand on, the step they have really made
    t.sub("let n=no(),both=is(4,5),travelling=n==4&&v!=2,ring=n==7", "const N=o.now;let n=N&&!o.go?0:no(),both=is(4,5),travelling=n==4&&v!=2,ring=n==7")
    t.sub("let i=1,j=1\n if(n==2)", "let i=1,j=1\n if(N){i=N.p;j=N.d}else if(n==2)")
    t.sub("if(n==5||n==7||n==8){i=2;j=2}", "if(!N&&(n==5||n==7||n==8)){i=2;j=2}")
    t.sub(" let pinD=both||is(4,4)", " if(N&&!busy(5))pinP=pinP||N.pinp\n let pinD=both||is(4,4)")
    t.sub(" let pair=[]\n for(let a of [true,false]){\n let letter=a?'p':'d',index=a?i:j,k=letter+index,locked=a?pinP:pinD\n let x=spot(k),walk=0\n",
          " if(N&&!busy(5))pinD=pinD||N.pind\n let pair=[]\n for(let a of [true,false]){\n let letter=a?'p':'d',index=a?i:j,k=letter+index,locked=a?pinP:pinD\n if(N&&!index)continue\n let x=spot(k),walk=0,w=N?.walk?.[letter]\n"
          " if(w){x=route([...w.from,k],w.u);if(a&&pinD&&index==='al')x[1]+=74*sin(w.u*PI);walk=sin(PI*w.u)}\n")
    # whoever walks does it because the data have moved them; a card only tells about it
    t.sub("if(n==5&&v>=2&&!locked){", "if(!N&&n==5&&v>=2&&!locked){").sub("if(travelling&&!locked){", "if(!N&&travelling&&!locked){")
    t.sub("if(ring&&v!=6&&!locked||is(8,5)){", "if(!N&&(ring&&v!=6&&!locked||is(8,5))){")
    # the beater over the basin: raised while the thread holds it, on a twig, out of the way, or hanging as before
    t.sub("let n=no(),al=n==7&&v<3&&o.guards>0&&o.guards>0,hit=al?s(.08,.26):0,age=p-.26\n let lifted=n==6?1:al?1-hit:0",
          "let n=no(),al=n==7&&v<3&&o.guards>0,hit=al?s(.08,.26):0,age=p-.26,N=n!=6&&!al?o.now:null\n let lifted=n==6||N?.raised?1:al?1-hit:0")
    t.sub("let ox=-90+64*t,oy=-262-104*rise+84*hit", "let ox=-90+64*t-(N?.muted?74:0),oy=-262-104*rise+84*hit")
    t.sub("286,PI)},angle+.025*sin(T*4))", "286,PI)},angle+(N?.muted?.42:0)+.025*sin(T*4))")
    # a brace that has only scraped the lamp is not in the air: the lamp swings
    t.sub("let d=is(5,0)?s(.3,.68):0", "let d=is(5,0)?s(.3,.68):is(5,6)?.5*sin(p*span*7)*win(.12,.9,.2):0")
    t.sub("if(n==5&&v>=2&&active&&!large()){", "if(n==5&&v>=2&&v!=6&&active&&!large()){")
    t.sub("if(n==2){\n let u=s(.04,.93)", "if(n==2&&!N){\n let u=s(.04,.93)")
    t.sub("let alarm=n==7&&v<3&&p>=.26||is(8,5)", "let alarm=N&&!busy(7,8)?N.alarm:n==7&&v<3&&p>=.26||is(8,5)")
    t.sub(" for(let [i,a] of pair.entries()){\n if(o.mod&&!(o.guards & (1<<i)))continue;let {name,k,img:key,x:[x,y],locked,walk,attack}=a",
          " for(let a of pair){let i=a.name==='para'?0:1,mate=pair.find(b=>b!==a)\n let {name,k,img:key,x:[x,y],locked,walk,attack}=a")
    t.sub("tx=mix(tx,(pair[0].x[0]+pair[1].x[0])*.5,u);ty=mix(ty,593,u)}", "if(mate){tx=mix(tx,(x+mate.x[0])*.5,u);ty=mix(ty,593,u)}}")
    t.sub("let n=no()\n let [ox,oy]=spot('old')", "const N=o.now;let n=N&&!o.go?1:no()\n let [ox,oy]=spot('old')")
    t.sub("if(n<10&&!(is(6,6)||is(7,6)))watchmen()", "if(N||n<10&&!(is(6,6)||is(7,6)))watchmen()")
    t.sub("frame.hasIron=n!=1||v==0&&p>.24||v==1&&p<.53", "frame.hasIron=N&&!busy(1)?!N.oldout:n!=1||v==0&&p>.24||v==1&&p<.53")
    t.sub("if(!is(3,2)||p<.65)iron('rack'", "if(N&&!(busy(3)&&v==2)?!N.spare:!is(3,2)||p<.65)iron('rack'")
    t.sub("frame.rooster=!is(3,4)||p<.61", "frame.rooster=N&&!(busy(3)&&v==4)?!N.roostout:!is(3,4)||p<.61")
    t.sub("away=n==4&&v!=2?1:is(12,5)?2:0\n", "away=N&&!busy(4,12)?0:n==4&&v!=2?1:is(12,5)?2:0\n")
    t.sub("if(away!=1||u<1)actor('crow'", "if(N&&!N.crow&&!busy(4,12))delete frame.pins.crow;else if(away!=1||u<1)actor('crow'")
    t.sub("let n=no(),released=n==9&&[1,2,3,5,6].includes(v)&&p>.54", "const N=o.now;let n=N&&!o.go?0:no(),released=n==9&&[1,2,3,5,6].includes(v)&&p>.54||!!N?.shut&&!busy(9)")
    t.sub("if(z&&released&&[1,6].includes(v))", "if(z&&released&&(N?.shut&&!busy(9)||[1,6].includes(v)))")
    t.sub("if(coward<1)actor('devil'", "if(N&&!N.devil&&!busy(11))delete frame.pins.devil;else if(coward<1)actor('devil'")
    t.sub(" if(undo<1)item('braid'", " if(N&&!N.braid&&!busy(12))delete frame.pins.braid;else if(undo<1)item('braid'")
    t.sub("if(n>=10)for(let i=0;i<count;i++){", "if(N?N.braid&&!N.devil||busy(10,11,12):n>=10)for(let i=0;i<count;i++){")
    # the court
    t.sub("let n=no(),[wx,wy]=pin('well')", "let N=o.now,n=N&&!o.go?3:no(),[wx,wy]=pin('well')")
    t.sub("let op=n==1?win(.111,.53,.129):is(3,3)", "let op=N&&!busy(1,3,4)?0:n==1?s(.0314,.1945)*(1-s(.4642,.6147)):is(3,3)")
    # (`n==1`: 100 to 620 ms, shut from 1480 to 1960 ms of his running in; whoever goes out with the sabre shuts it behind him)
    t.sub("is(3,3)?s(.42,.74):n==4", "is(3,3)?s(.36,.58)*(1-s(.86,.985)):n==4")
    t.sub(" pose(gx-72,gy+49,()=>{cast('gate',81,11,153,59,0,.66);img('gate',73,0,149,57)},-1.42*op)", " if(N?.gate>op)op=N.gate\n gates('gate',gx+1,gy+49,149,57,op)\n posts()")
    t.sub(" img(scene+(modern?'Blue':'Ref'),784,560,W,H)\n", " img(scene+(modern?'Blue':'Ref'),784,560,W,H)\n if(modern&&scene=='court')way()\n")
    # who comes in at the gate comes from outside: from the edge of the map, when the boards have cleared the way
    t.sub("route(['gate',[525,842],'fed1'],u)", "route([[506,1130],[506,980],[506,862],'fed1'],u)").sub("let u=n==1?s(.149,.69)", "let u=n==1?s(0,.69)").sub("(n!=1||p>.155)", "(n!=1||p>.01)")
    t.sub("route(['gate',[613,771],[670,618],'yav'],yaw)", "route([[506,1130],[506,862],[613,771],[670,618],'yav'],yaw)")
    t.sub("let yaw=n==4?s(.26,.41):n>4?1:0", "let yaw=N&&!busy(4)?(N.yav?1:0):n==4?s(.26,.41):n>4?1:0")
    t.sub("let [x,y]=n==1?route(", "let [x,y]=N&&!busy(1,2,6)?spot(N.fed||'fed2'):n==1?route(")
    t.sub("frame.pins[n==1||n==2&&u<.55?'fed1':'fed2']=[x,y]", "frame.pins[N&&!busy(1,2,6)?N.fed||'fed2':n==1||n==2&&u<.55?'fed1':'fed2']=[x,y]")
    t.sub("n<3||n==3&&p<.42||is(3,4)||n==4&&v!=3?'stepKat':'kat'", "N&&!busy(3)?(N.free?'kat':'stepKat'):n<3||n==3&&p<.42||is(3,4)||n==4&&v!=3?'stepKat':'kat'")
    t.sub("if(n==3&&v<4){", "if((o.go||!N)&&n==3&&v<4){").sub("if(n==3&&v>=2&&v<4){", "if((o.go||!N)&&n==3&&v>=2&&v<4){")
    t.sub("let h=n==4?s(.393,.45):1", "let h=N&&!busy(4)?1:n==4?s(.393,.45):1")
    t.sub("alpha(s(.36,.382),()=>{item('bucket',X,Y,77)", "alpha(N&&!busy(4)?1:s(.36,.382),()=>{item('bucket',X,Y,77)")
    # the review page's own way in: which card, how long
    t.sub("p=cl(t/span);mode=p>=1?2:1;active=p<1", "p=cl(t/span);mode=p>=1?2:1;active=p<1&&(!o.now||o.go)")
    t.sub("party=scene==='slope'?Array.from({length:o.heroes||0},(_,j)=>o.same?o.role||'cossack':(o.roles||['cossack','plastun','rubaka'])[j]):[]", "party=[]")
    t.sub("lens=(o.detail?true:o.big===false?false:", "lens=(o.sheet==='over'?true:o.sheet==='ground'?false:")
    # the air of the map keeps its own clock: a gesture that begins or ends does not make the lamps and the leaves jump
    t.sub("active=p<1&&(!o.now||o.go);T=t;", "active=p<1&&(!o.now||o.go);T=o.T??t;")
    # a hand-over may bring the people of the dawn and the gate they come through
    t.sub(" pose(459,393,()=>img('gate',109,0,221,92),1.32*open)\n", " if(frame.cast=!!o.cast?.(c))return\n pose(459,393,()=>img('gate',109,0,221,92),1.32*open)\n")
    # who brings the people of an ending brings its mill, its hands and its things too: the map adds none of its own over them
    t.sub(" if(scene!=='dawn'||!spoilers)return\n let {i,t,f}=part()", " if(scene!=='dawn'||!spoilers||frame.cast)return\n let {i,t,f}=part()")
    knocks(t)
    # nobody lies down before the words say so: the line these two pictures belong to only tells that the hand is let go or taken
    t.sub("let leave=is(5,5)&&p>.54||is(5,2)&&p>.76", "let leave=0")
    # the hand that knocks in the close-up of the gate may come with a hand-over: with its arm, at the same two moments
    t.sub(" let x=mill?840:888,y=mill?484:453\n alpha(win(.06,.68,.127,f),()=>clicks(x,y,[(z+.237)/len,(z+.466)/len],false,.94))",
          " let x=mill?840:888,y=mill?484:453\n if(o.knock)for(let b of [.237,.3348])reply((mill?834:id=='fin3'?716:976)-25,mill?467:449,(t-z-b)*2.7/.54,117)\n"
          " else alpha(win(.06,.68,.127,f),()=>clicks(x,y,[(z+.237)/len,(z+.3348)/len],false,.94))")
    t.sub(" if(!mill)alpha(win(.62,.99,.10,f),()=>img('millDoor',1102,582,434))}\n })}", "}\n })\n if(t>=z&&t<z+1)o.knock?.(c,id+'.'+z,(t-z)*2700)}")
    # the mill that answers in the eighth ending already stands far off on the map: the answer comes from it, not from a second one
    t.sub(" let r=(f-.772)*4.65;reply(mill?826:1094,mill?424:558,r,148)", " let r=mill?(f-.5996)*4.65:(f-.5996)*5.4;reply(mill?826:1206,mill?424:246,r,mill?148:104);if(!mill)light(1212,262,96,'#ffdc9a',.3*win(.5996,.98,.08,f))")
    # the winter of the last line is told, not knocked again: the gate stands shut and the light of the mill far behind it
    t.sub("tap(1,true);A('stopDog',2,3);tap(3,true);break", "tap(1,true);A('stopDog',2,3);band(3,4,()=>close('door'));break")
    t.sub("door(1218,249);if(f>.65)light(1223,267,115,'#ffe1a6',win(.65,.96,.085,f))", "door(1218,249)")
    # how much of a large picture stands over the board now: the tokens of the heroes step back as much
    t.sub("alpha(a,()=>{frame.layers.push(k);glow(x,y,w*.74", "alpha(a,()=>{o.lit?.(c.globalAlpha);frame.layers.push(k);glow(x,y,w*.74")
    t.sub("alpha(win(a,b,fade),()=>{frame.layers.push(id);", "alpha(win(a,b,fade),()=>{o.lit?.(c.globalAlpha);frame.layers.push(id);")
    # the first ending is told at sunrise: the two of them do not stand under the moon
    t.sub("A('reach',.48,1,847);A('admit',2,3.02)", "A('reach',.48,1,847);A('admitDawn',2,3.02)").sub("'steps','admit','bond'", "'steps','admit','admitDawn','bond'")
    # the third one: it is the gate of the picture itself that shuts, not another one laid over it
    t.sub("close('door');img('gate',710+64*u,634,324*u,468)", "close('door');leaf(784,544,920,u)")
    t.sub("if(id=='fin3'){img('gate',832,622,316,459);glow(837,838,266,'#100d17',.57,69)}", "if(id=='fin3')leaf(784,535,957,1)")
    t.sub("function atmosphere(k,x,y,w,a){", LEAF + GATES + WAY + "function atmosphere(k,x,y,w,a){")
    # the last plate of the third ending is the very picture its shutting ended with. The shutting takes the painting over from
    # the knocks at once (it is the same one: a slow change would show the board twice) and does not melt away under the plate
    t.sub(" band(2.705,2.994,()=>{let u=s(.74,.96,f);close('door');leaf(784,544,920,u)})", " insert(2.735/len,3.4/len,()=>{let u=s(.74,.96,f);close('door');leaf(784,544,920,u)},.0005)")
    t.sub(" close(k,784,535,957)\n", " id=='fin3'?close(k):close(k,784,535,957)\n").sub("leaf(784,535,957,1)", "leaf(784,544,920,1)")
    t.s += "\nexport { rooms9 };\n"
    follow(t)
    out['rooms.js'] = t.s

    # ---------------------------------------------------------------- the wood
    t = Text('grove', block(L, at['function grove9'], at['function fair9'] - 1))
    t.cut(',CASES={', 'const GAIT=', ',DICE={};\n')
    t.cut('function drawWood', 'const art={}').cut('const mats=', 'const reducedOS=').cut('function dice9', ' Object.assign(art,bank)')
    t.cut('const audience=', 'function eventFocus').cut('function response(u)', 'function lake', 'function response(){}\n')
    t.sub("if(ev?.mode==='roll')rollView(ev);else io.visible=null", "io.visible=null")
    t.cut('if(s.old){', '{forest(list,t,a*(1-still),still)').sub("c.drawImage(s.old?art.oak:art.pine,0,0)", "c.drawImage(art.pine,0,0)")
    t.cut('if(e.dice){c=g', 'return io.snapshot')
    t.sub("g=board.getContext('2d',{alpha:false})", "g=board.getContext('2d')")
    t.sub('Object.assign(art,bank)', 'Object.setPrototypeOf(art,bank)')
    t.sub("matchMedia('(prefers-reduced-motion: reduce)').matches", 'false')
    t.sub("for(let k of ['flux','blender','bone','wood','magic'])", "for(let k of ['flux'])")
    t.sub(" const list=entities()\n", " if(O.sheet==='over'){c=g;c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.clearRect(0,0,W,H);c.save();c.lineCap='round';c.lineJoin='round';if(ev?.mode==='vision')apparition(ev);c.restore();return}\n const list=O.list||entities()\n")
    t.sub(" const open=state.wood>=1?1:ease(timeOf('open'),.16,1.75)\n const part=state.wood>=3?1:ease(timeOf('part'),.06,1.61)\n const listen=state.wood===2?1:ease(timeOf('inspect'),0,1.47)",
          " const open=timeOf('open')>=0?ease(timeOf('open'),.16,1.75):O.open?1:0\n const part=timeOf('part')>=0?ease(timeOf('part'),.06,1.61):O.part?1:0\n const listen=0")
    t.sub("if(ev?.mode==='vision')apparition(ev)\n io.visible", "if(ev?.mode==='vision'&&!O.quiet)apparition(ev)\n io.visible")
    # pits are drawn by paint/pit.ts: here a token stood over them and hid them
    t.sub(" if(k.startsWith('pit')&&e.cell&&t>.38){", " if(false){")
    t.sub("if(s.wood===2){\n fire(365,263,t,.55,true)\n shade(1089,269,119,62);stamp('tangle',1086,245,161,124,-.12)", "if(s.wood===2){")
    t.sub("if(state.choice<0&&state.wood>=3){", "if(O.mara){")
    t.sub(" if(state.wood===3){\n   fire(364,252,t,a,true);stamp('mara',418,251", " if(1){\n   fire(364,252,t,a,true);stamp('mara',418,251") if " if(state.wood===3){\n   fire(364,252" in t.s else None
    t.sub("ev9=e;phase=t;", "ev9=opts.T!=null?{...e,t}:e;phase=opts.T??t;")
    t.sub("p=clamp(t/e.d)", "now=e.t??t,p=clamp(now/e.d)").sub("if(k==='hunter'||t>1.53)", "if(k==='hunter'||now>1.53)")
    # what the line names and nothing else: the still blue light by the wagon (it burns on the board already; a red camp fire
    # was laid beside it), the ribbon and not a dish of bread, the owl's feather and not a chest
    t.sub(" if(k==='glow')fire(204,669,t,.68,true)\n", " if(k==='glow')halo(c,133,483,46+88*u,.66*u*(1-ease(p,.86,1)),'84,186,255')\n")
    t.sub(" if(k==='gift')stamp('breadDish',674,1090-41*u,39,31)\n",
          " if(k==='gift'){c.save();c.globalAlpha*=u*(1-ease(p,.9,1));let z=1.7-.7*u;tr(682,1028,-.75,z,z);path(c,'M-15 -3Q0 2 15 -4L15 4Q0 10 -15 5Z','#5d1019',0);path(c,'M-15 -5Q0 0 15 -6L15 2Q0 8 -15 3Z','#c3283a',0);path(c,'M-13 -3Q0 2 13 -4','#f0898f',1.3);end()\n"
          " tr(682,1029,0,z,z);path(c,'M-2 2Q-10 12 -6 25L1 21Q-3 12 4 4Z','#a51e30',0);path(c,'M1 2Q12 9 10 23L16 18Q17 8 6 0Z','#c3283a',0);path(c,'M-4 -4L5 -5L6 5L-3 6Z','#d8394b',0);path(c,'M-2 -2L4 -3','#f0898f',1.2);end();c.restore()}\n")
    t.sub(" if(k==='chest'){shade(1426,382,63,28);stamp('chest',1426,364,74,65)}\n", " if(k==='chest'){shade(1426,382,40,18,.7);stamp('feather',1426,372-18*u,64,63)}\n")
    t.s += "\nexport { grove9 };\n"
    out['grove.js'] = t.s

    # ---------------------------------------------------------------- the wedding
    t = Text('fair', block(L, at['function fair9'], at['const options9'] - 1))
    t.sub(" let man=(key,x,y,s=119,ang=0,dz=0,step=0,z=1)=>obj(key,x,y,s,ang,true,dz,step,z)",
          " let man=(key,x,y,s=119,ang=0,dz=0,step=0,z=1)=>{let who=tag;tag=null;if(who?o.who&&!o.who(who):o.taken?.(x,y))return;obj(key,x,y,s,ang,true,dz,step,z)},tag=null")
    for call, who in (("man('worried',392", 'yav'), ("man('horp',1176", 'hor'), ("man('ostap',504", 'ost'), ("man(d===1?'LlooseFed'", 'fed'), ("man(rest>.71?'curled'", 'ser'),
                      ("man('calm',1288", 'fed2'), ("man('guestRed',1017", 'dance'), ("man('guestBlue',1102", 'dance'), ("man('guestBlue',1352", 'gil'), ("man('taras',278", 'mate'),
                      ("man('fiddle',1123", 'swa'), ("man('lute',1249", 'swa')):
        t.sub(call, f"tag='{who}';" + call)
    t.sub(" obj('clothRed',1227,319,157,.4);obj('Lshop',867,708,157,.09)\n", " obj('clothRed',1227,319,157,.4);obj('Lshop',867,708,157,.09)\n tag='fedb';man('calm',1400,498,121,-.12);tag='ser3';man('curled',616,842,73,.1);tag='ser';man(e.dog?'ser':'curled',e.dog?1064:840,e.dog?840:747,73,-.11)\n"
          # whoever still sits in the yard after the toast by the list of the game
          " tag='hor';man('horp',1176,604,116,.07);tag='ost';man('ostap',504,280,122);tag='fed2';man('calm',1288,392,121,-.17);tag='swa';man('fiddle',1123,854,122,.08);tag='swa';man('lute',1249,862,115,-.12);tag='dance';man('guestRed',1017,399,120);tag='dance';man('guestBlue',1102,385,119,0,0,0,-1);tag='gil';man('guestBlue',1352,696,117,-.12);tag='mate';man('taras',278,837,134,-.06)\n")
    # Fedor calls from the table while it is still day
    t.sub(" man('holdDoor',478,854", " tag='fed2';man('calm',1288,392,121,-.17)\n man('holdDoor',478,854")
    # the dog lies in its third place on any evening, not only after the feast
    t.sub(" obj('Lshop',869,710,162,.057)\n", " tag='ser3';man('curled',616,842,73,.1)\n obj('Lshop',869,710,162,.057)\n")
    t.sub("a=o.env?t:0", "a=o.env?(o.T??t):0").sub("landed=k==='sunset'||go||e.dog", "landed=k==='sunset'||go||e.dog||e.down").sub("||['greet','ost','call'].includes(k)", "")
    t.sub("if((jump||go)&&!o.heroes)", "if(0)")
    # B5.2: one Fedor all through the wedding, in his cap and his boots: on the barrel, in the leap, on the ground, on the way to
    # the table and at it. The two who cross the yard keep the side they walk to and never turn over in the middle of it
    t.sub("man(d===1?'LlooseFed':jump", "man(d===1?'calm':jump").sub("man('guestBlue',540,762,120,-.08)", "man('guestBlue',540,762,120,-.08,0,0,-1)")
    # two blows on the rim 264 ms apart, his heel 715 ms after the second
    t.sub("let n=kn?bump(.43,.17)+bump(.89,.17):0", "let n=kn?max(bump(.43,.17),bump(.694,.17)):0")
    t.sub("let h=bump(1.59,.21);if(t>1.02)obj('bootSolo',754,573-18*win(1.05,1.38,1.59)", "let h=bump(1.409,.21);if(t>.84)obj('bootSolo',754,573-18*win(.87,1.2,1.409)")
    # and the one with the brushwood stops short of the gate, not on it
    t.sub("man('helper',483,924,113,.08)", "man('helper',512,838,113,.08)")
    t.sub("man('guestRed',384,826,122,.12)", "man('guestRed',384,826,122,.12,0,0,-1)")
    # the gate of the yard: two boards, each on its own hinge. The lad steps out of the way of his board, takes hold of it when
    # it has come round, and goes back to his place behind it; a gate left in the middle of its swing falls shut (`swing`)
    t.sub(" let swing=go?win(.17,.62,1.86):kn?.03*bump(1.59,.16):0\n let ga=-.12-.96*swing\n obj('gate',462+119*cos(ga),936+119*sin(ga),237,ga)\n",
          " let swing=max(go?u(.17,.68)*(1-u(1.5,2.2)):kn?.03*bump(1.409,.16):0,+o.swing||0)\n"
          " if(!post)alpha(1-dusk,()=>keeper(swing))\n gates(swing)\n m.swing=swing\n").sub(" obj('gate',972,932,217,.06)\n", "")
    t.sub(" man('holdDoor',478,854,118,.08+swing*.19)\n", "")
    t.sub(" function shadow(k){\n", CUTS + " function shadow(k){\n").sub(" const lamps=", BOARDS + " const lamps=")
    # the greeting ends where the list of the game has the dog: under the bench again, unless it already names his second place
    t.sub(" let arc=sin(PI*dest),dogX=840+224*dest-93*arc,dogY=747+93*dest+46*arc\n",
          " let arc=sin(PI*dest),dogX=840+224*dest-93*arc,dogY=747+93*dest+46*arc\n"
          " if(go&&!e.dog){let q=u(.3,2.4);dest=q<1?q:0;arc=sin(PI*q);dogX=815+75.3*cos(-1.232+tau*q);dogY=818+75.3*sin(-1.232+tau*q)}\n")
    t.sub("if(k==='honey'&&!o.detail)honey(1242,235,1.28)", "if(k==='honey')honey(1242,235,1.28)")
    t.s = t.s[:t.s.index('\n/* noon')] + '\nexport { fair9 };\n' if '\n/* noon' in t.s else t.s + '\nexport { fair9 };\n'
    out['fair.js'] = t.s

    # ---------------------------------------------------------------- what is common
    s = block(L, at['const options9'], find(L, 'function heroes9') - 1) + '\n'
    rules = re.search(r'const records\s*=\s*', '\n'.join(L))
    recs = DEC.raw_decode('\n'.join(L), rules.end())[0]['rules'] if rules else None
    s += 'const records={rules:' + js(recs) + '};\n' + block(L, at['function publicPose'], at['const shots='] - 1) + '\n'
    s += L[at['const smooth='] - 1] + '\n' + block(L, at['const ramp='], at['const ramp='] + 3) + '\n'
    s += 'export { settings9, publicPose, smooth, ramp };\n'
    out['pose.js'] = s

    # ---------------------------------------------------------------- the ten shows of D6.1 and its honey
    B = (eng / 'before.js').read_text('utf8').split('\n')
    a = next(i for i, l in enumerate(B) if 'globalThis.TableBoundD6=(()=>{' in l)
    b = next(i for i, l in enumerate(B) if l.startswith('return {create,session,load,META,MAP,ENDING}})()'))
    t = Text('six', '\n'.join(B[a:b]))
    t.sub("'use strict';globalThis.TableBoundD6=(()=>{\n", '')
    line = t.s[:t.s.index('\n')]
    tab = {k: DEC.raw_decode(line, line.index(k + '=') + len(k) + 1)[0] for k in ('MAP', 'HERO', 'DAWN', 'ENDING')}
    tab['MAP'] = {k: {f: v[f] for f in ('unit', 'rows', 'spots', 'points') if f in v} for k, v in tab['MAP'].items()}
    t.s = 'const META={scenes:{}},' + ','.join(f'{k}={js(v)}' for k, v in tab.items()) + ';\n' + t.s[t.s.index('function create(board,library)'):]
    t.cut('const wood=(()=>{', 'const river=(()=>{', 'const wood={field(){},show(){},dice(){}};\n')
    t.sub("images={...library}", "images=Object.create(library)").sub("c=board.getContext('2d',{alpha:false})", "c=board.getContext('2d')")
    t.sub("pieces=['Засов','Ставня','Пёс','Свеча']", 'pieces=[]')
    t.sub('return {field,panel,silver,rimWave}', 'return {field,panel,silver,rimWave,puddles}')
    # only the gesture itself, on a clear sheet: the board of D6.1 stays in the review
    t.sub(' draw()\n frame.effect=eventKey', """ frame={scene,id,v,p,pins:{},people:[],layers:[],exits:[],guests:[],events:[],cast:[],combat:[],t:T}
 c.setTransform(1,0,0,1,0,0);c.globalAlpha=1;c.globalCompositeOperation='source-over';c.clearRect(0,0,W,H);c.lineJoin=c.lineCap='round'
 if(/^trial/.test(eventKey)){let [x,y]=spot('w'+eventKey.slice(5));offerTrial(+eventKey.slice(5),x,y)}
 else if(eventKey==='breakTie'||eventKey==='strain')alpha(s(0,.1)*(1-s(.9,1)),()=>{
  // on the board this is as large as a finger: the picture over it shows the same thing close to
  let tie=eventKey==='breakTie',[x,y]=tie?spot('yav'):[512,452],z=tie?4.3:4.5
  glow(784,560,1010,tie?'#120d14':'#071521',.95,720)
  c.save();c.translate(tie?620:784,tie?470:600);c.scale(z,z);c.translate(-x,-y)
  if(tie){
   actor('yav','worried',x,y,118,.07*sin(p*span*9)*(1-s(.1,.42)),0,1.3)
   let torn=s(.06,.2)
   for(let k of [-1,1])thread(x-4+k*9*torn,y+13,x-4+k*(26+13*torn),y+4+22*torn,7,1.7,true)
   for(let j=0;j<7;j++){let v=s(.05+j*.02,.5+j*.05),b=Math.abs(sin(v*PI*1.5))*(1-.55*v)
    item('pretzel',x-13+4*j-3*sin(j)+v*(22+13*j),y+12+3*sin(j*2)+v*(38+19*sin(j*17)),12.7,v*6+j,.3+b*2)}
  }else{
   let loop=win(.11,.91,.36)
   river.puddles('strain')
   actor('fed','roomFed',508+7*loop,410+15*loop,59,-.21+.06*sin(p*span*13)*win(.2,.62,.12),loop,1.6)
  }
  c.restore()
 })
 else if(['reflectA','reflectB'].includes(eventKey))river.puddles(eventKey)
 else if(eventKey==='waterGlass')river.panel(eventKey)
 else if(id==='honey')tableStory()
 frame.effect=eventKey""")
    t.s += '\nexport { create };\n'
    follow(t)
    out['six.js'] = t.s

    # ---------------------------------------------------------------- the three scenes of my own
    p = {n: (src / 'player' / f'claude_{n}.js').read_text('utf8') for n in ('gl', 'flight', 'hill', 'mill')}
    p['hill'] = hill(p['hill'])
    # the sheet is as large as it is seen (`S.size`): a small window does not pay for a large one. The scenes know nothing of it
    gl = Text('claude_gl.js', p['gl'])
    gl.sub("uniform float flip;uniform vec4 cam;", "uniform float flip,px;uniform vec4 cam;").sub("gl_PointSize=uv.z*cam.z;}", "gl_PointSize=uv.z*cam.z*px;}")
    gl.sub("{flip:S.flip,cam:S.cam,", "{flip:S.flip,px:S.k,cam:S.cam,")
    gl.sub("if(!name){g.bindFramebuffer(g.FRAMEBUFFER,null);g.viewport(0,0,W9,H9);S.flip=1}", "if(!name){g.bindFramebuffer(g.FRAMEBUFFER,null);g.viewport(0,0,C.width,C.height);S.flip=1}")
    gl.sub("  else{let f=S.fbo[name];if(!f){", "  else{w=Math.round(w*S.k);h=Math.round(h*S.k);let f=S.fbo[name];if(!f){")
    gl.sub(" S.cam=[0,0,1,0]\n", " S.k=1;S.size=k=>{if(k===S.k)return;S.k=k;C.width=Math.round(W9*k);C.height=Math.round(H9*k);for(let n in S.fbo){g.deleteFramebuffer(S.fbo[n]);g.deleteTexture(S.tex[n]);delete S.tex[n]}S.fbo={}}\n S.cam=[0,0,1,0]\n")
    p['gl'] = gl.s
    out['own.js'] = '\n'.join(p[n] for n in ('gl', 'flight', 'hill', 'mill')) + '\nexport { stageGL, initFlight, drawFlight, initHill, drawHill, initMill, drawMill, FL, HILL, MILL };\n'
    return out


if __name__ == '__main__':
    src = Path(sys.argv[1]).resolve()
    out = build(src)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, s in out.items():
        (OUT / name).write_text('/* Made by tools/scene/witches_engine.py out of the accepted pictures; not to be edited by hand. */\n' + s, 'utf8', newline='\n')
        r = subprocess.run(['node', '--input-type=module', '--check'], input=s.encode('utf8'), capture_output=True)
        words = sorted(set(re.findall(r"['\"`]([^'\"`\n]*[а-яёА-ЯЁ][^'\"`\n]*)['\"`]", re.sub(r'//.*', '', s))))
        print(name, len(s) // 1024, 'KB', 'ok' if r.returncode == 0 else r.stderr.decode('utf8')[:900], words[:12])
        if r.returncode:
            raise SystemExit(1)
    names = sorted(x for d in ('engine', 'player', 'layers', 'still') for x in (src / d).iterdir() if x.is_file() and x.suffix != '.html')
    (OUT / 'sources.json').write_text(json.dumps({f'{x.parent.name}/{x.name}': hashlib.sha256(x.read_bytes()).hexdigest() for x in names}, indent=1) + '\n', 'utf8', newline='\n')
