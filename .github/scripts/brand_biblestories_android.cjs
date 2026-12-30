const fs = require('node:fs');
const {createRequire} = require('node:module');
const path = require('node:path');
const appRequire=createRequire(path.join(process.cwd(),'package.json'));
const {Resvg}=appRequire('@resvg/resvg-js');
const mark=fs.readFileSync('mark.svg','utf8');
const gradle='android/app/build.gradle';
const source=fs.readFileSync(gradle,'utf8');
if (!/minifyEnabled (true|false)(\s+shrinkResources true)?/.test(source)) throw Error('Android release minification block missing');
fs.writeFileSync(gradle,source.replace(/minifyEnabled (true|false)(\s+shrinkResources true)?/,'minifyEnabled true\n            shrinkResources true'));
for(const file of fs.globSync(['android/app/src/main/res/mipmap-*/*.png','android/app/src/main/res/drawable*/splash.png'])){
 const original=fs.readFileSync(file),w=original.readUInt32BE(16),h=original.readUInt32BE(20);
 const scale=(Math.min(w,h)*(file.toLowerCase().includes("splash")?0.23:file.includes("foreground")?0.52:0.74))/80;
 const art=`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="#fffbf2"/><g transform="translate(${w/2-40*scale} ${h/2-37*scale}) scale(${scale})">${mark}</g></svg>`;
 fs.writeFileSync(file,new Resvg(art).render().asPng());
}
