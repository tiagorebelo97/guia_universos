const fs=require('fs');const h=fs.readFileSync(process.argv[2],'utf8');
const s=h.indexOf('const U = ['), e=h.indexOf('];\n\nconst lines');
const U=eval(h.slice(s+10,e+1));fs.writeFileSync(process.argv[3],JSON.stringify(U,null,1));console.log(U.length);
