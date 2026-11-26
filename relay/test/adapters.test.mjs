import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { EventEmitter } from 'node:events';
import { NativeAdapters } from '../src/adapters.mjs';
import { CodexConnection } from '../src/rpc.mjs';
import { resolveCli,subscriptionEnvironment } from '../src/process.mjs';

const reply={summary:'A focused change.',verdict:'complete',notes:[],changes:[{op:'write',path:'hello.mjs',content:'export const greeting="Hi";\n'}]};
const input={agent:'claude',phase:'implement',task:{objective:'Improve greeting'},context:{files:[],manifest:[],omitted:[]},onEvent:()=>{}};
const root=()=>fs.mkdtempSync(path.join(os.tmpdir(),'relay-adapter-'));

test('Claude is invoked with tools/MCP/hooks disabled and native subscription auth; prompt uses stdin',async()=>{
  const directory=root(),calls=[];
  const adapter=new NativeAdapters({dataDir:directory,cliPaths:{claude:process.execPath},captureProcess:async(exe,args,options)=>{
    calls.push({exe,args,options});
    if(args[0]==='auth')return{code:0,stdout:JSON.stringify({authMethod:'claude.ai'})};
    return{code:0,stdout:JSON.stringify({structured_output:reply})};
  }});
  try{assert.deepEqual(await adapter.run(input),reply);const run=calls[1];assert.ok(run.args.includes('--restricted'));assert.ok(run.args.includes('--safe-mode'));assert.equal(run.args[run.args.indexOf('--tools')+1],'');assert.equal(run.args[run.args.indexOf('--disallowedTools')+1],'*');assert.ok(run.args.includes('--strict-mcp-config'));assert.ok(!run.args.includes('--bare'));assert.ok(!run.args.includes('--dangerously-skip-permissions'));assert.match(run.options.input,/Improve greeting/);assert.equal(run.options.cwd,path.join(directory,'adapter-control'));}finally{fs.rmSync(directory,{recursive:true,force:true});}
});

test('Claude API auth is rejected before a model invocation',async()=>{
  const directory=root();let calls=0;const adapter=new NativeAdapters({dataDir:directory,cliPaths:{claude:process.execPath},captureProcess:async()=>{calls++;return{code:0,stdout:JSON.stringify({authMethod:'api_key'})};}});
  try{await assert.rejects(adapter.run(input),/native subscription/);assert.equal(calls,1);}finally{fs.rmSync(directory,{recursive:true,force:true});}
});

test('only explicit quota failures trigger quota state; malformed provider output cannot produce a patch',async()=>{
  const directory=root();let response=JSON.stringify({is_error:true,result:"You've hit your limit"});
  const adapter=new NativeAdapters({dataDir:directory,cliPaths:{claude:process.execPath},captureProcess:async(exe,args)=>args[0]==='auth'?{code:0,stdout:JSON.stringify({authMethod:'claude.ai'})}:{code:1,stdout:response,stderr:''}});
  try{await assert.rejects(adapter.run(input),e=>e.kind==='quota');response='not json';await assert.rejects(adapter.run(input),e=>e.kind==='protocol');}finally{fs.rmSync(directory,{recursive:true,force:true});}
});

class FakeCodex extends EventEmitter {
  constructor({auth='chatgpt',ready='ready',probe=77,answer=reply}={}){super();this.calls=[];this.auth=auth;this.ready=ready;this.probe=probe;this.answer=answer;}
  send(value){this.calls.push(value);}
  async request(method,params){this.calls.push({method,params});
    if(method==='initialize')return{};
    if(method==='account/read')return{account:{type:this.auth}};
    if(method==='windowsSandbox/readiness')return{status:this.ready};
    if(method==='thread/start')return{thread:{id:'thread_test'}};
    if(method==='turn/start'){setImmediate(()=>{this.emit('notification',{method:'item/agentMessage/delta',params:{delta:JSON.stringify(this.answer)}});this.emit('notification',{method:'turn/completed',params:{turn:{status:'completed'}}});});return{turn:{id:'turn_test'}};}
    if(method==='command/exec')return{exitCode:params.command[1]==='-e'?this.probe:0,stdout:'fixture result',stderr:''};
    throw new Error('Unexpected method '+method);
  }
  async close(){this.closed=true;}
}

test('Codex proposal transport forces read-only mode; no unrestricted model turn',async()=>{
  const directory=root(),connection=new FakeCodex();let launchArgs;
  const adapter=new NativeAdapters({dataDir:directory,cliPaths:{codex:process.execPath},platform:'win32',connectionFactory:(exe,args)=>{launchArgs=args;return connection;}});
  try{assert.deepEqual(await adapter.run({...input,agent:'codex'}),reply);assert.ok(launchArgs.includes('features.shell_tool=false'));assert.ok(launchArgs.includes('mcp_servers={}'));const turn=connection.calls.find(x=>x.method==='turn/start');assert.equal(turn.params.sandboxPolicy.type,'readOnly');assert.equal(turn.params.sandboxPolicy.networkAccess,false);assert.equal(turn.params.approvalPolicy,'never');assert.equal(connection.closed,true);}finally{fs.rmSync(directory,{recursive:true,force:true});}
});

