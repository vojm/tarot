import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { startDashboard } from '../src/server.mjs';
import { fixture } from './helpers.mjs';

test('dashboard is authenticated; foreign origins and host headers cannot mutate local state',async()=>{
  const f=await fixture();const server=await startDashboard(f.workflow,{port:0});
  try{
    assert.equal((await fetch(server.url+'/api/state')).status,401);
    assert.equal((await fetch(server.url+'/api/state',{headers:{'X-Relay-Token':server.token,Origin:'https://evil.example'}})).status,403);
    const badHost=await new Promise((resolve,reject)=>{const req=http.request(server.url+'/api/state',{headers:{'X-Relay-Token':server.token,Host:'evil.example'}},res=>{res.resume();resolve(res.statusCode);});req.on('error',reject);req.end();});
    assert.equal(badHost,403);
    const login=await fetch(server.url+'/api/session',{method:'POST',headers:{'Content-Type':'application/json',Origin:server.url},body:JSON.stringify({token:server.token})});
    assert.equal(login.status,200);const cookie=login.headers.get('set-cookie').split(';')[0];
    assert.match(login.headers.get('set-cookie'),/HttpOnly/);assert.match(login.headers.get('set-cookie'),/SameSite=Strict/);
    const good=await fetch(server.url+'/api/state',{headers:{Cookie:cookie}});assert.equal(good.status,200);
    assert.equal((await good.json()).projects.length,1);
    const post=await fetch(server.url+'/api/tasks',{method:'POST',headers:{Cookie:cookie,'Content-Type':'application/json',Origin:'https://evil.example'},body:JSON.stringify({projectId:f.registered.id,objective:'unapproved'})});assert.equal(post.status,403);assert.equal(f.workflow.state().tasks.length,0);
    const page=await fetch(server.url);assert.match(page.headers.get('content-security-policy'),/frame-ancestors 'none'/);assert.match(await page.text(),/Agent Relay/);
    assert.equal((await fetch(server.url+'/../../etc/passwd')).status,404);
  }finally{await server.close();await f.cleanup();}
});
