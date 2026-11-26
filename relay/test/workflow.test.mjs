import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createWorkflow, DemoAdapters, RelayError } from '../src/index.mjs';
import { fixture, waitFor } from './helpers.mjs';

test('builder -> configured checks -> independent reviewer; original remains untouched',async()=>{
  const f=await fixture();try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve the greeting'});
    const done=await waitFor(()=>{const x=f.workflow.task(t.id);return x.status==='ready'&&x;});
    assert.equal(done.lastWriter,'claude');assert.equal(done.reviews[0].agent,'codex');assert.equal(done.checks[0].exitCode,0);
    assert.equal(fs.readFileSync(path.join(f.project,'hello.mjs'),'utf8'),'export const greeting = "Hello";\n');
    assert.match(fs.readFileSync(path.join(done.workspace,'hello.mjs'),'utf8'),/Agent Relay/);
    assert.equal(f.workflow.inspect(t.id).diffs.length,1);
  }finally{await f.cleanup();}
});

test('quota fallback has one backup writer and awaits independent review; explicit reset resumes Claude review',async()=>{
  const f=await fixture();try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve greeting [quota]'});
    const pending=await waitFor(()=>{const x=f.workflow.task(t.id);return x.status==='review_pending'&&x;});
    assert.equal(pending.lastWriter,'codex');assert.equal(pending.checks.length,1);assert.equal(pending.reviews.length,0);
    f.workflow.setAvailable('claude');
    const done=await waitFor(()=>{const x=f.workflow.task(t.id);return x.status==='ready'&&x;});
    assert.equal(done.reviews[0].agent,'claude');
    assert.ok(f.workflow.store.events(0,t.id).some(e=>e.type==='quota.exhausted'));
  }finally{await f.cleanup();}
});

test('primary recovery during backup repair reviews the backup delta before returning implementation',async()=>{
  let workflow,checks=0;const order=[];
  class Adapters extends DemoAdapters {
    async run(input){order.push(input.agent+':'+input.phase);if(input.agent==='claude'&&input.phase==='implement'&&!input.task.fallbackUsed)throw new RelayError('quota','quota');return super.run(input);}
    async check(input){const r=await super.check(input);checks++;if(checks===1){workflow.setAvailable('claude');r.exitCode=1;r.stdout='First check fails.';}return r;}
  }
  const f=await fixture({adapters:new Adapters({delayMs:1})});workflow=f.workflow;
  try{const t=workflow.enqueue({projectId:f.registered.id,objective:'Repair greeting'});await waitFor(()=>workflow.task(t.id).status==='ready');
    assert.deepEqual(order,['claude:implement','codex:implement','claude:handoff_review','claude:implement','codex:review']);
  }finally{await f.cleanup();}
});

test('protected changes wait; rejection applies no proposal changes',async()=>{
  const f=await fixture();try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve greeting [approval]'});
    await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_approval');
    const state=f.workflow.task(t.id);const approval=f.workflow.state().approvals[0];
    assert.match(fs.readFileSync(path.join(state.workspace,'hello.mjs'),'utf8'),/"Hello"/);
    f.workflow.decide(approval.id,false);
    assert.equal(f.workflow.task(t.id).status,'blocked');assert.equal(fs.existsSync(path.join(state.workspace,'test','hello.test.mjs')),false);
  }finally{await f.cleanup();}
});

test('approval accepts exact batch once; checks and reviews continue',async()=>{
  const f=await fixture();try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve greeting [approval]'});
    await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_approval');
    const approval=f.workflow.state().approvals[0];f.workflow.decide(approval.id,true);
    await waitFor(()=>f.workflow.task(t.id).status==='ready');
    assert.throws(()=>f.workflow.decide(approval.id,true),/no longer pending/);
  }finally{await f.cleanup();}
});

test('workspace mutation makes approval stale and prevents applying a changed proposal',async()=>{
  const f=await fixture();try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve [approval]'});
    await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_approval');
    const approval=f.workflow.state().approvals[0];fs.writeFileSync(path.join(f.workflow.task(t.id).workspace,'extra.txt'),'changed');
    assert.throws(()=>f.workflow.decide(approval.id,true),/changed/);assert.equal(f.workflow.task(t.id).status,'interrupted');
  }finally{await f.cleanup();}
});

test('new owner guidance supersedes a running proposal before it can be applied',async()=>{
  let release;let started=false;let calls=0;
  class Adapters extends DemoAdapters {async run(input){if(input.phase==='implement'&&++calls===1){started=true;await new Promise(r=>release=r);}return super.run(input);}}
  const f=await fixture({adapters:new Adapters({delayMs:1})});try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve greeting'});await waitFor(()=>started);
    f.workflow.message(t.id,'Preserve the public export name.');release();
    await waitFor(()=>f.workflow.task(t.id).status==='ready');
    assert.equal(f.workflow.task(t.id).messages.length,1);assert.equal(f.workflow.task(t.id).round,1);
    assert.ok(f.workflow.store.events(0,t.id).some(e=>e.type==='agent.response_superseded'));
  }finally{release?.();await f.cleanup();}
});

