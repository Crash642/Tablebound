/* Made by tools/scene/witches_engine.py out of the accepted pictures; not to be edited by hand. */
const options9={mod:true,West:true,East:true,Fire:true,light:true,bounce:true,contact:true,water:true,lid:true,arm:true,garden:true,walk:true,rain:true,lit:true,jetty:true,south:true,path:true,moon:true,ember:true,env:true,particles:true,probe:0,markers:false,detail:false,guards:3,box:0,toy:0,step:0,mat:'bone',trio:false,flat:false,order:[1,3,0,2]}
const settings9=(o={})=>({...options9,...o,...(o.light===false?{West:false,East:false,Fire:false,lit:false,bounce:false,moon:false,ember:false}:{})})
const records={rules:{"hill":{"phase":[{"value":"broken","look":["over","fallen"]},{"value":"struck","look":["over"],"npc":"mom"},{"value":"complete","look":["over"]},{"value":"ritual","look":["ritual"]},{"value":"fight","foe":["sp.enemy.black1","sp.enemy.black"]},{"value":"guard","npc":"guard"},{"value":"gather"}],"spent":[{"value":7,"look":["over"]},{"value":1,"look":["struck1"]},{"value":2,"look":["struck2"]},{"value":3,"look":["struck3"]},{"value":4,"look":["struck4"]},{"value":5,"look":["struck5"]},{"value":6,"look":["struck6"]},{"value":0,"look":["ritual"]},{"value":null}],"gold":[{"value":true,"look":["gold"]},{"value":false}]},"mill":{"wheel":[{"value":"hidden","no_npc":"wheel"},{"value":"turning","look":["wheel"]},{"value":"jammed","look":["jammed"]},{"value":"clear","look":["clear"]},{"value":"blocked"}],"flow":[{"value":"hidden","no_npc":"wheel"},{"value":"bypass","look":["drained"]},{"value":"race"}],"mother":[{"value":"fallen","look":["fallen"]},{"value":"shelter","npc":"mom"},{"value":"wolf","foe":["sp.enemy.wolf"]},{"value":"hidden"}],"knot":[{"value":"hidden","no_npc":"stone"},{"value":"undone","look":["undone"]},{"value":"released","look":["calm"]},{"value":"released","look":["easing"]},{"value":"exposed","look":["fallen"]},{"value":"covered"}],"weather":[{"value":"clear","look":["calm"]},{"value":"easing","look":["easing"]},{"value":"rain"}]}}};
function publicPose(scene,v){
 const visible=v.who||v.npcs.map(n=>n.id.split('.')[1]),look=v.look||v.scene?.look||[]
 const foes=v.foes||v.enemies.filter(n=>n.alive).map(n=>n.ref),art={}
 for(let [name,rules] of Object.entries(records.rules[scene])){
  art[name]=rules.find(r=>(r.look||[]).every(a=>look.includes(a))&&(!r.npc||visible.includes(r.npc))&&!visible.includes(r.no_npc)&&(!r.foe||r.foe.some(k=>foes.includes(k)))).value
 }
 const params=v.params||v.scene.stage.params
 for(let [k,x] of Object.entries(params))if(k in art&&art[k]!=='hidden'&&k!=='phase'&&x!==-1)art[k]=x
 return {scene,art,visible,exits:v.who?v.exits:v.exits.filter(x=>x.open).map(x=>x.point)}
}
const smooth=x=>x<=0?0:x>=1?1:x*x*(3-2*x)
const ramp=(t,d=4.75)=>{
 let x=t/d-.49,u=Math.max(0,Math.min(1,x/.31))
 return d*(.31*(u**3-.5*u**4)+Math.max(0,x-.31))
}
export { settings9, publicPose, smooth, ramp };
