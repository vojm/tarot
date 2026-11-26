import os from 'node:os';
import path from 'node:path';
import { createWorkflow, startDashboard } from '../src/index.mjs';

// This is the real public API. It works with the extracted source, without npm.
// After installing the local .tgz, import from '@random-side-hobby/agent-relay'.
const workflow=await createWorkflow({mode:'demo',dataDir:path.join(os.homedir(),'.relay-embedded-example')});
workflow.on('event',event=>console.log(event.type,event.task || 'runtime'));
// Register a small trusted project outside dataDir before enqueuing a task.
// const project=workflow.registerProject({name:'My app',directory:'C:/projects/app',checks:[['node','--test']],checksConfirmed:true});
// workflow.enqueue({projectId:project.id,objective:'Improve the greeting without changing the public API.'});
const dashboard=await startDashboard(workflow,{port:4318});
console.log(dashboard.launchUrl);
process.on('SIGINT',async()=>{await dashboard.close();await workflow.close();process.exit(0);});
