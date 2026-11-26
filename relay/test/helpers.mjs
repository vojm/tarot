import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import { createWorkflow, DemoAdapters } from '../src/index.mjs';

export async function fixture(options={}) {
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-test-'));
  const project=path.join(root,'project');fs.mkdirSync(project);
  fs.writeFileSync(path.join(project,'hello.mjs'),'export const greeting = "Hello";\n');
  const workflow=await createWorkflow({dataDir:path.join(root,'state'),adapters:new DemoAdapters({delayMs:1}),tickMs:10,...options});
  const registered=workflow.registerProject({name:'Test',directory:project,checks:[['node','--test']],checksConfirmed:true});
  return {root,project,workflow,registered,cleanup:async()=>{await workflow.close();fs.rmSync(root,{recursive:true,force:true});}};
}
export async function waitFor(fn,timeout=4000) {
  const deadline=Date.now()+timeout;
  while(Date.now()<deadline){const value=fn();if(value)return value;await new Promise(r=>setTimeout(r,10));}
  assert.fail('Timed out waiting for state');
}