test('native adapter fixtures wire the Empress brief and Judgment assessments to read-only provider turns', async () => {
  const directory = root();
  const brief = {
    status: 'ready', summary: 'Verify the greeting export.', questions: [],
    criteria: [{
      requirement: 'Greeting is exported.', expectedEvidence: 'Greeting check executes the module.',
      verification: 'check', checkNumbers: [1],
    }],
  };
  const review = {
    summary: 'Greeting matched the criterion.', verdict: 'complete', notes: [], changes: [],
    assessments: [{ criterionId: 'AC1', result: 'supported', evidence: 'The configured greeting case passed.' }],
  };
  const connection = new FakeCodex({ answer: review });
  let claudeTurn;
  const adapter = new NativeAdapters({
    dataDir: directory, cliPaths: { claude: process.execPath, codex: process.execPath },
    connectionFactory: () => connection,
    captureProcess: async (executable, args, options) => {
      if (args[0] === 'auth') return { code: 0, stdout: JSON.stringify({ authMethod: 'claude.ai' }) };
      claudeTurn = { args, options };
      return { code: 0, stdout: JSON.stringify({ structured_output: brief }) };
    },
  });
  try {
    const configuredChecks = [{ number: 1, command: ['node', '--test'] }];
    assert.deepEqual(await adapter.run({ ...input, phase: 'brief', task: { ...input.task, configuredChecks } }), brief);
    const schema = JSON.parse(claudeTurn.args[claudeTurn.args.indexOf('--json-schema') + 1]);
    assert.ok(schema.properties.criteria);
    assert.equal(schema.properties.changes, undefined);
    assert.equal(claudeTurn.args[claudeTurn.args.indexOf('--tools') + 1], '');
    assert.match(claudeTurn.options.input, /The Empress/);

    const assuranceBrief = { ...brief, criteria: [{ id: 'AC1', ...brief.criteria[0] }] };
    assert.deepEqual(await adapter.run({ ...input, agent: 'codex', phase: 'review', task: { assuranceBrief, configuredChecks } }), review);
    const turn = connection.calls.find(call => call.method === 'turn/start');
    assert.ok(turn.params.outputSchema.required.includes('assessments'));
    assert.equal(turn.params.sandboxPolicy.type, 'readOnly');
  } finally { fs.rmSync(directory, { recursive: true, force: true }); }
});

test('Windows sandbox readiness and negative-write probe gate configured command execution',async()=>{
  const directory=root(),workspace=path.join(directory,'task');fs.mkdirSync(workspace);let connection=new FakeCodex({ready:'notConfigured'});
  const adapter=new NativeAdapters({dataDir:directory,cliPaths:{codex:process.execPath},platform:'win32',connectionFactory:()=>connection});
  try{
    await assert.rejects(adapter.check({cwd:workspace,command:['node','--test']}),e=>e.kind==='sandbox');assert.ok(!connection.calls.some(c=>c.method==='command/exec'));
    connection=new FakeCodex({probe:0});await assert.rejects(adapter.check({cwd:workspace,command:['node','--test']}),/probe failed/);assert.equal(connection.calls.filter(c=>c.method==='command/exec').length,1);
    connection=new FakeCodex();const result=await adapter.check({cwd:workspace,command:['node','--test']});assert.equal(result.exitCode,0);const check=connection.calls.filter(c=>c.method==='command/exec').at(-1);
    assert.deepEqual(check.params.command,['node','--test']);assert.equal(check.params.sandboxPolicy.type,'workspaceWrite');assert.deepEqual(check.params.sandboxPolicy.writableRoots,[workspace]);assert.equal(check.params.sandboxPolicy.networkAccess,false);assert.equal(check.params.env.GITHUB_TOKEN,null);
  }finally{fs.rmSync(directory,{recursive:true,force:true});}
});

test('subscription-only environment refuses API routes without printing values',()=>{
  const old=process.env.ANTHROPIC_API_KEY;process.env.ANTHROPIC_API_KEY='test-secret-value';try{assert.throws(()=>subscriptionEnvironment(),e=>e.message.includes('ANTHROPIC_API_KEY')&&!e.message.includes('test-secret-value'));}finally{if(old===undefined)delete process.env.ANTHROPIC_API_KEY;else process.env.ANTHROPIC_API_KEY=old;}
});

test('stdio transport denies unrecognized permission requests and closes pending RPCs',async()=>{
  const fixture=path.resolve('test/fake-codex.mjs');
  const connection=new CodexConnection({command:process.execPath,prefix:[fixture]},[],{cwd:process.cwd(),env:process.env});
  const blocked=[];connection.on('blockedRequest',e=>blocked.push(e.method));
  try{await connection.request('initialize',{});const reply=await connection.request('sample',{});assert.equal(reply.denied,true);assert.deepEqual(blocked,['item/commandExecution/requestApproval']);}finally{await connection.close();}
});
