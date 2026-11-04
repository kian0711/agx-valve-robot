const fs=require('fs'),path=require('path'),crypto=require('crypto');
const names=['static/console_theme-1.html','static/network_signal-1.html','static/dog_ops_ui-1.html','static/web_camera_valve-1.html','static/jetson_network_ui-1.html','agx_studio_web/console_theme.py'];
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');fs.mkdirSync('ui-deploy',{recursive:true});
const manifest=names.map((p,i)=>{const old=fs.readFileSync(path.join('ui-source-original',p)),data=fs.readFileSync(path.join('agx_studio_web',p)),file=i+'-'+path.basename(p);fs.writeFileSync(path.join('ui-deploy',file),data);return {path:p,file,before:sha(old),after:sha(data)};});
fs.writeFileSync('ui-deploy/manifest.json',JSON.stringify(manifest,null,2));fs.copyFileSync('deploy-product-ui.py','ui-deploy/deploy-product-ui.py');fs.copyFileSync('login-product.html','ui-deploy/login.html');console.log('Staged '+manifest.length+' presentation files and login page');
