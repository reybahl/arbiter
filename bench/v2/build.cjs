// Drive the installed TypeScript compiler on generated, strongly typed modules.
const start = Number(process.hrtime.bigint()) / 1e9;
const http = require('node:http');
const ts = require(process.env.TYPESCRIPT_ROOT);
const count = Number(process.argv[2]);
const check = process.argv[3] === 'check';
const seed = Number(process.env.SHARD_SEED);
let retries = 0, port = 0;
function smoke() {
  const server = http.createServer((req,res) => res.end('ready'));
  return new Promise((resolve,reject) => {
    server.on('error', e => {
      if (e.code !== 'EADDRINUSE' || retries) return reject(e);
      retries++;
      server.listen(0,'127.0.0.1');
    });
    server.on('listening', () => {
      port = server.address().port;
      http.get({host:'127.0.0.1',port,agent:false}, res => {
        let reply = '';
        res.on('data', part => reply += part);
        res.on('end', () => reply === 'ready' ? resolve(server) : reject(Error(reply)));
      }).on('error',reject);
    });
    server.listen(Number(process.env.PORT || 3000),'127.0.0.1');
  });
}
async function main() {
  const server = check ? await smoke() : null;
  const opts = {strict:true,skipLibCheck:true,noEmit:check,target:ts.ScriptTarget.ES2020,
                module:ts.ModuleKind.CommonJS,types:[]};
  const files = Array.from({length:count},(_,i)=>'generated'+i+'.ts');
  const host = ts.createCompilerHost(opts);
  const read = host.readFile;
  host.readFile = name => {
    const match = /^generated(\d+)\.ts$/.exec(name);
    if (!match) return read(name);
    const offset = seed*count*50 + Number(match[1])*50;
    let s = 'type Row<T> = {id:number,data:T,tags:string[]};\n'+
            'type Index<T> = {[K in keyof T]?: (v:T[K])=>string};\n';
    for(let k=offset;k<offset+50;k++)
      s += `export function map${k}(r:Row<{x${k}:number,text:string}>) {
        const index:Index<typeof r.data> = {x${k}:n=>String(n+r.id), text:s=>s.trim()};
        return r.tags.map(tag=>tag+index.x${k}!(r.data.x${k}));
      }\n`;
    return s;
  };
  let emit=0, bytes=0;
  host.writeFile = (name,body) => { if(name.endsWith('.js')) { emit++; bytes+=body.length; } };
  const program = ts.createProgram(files,opts,host);
  const errors = ts.getPreEmitDiagnostics(program);
  if(errors.length) throw Error(ts.flattenDiagnosticMessageText(errors[0].messageText,' '));
  if(!check && (program.emit().emitSkipped || emit!==count || bytes===0)) throw Error('bad output');
  if(server) server.close();
  const u=process.resourceUsage();
  console.log(JSON.stringify({pid:process.pid,seed,started:start,
    duration:Number(process.hrtime.bigint())/1e9-start,cpu_s:(u.userCPUTime+u.systemCPUTime)/1e6,
    maxrss:u.maxRSS*1024,emit,bytes,port,retries,version:ts.version}));
}
main().catch(e=>{console.error(e); process.exit(2)});