test('an instruction during an approval invalidates that approval',async()=>{
  const f=await fixture();try{const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve [approval]'});
    await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_approval');const approval=f.workflow.state().approvals[0];
    f.workflow.message(t.id,'Do not change tests.');assert.equal(f.workflow.task(t.id).status,'paused');assert.throws(()=>f.workflow.decide(approval.id,true),/no longer pending/);
  }finally{await f.cleanup();}
});

test('network/provider failure is a blocker, never a quota fallback',async()=>{
  const calls=[];const f=await fixture({adapters:{run:async input=>{calls.push(input.agent);throw new RelayError('Network disconnected','provider');}}});
  try{const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Change greeting'});await waitFor(()=>f.workflow.task(t.id).status==='blocked');assert.deepEqual(calls,['claude']);assert.equal(f.workflow.availability('claude').available,true);}finally{await f.cleanup();}
});

test('pause awaits termination and retains the exclusive writer slot until stopped',async()=>{
  let active=0,max=0;
  class Adapters extends DemoAdapters {async run(input){active++;max=Math.max(max,active);try{return await super.run(input);}finally{active--;}}}
  const f=await fixture({adapters:new Adapters({delayMs:500})});try{
    const a=f.workflow.enqueue({projectId:f.registered.id,objective:'A'});const b=f.workflow.enqueue({projectId:f.registered.id,objective:'B'});
    await waitFor(()=>active===1);await f.workflow.pause(a.id);assert.equal(f.workflow.task(a.id).status,'paused');
    await waitFor(()=>f.workflow.task(b.id).status==='ready');assert.equal(max,1);
  }finally{await f.cleanup();}
});

test('restart expires pending approvals and requires explicit resume',async()=>{
  const f=await fixture();let replacement;
  try{const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Change [approval]'});await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_approval');
    const previous=f.workflow.state().approvals[0].id;await f.workflow.close();
    replacement=await createWorkflow({dataDir:path.join(f.root,'state'),autoRun:false});
    assert.equal(replacement.task(t.id).status,'interrupted');assert.equal(replacement.state().approvals.length,0);assert.throws(()=>replacement.decide(previous,true),/no longer pending/);
    assert.ok(fs.existsSync(replacement.task(t.id).workspace));
  }finally{if(replacement)await replacement.close();else await f.workflow.close();fs.rmSync(f.root,{recursive:true,force:true});}
});

test('source changes caused by validation are detected, not silently accepted',async()=>{
  class Adapters extends DemoAdapters {async check(input){const r=await super.check(input);fs.writeFileSync(path.join(input.cwd,'hello.mjs'),'tampered');return r;}}
  const f=await fixture({adapters:new Adapters({delayMs:1})});try{const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Change'});await waitFor(()=>f.workflow.task(t.id).status==='blocked');assert.match(f.workflow.task(t.id).note,/Checks changed/);assert.equal(f.workflow.task(t.id).reviews.length,0);}finally{await f.cleanup();}
});

test('a scheduled task is not started before its due time',async()=>{
  const f=await fixture();try{const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Later',scheduledAt:new Date(Date.now()+400).toISOString()});await new Promise(r=>setTimeout(r,80));assert.equal(f.workflow.task(t.id).status,'queued');assert.equal(f.workflow.task(t.id).workspace,undefined);await waitFor(()=>f.workflow.task(t.id).status==='ready');}finally{await f.cleanup();}
});

test('manual SDK scheduling does not start tasks from the background timer',async()=>{
  const f=await fixture({autoRun:false,tickMs:10});try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Run only when ticked'});
    await new Promise(r=>setTimeout(r,70));
    assert.equal(f.workflow.task(t.id).status,'queued');assert.equal(f.workflow.task(t.id).workspace,undefined);
    await f.workflow.tick();await waitFor(()=>f.workflow.task(t.id).status==='ready');
  }finally{await f.cleanup();}
});

test('both unknown quotas stop calls until an owner explicitly requests a retry',async()=>{
  const calls=[];const f=await fixture({adapters:{run:async input=>{calls.push(input.agent);throw new RelayError('Usage limit reached','quota');}}});
  try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Preserve progress'});
    await waitFor(()=>!f.workflow.active&&f.workflow.task(t.id).status==='waiting_quota');
    for(let i=0;i<4;i++)await f.workflow.tick();
    assert.deepEqual(calls,['claude','codex']);
    assert.equal(f.workflow.availability('claude').resetAt,null);
    f.workflow.setAvailable('claude');
    await waitFor(()=>calls.length===3&&!f.workflow.active);
    assert.deepEqual(calls,['claude','codex','claude']);
  }finally{await f.cleanup();}
});

test('independent reviewers receive actual baseline-to-candidate file evidence',async()=>{
  let evidence;
  class Adapters extends DemoAdapters {async run(input){if(input.phase==='review')evidence=input.task.delta;return super.run(input);}}
  const f=await fixture({adapters:new Adapters({delayMs:1})});try{
    const t=f.workflow.enqueue({projectId:f.registered.id,objective:'Improve greeting'});
    await waitFor(()=>f.workflow.task(t.id).status==='ready');
    assert.equal(evidence.files[0].path,'hello.mjs');
    assert.match(evidence.files[0].before,/"Hello"/);assert.match(evidence.files[0].after,/Agent Relay/);assert.deepEqual(evidence.omitted,[]);
  }finally{await f.cleanup();}
});
