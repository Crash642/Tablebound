// Pivot Y=331.16. Same painted material and projected shadow as the ridge.
let cache=new WeakMap()
export function draw(c,f){
 const im=f.assets['art/d8_Lkat.webp']
 if(!cache.has(im)){
  let a=document.createElement('canvas');a.width=im.width;a.height=im.height
  let g=a.getContext('2d');g.drawImage(im,0,0);g.globalCompositeOperation='source-atop'
  let sky=g.createLinearGradient(0,0,0,im.height)
  sky.addColorStop(0,'#bfdeff16');sky.addColorStop(.44,'#19294b1b');sky.addColorStop(1,'#0b162961')
  g.fillStyle=sky;g.fillRect(0,0,a.width,a.height)
  let b=document.createElement('canvas');b.width=a.width;b.height=a.height
  g=b.getContext('2d');g.drawImage(a,0,0);g.globalCompositeOperation='source-in';g.fillStyle='#050817';g.fillRect(0,0,b.width,b.height)
  cache.set(im,[a,b])
 }
 const [a,b]=cache.get(im),h=124,w=h*a.width/a.height
 let t=+String(f.variant||'').replace('spent','')||0
 let q=Math.min(1,t/6),dx=108-366*q,dy=-159.56-48.60*q,d=Math.hypot(dx,dy)
 c.save();c.translate(320,216)
 if(!f.noShadow){
 let v=c.createRadialGradient(0,0,0,0,0,67);v.addColorStop(0,'#080d1ff0');v.addColorStop(1,'#080d1f00')
 c.save();c.scale(1.2,.36);c.fillStyle=v;c.fillRect(-68,-68,136,136);c.restore()
 c.save();c.rotate(Math.atan2(dy,dx)+Math.PI/2);c.globalAlpha*=.83;c.drawImage(b,-w*.60,-d,w*1.2,d+9);c.restore()
 }
 c.drawImage(a,-w/2,-.94*h,w,h);c.restore()
}
