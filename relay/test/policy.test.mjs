import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { relativePath,safePath,prepareProposal,applyProposal,riskOf } from '../src/workspace.mjs';
import { parseReply,limitError } from '../src/util.mjs';
import { Store } from '../src/store.mjs';

test('Windows path escapes, credentials and reserved paths fail closed',()=>{
  for(const p of ['../out','C:/outside','foo\\bar','/root/x','a/../x','a//b','src/NUL.txt','x/COM1','trailing.','x:stream','\.env','.env.production','.git/config','.codex/config.toml','src/../../out'])assert.throws(()=>relativePath(p),undefined,p);
  assert.equal(relativePath('src/app.mjs'),'src/app.mjs');
});
test('dangling symbolic links cannot redirect controller writes',()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-path-'));try{fs.symlinkSync(path.join(root,'absent-target'),path.join(root,'link'));assert.throws(()=>safePath(root,'link'),/links/);}finally{fs.rmSync(root,{recursive:true,force:true});}
});
test('tests, dependencies, deletes, and custom prefixes require human approval',()=>{
  for(const p of ['package.json','package-lock.json','test/example.mjs','src/example.test.js','scripts/build.mjs','src/auth/login.ts'])assert.ok(riskOf({op:'write',path:p},{protectedPaths:['src/auth']}),p);
  assert.ok(riskOf({op:'delete',path:'src/a.ts'},{}));assert.equal(riskOf({op:'write',path:'src/a.ts'},{}),null);
});
test('a mutated proposal cannot reuse the original digest',()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-proposal-'));try{const proposal=prepareProposal(root,{changes:[{op:'write',path:'readme.md',content:'safe'}]},{});proposal.changes[0].content='different';assert.throws(()=>applyProposal(root,proposal),/stale/);assert.equal(fs.existsSync(path.join(root,'readme.md')),false);}finally{fs.rmSync(root,{recursive:true,force:true});}
});
test('review output cannot contain edits; invalid JSON never becomes executable work',()=>{
  assert.throws(()=>parseReply('not json','implement'),/invalid structured/);
  assert.throws(()=>parseReply({summary:'x',verdict:'complete',notes:[],changes:[{op:'write',path:'a.txt',content:'x'}]},'review'),/reviewer attempted/);
  assert.equal(limitError({error:{codexErrorInfo:'usageLimitExceeded'}}),true);assert.equal(limitError('HTTP 500 network timeout'),false);
});
test('state directory has one owner and log redaction preserves valid JSON',()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-store-'));let store;
  try{store=new Store(root);assert.throws(()=>new Store(root),/running owner/);store.event('sample',{message:'password=abc and Bearer abcdefghijklmno',token:'sk-abcdefghijklmnop123456789'});const event=store.events()[0];assert.match(event.data.message,/REDACTED/);assert.equal(event.data.token,'[REDACTED]');}finally{store?.close();fs.rmSync(root,{recursive:true,force:true});}
});
