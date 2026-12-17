const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('node:path').join(__dirname,'../deploy/cloud-video/fleet.html'),'utf8');
new vm.Script(html.split('<script type="module">')[1].split('</script>')[0].replace(/^import .*$/m,''));
const ctx={TextDecoder,TextEncoder,Uint8Array,DataView};vm.createContext(ctx);
vm.runInContext(html.split('// BEGIN SAVED MAP PARSER')[1].split('// END SAVED MAP PARSER')[0],ctx);
function parse(b){return ctx.parseSavedPCD(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));}
const header=(mode,n=2)=>Buffer.from('VERSION 0.7\nFIELDS intensity z x y\nSIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\nWIDTH '+n+'\nHEIGHT 1\nPOINTS '+n+'\nDATA '+mode+'\n');
let out=parse(Buffer.concat([header('ascii'),Buffer.from('9 3 1 2\n8 6 4 5\n')]));
assert.equal(JSON.stringify(out.points),'[[1,2,3],[4,5,6]]');
const data=Buffer.alloc(32);[9,3,1,2,8,6,4,5].forEach((v,i)=>data.writeFloatLE(v,i*4));
out=parse(Buffer.concat([header('binary'),data]));
assert.equal(JSON.stringify(out.points),'[[1,2,3],[4,5,6]]');
assert.throws(()=>parse(Buffer.concat([header('binary'),data.subarray(0,20)])),/不完整/);
assert.throws(()=>parse(Buffer.concat([header('binary_compressed'),data])),/不支持/);
assert.throws(()=>parse(Buffer.from('DATA binary\n')),/无效/);
data.writeFloatLE(NaN,8);out=parse(Buffer.concat([header('binary'),data]));assert.equal(out.points.length,1);
assert.ok(html.includes('clearSavedMap();'));
console.log('PCD parsing: reordered fields, ASCII, binary, truncated, unsupported, invalid header, nonfinite filtering PASS');

const camera=html.split('// BEGIN SAVED MAP CAMERA')[1].split('// END SAVED MAP CAMERA')[0];
vm.runInContext(camera,ctx);
const r=ctx.rotateMapPoint([1,2,3],.7,-.8);
assert.ok(Math.abs(Math.hypot(...r)-Math.sqrt(14))<1e-10);
assert.equal(JSON.stringify(ctx.rotateMapPoint([1,2,3],0,0)),'[1,2,3]');
const q=ctx.rotateMapPoint([1,0,0],Math.PI/2,0);
assert.ok(Math.abs(q[0])<1e-10&&Math.abs(q[1]-1)<1e-10);
const z=ctx.rotateMapPoint([0,0,2],0,-Math.PI/2);
assert.ok(Math.abs(z[1]-2)<1e-10&&Math.abs(z[2])<1e-10);
console.log('3D camera: identity, distance preservation, yaw and height projection PASS');

vm.runInContext(html.split('// BEGIN MAP ROBOT MARKER')[1].split('// END MAP ROBOT MARKER')[0],ctx);
const fixture=()=>({
 localization:{available:true,age_s:.2,data:{ready:true,map_id:20}},
 map_pose:{available:true,age_s:.1,data:{map_localized:true,frame_id:'map',map_id:20,
  position:{x:1,y:2,z:3},orientation:{x:0,y:0,z:Math.SQRT1_2,w:Math.SQRT1_2}}}
});
const resolve=c=>ctx.mapRobotMarker(c,'20',1000,1100);
let c=fixture(),m=resolve(c);assert.equal(m.available,true);assert.ok(Math.abs(m.yaw-90)<1e-9);
c=fixture();c.localization.data.map_id=19;assert.equal(resolve(c).available,false);
c=fixture();c.map_pose.data.map_id=19;assert.equal(resolve(c).available,false);
c=fixture();c.map_pose.data.frame_id='odom';assert.equal(resolve(c).available,false);
c=fixture();c.localization.data.ready=false;assert.equal(resolve(c).available,false);
c=fixture();c.map_pose.age_s=3;assert.equal(resolve(c).available,false);
assert.equal(ctx.mapRobotMarker(fixture(),20,1000,5000).available,false);
c=fixture();c.map_pose.data.position.z=NaN;assert.equal(resolve(c).available,false);
c=fixture();delete c.map_pose.data.orientation;c.map_pose.data.yaw=90;
assert.equal(resolve(c).direction,null);
c.map_pose.data.yaw_unit='deg';assert.ok(Math.abs(resolve(c).yaw-90)<1e-9);
c.map_pose.data.yaw=Math.PI/2;c.map_pose.data.yaw_unit='rad';assert.ok(Math.abs(resolve(c).yaw-90)<1e-9);
c=fixture();c.map_pose.data.orientation={x:0,y:0,z:0,w:0};assert.equal(resolve(c).direction,null);
console.log('Map robot marker: quaternion, map/frame matching, stale/unlocalized/invalid rejection, explicit angle units PASS');
