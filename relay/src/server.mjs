import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import { redact } from './util.mjs';

const publicDir=fileURLToPath(new URL('../public/',import.meta.url));
const equal=(a,b)=>{const x=Buffer.from(a||''),y=Buffer.from(b||'');return x.length===y.length && timingSafeEqual(x,y);};

export async function startDashboard(workflow,{port=4317}={}) {
  const token=randomBytes(32).toString('hex'),sessions=new Set();
  let origin='';
  function reply(res,code,value,type='application/json') {
    res.writeHead(code,{'Content-Type':type+'; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
      'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"});
    res.end(type==='application/json'?JSON.stringify(value):value);
  }
  async function body(req) {
    if (!String(req.headers['content-type']||'').startsWith('application/json')) throw new Error('JSON content type required.');
    let text='';for await (const chunk of req) {text+=chunk.toString();if (Buffer.byteLength(text)>250_000) throw new Error('Request exceeds 250 KB.');}
    return text ? JSON.parse(text) : {};
  }
  const server=http.createServer(async(req,res)=>{
    try {
      if (req.headers.host!==new URL(origin).host) return reply(res,403,{error:'Unexpected Host header.'});
      const url=new URL(req.url,origin);
      if (req.headers.origin && req.headers.origin!==origin) return reply(res,403,{error:'Cross-origin access is refused.'});
      if (req.method==='POST' && !req.headers.origin && req.headers['x-relay-token']===undefined) return reply(res,403,{error:'Origin or explicit SDK token required.'});
      if (url.pathname==='/api/session' && req.method==='POST') {
        const input=await body(req);
        if (!equal(input.token,token)) return reply(res,401,{error:'Invalid local dashboard token.'});
        const session=randomBytes(32).toString('hex');sessions.add(session);
        res.setHeader('Set-Cookie',`relay_session=${session}; HttpOnly; SameSite=Strict; Path=/`);
        return reply(res,200,{ok:true,mode:workflow.options.mode});
      }
      if (url.pathname.startsWith('/api/')) {
        const cookies=String(req.headers.cookie||'').split(';').map(v=>v.trim().split('='));
        const session=cookies.find(v=>v[0]==='relay_session')?.[1];
        if (!sessions.has(session) && !equal(req.headers['x-relay-token'],token)) return reply(res,401,{error:'Open the private launch link printed by the runtime, or enter its token.'});
        if (req.method==='GET' && url.pathname==='/api/state') return reply(res,200,workflow.state());
        if (req.method==='GET' && url.pathname==='/api/events') return reply(res,200,workflow.store.events(Math.max(0,Number(url.searchParams.get('after'))||0),url.searchParams.get('task')||null));
        if (req.method==='GET' && /^\/api\/tasks\/[\w-]+$/.test(url.pathname)) return reply(res,200,workflow.inspect(url.pathname.split('/').at(-1)));
        if (req.method!=='POST') return reply(res,404,{error:'Route not found.'});
        const input=await body(req);
        if (url.pathname==='/api/projects') return reply(res,201,workflow.registerProject(input));
        if (url.pathname==='/api/tasks') return reply(res,201,workflow.enqueue(input));
        if (url.pathname==='/api/doctor') return reply(res,200,await workflow.adapters.doctor());
        if (url.pathname==='/api/agents/retry') {workflow.setAvailable(input.agent);return reply(res,200,{ok:true});}
        if (url.pathname==='/api/approvals/decide') {workflow.decide(input.id,input.accept);return reply(res,200,{ok:true});}
        if (url.pathname==='/api/tasks/message') {workflow.message(input.id,input.text);return reply(res,200,{ok:true});}
        if (url.pathname==='/api/tasks/pause') {await workflow.pause(input.id);return reply(res,200,{ok:true});}
        if (url.pathname==='/api/tasks/cancel') {await workflow.pause(input.id,true);return reply(res,200,{ok:true});}
        if (url.pathname==='/api/tasks/resume') {workflow.resume(input.id);return reply(res,200,{ok:true});}
        return reply(res,404,{error:'Route not found.'});
      }
      if (req.method!=='GET') return reply(res,405,{error:'Method not allowed.'});
      const allowed={'/':'index.html','/app.js':'app.js','/style.css':'style.css'};
      const file=allowed[url.pathname];
      if (!file) return reply(res,404,{error:'Not found.'});
      const types={'.html':'text/html','.js':'text/javascript','.css':'text/css'};
      reply(res,200,fs.readFileSync(path.join(publicDir,file),'utf8'),types[path.extname(file)]);
    } catch(error) {if (!res.headersSent) reply(res,400,{error:redact(error.message)});else res.end();}
  });
  server.requestTimeout=20_000;
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(port,'127.0.0.1',resolve);});
  origin=`http://127.0.0.1:${server.address().port}`;
  return {url:origin,launchUrl:origin+'/#token='+token,token,close:()=>new Promise(resolve=>{server.closeAllConnections();server.close(resolve);})};
}
