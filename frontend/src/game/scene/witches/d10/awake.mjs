// Optional, for the untransformed f_room texture, before the flight camera.
export function draw(g,f){
 g.save();g.scale(1568/660,1120/471)
 for(const [x,y,a,z] of [[99.6,365.5,-.51,.79],[117.1,353.8,-.52,1]]){
 g.save();g.translate(x,y);g.rotate(a);g.scale(z,z)
 let grad=g.createLinearGradient(0,-2,0,2)
 grad.addColorStop(0,'#48281e');grad.addColorStop(.4,'#c29d70');grad.addColorStop(1,'#ffd7a0')
 g.beginPath();g.moveTo(-5,.2);g.quadraticCurveTo(-.5,-4,5,.3);g.quadraticCurveTo(0,3,-5,.2);g.fillStyle=grad;g.fill()
 g.save();g.clip();g.fillStyle='#372822';g.beginPath();g.arc(1,-.38,1.93,0,7);g.fill();g.fillStyle='#fff7c5';g.fillRect(1.4,-.83,.77,.71);g.restore()
 g.strokeStyle='#4b2619';g.lineWidth=.85;g.beginPath();g.moveTo(-5,.25);g.quadraticCurveTo(-.5,-4,5,.3);g.stroke();g.restore()
 }
 g.restore()
}