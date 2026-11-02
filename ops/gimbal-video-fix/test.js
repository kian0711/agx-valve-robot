const assert=require('node:assert/strict');const {angles,target,reached}=require('./gimbal-feedback.js');
const p={valid:true,yaw:1,pitch:2};
assert.deepEqual(target(p,'left'),{yaw:-1,pitch:2});assert.deepEqual(target(p,'up'),{yaw:1,pitch:4});
assert.equal(reached(p,target(p,'right')),false);assert.equal(reached({valid:true,yaw:3,pitch:2},target(p,'right')),true);
for(const x of [null,{valid:false,yaw:1,pitch:2},{valid:true,yaw:NaN,pitch:2},{valid:true,yaw:'1',pitch:2}])assert.equal(Boolean(angles(x)),false);
console.log('PASS: bounded target calculation, no false arrival on unchanged feedback, invalid feedback rejection');
