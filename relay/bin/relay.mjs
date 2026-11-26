#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import readline from 'node:readline/promises';
import { fileURLToPath } from 'node:url';
import { createWorkflow } from '../src/runtime.mjs';
import { startDashboard } from '../src/server.mjs';
import { VERSION } from '../src/util.mjs';

const [command='start',...args]=process.argv.slice(2);
const configFlag=args.indexOf('--config');
const configPath=path.resolve(configFlag>=0?args[configFlag+1]:'relay.json');
const load=()=>fs.existsSync(configPath)?JSON.parse(fs.readFileSync(configPath,'utf8')):{};
if (['--help','help','-h'].includes(command)) {
  console.log(`Agent Relay ${VERSION}\n\nnode bin/relay.mjs demo       Safe simulated workflow and dashboard\nnode bin/relay.mjs init       Interactive native setup; no installation or login\nnode bin/relay.mjs start      Start the configured runtime/dashboard\nnode bin/relay.mjs doctor     Read-only CLI/subscription/sandbox readiness checks\n\nAdd --config <file> to select a config. No agent execution occurs during init or doctor.\nNot published on npm. Start from this extracted package.`);
} else if(command==='init') {
  if(fs.existsSync(configPath))throw new Error('Config already exists. Edit it explicitly; the wizard will not overwrite it.');
  const rl=readline.createInterface({input:process.stdin,output:process.stdout});
  try{
    console.log('Agent Relay — local native setup\nUses existing CLI subscriptions. No API key or provider proxy.\n');
    const directory=path.resolve(await rl.question('Original project folder: '));
    if(!fs.existsSync(directory))throw new Error('Project folder does not exist.');
    const name=(await rl.question('Project name: ')).trim()||path.basename(directory);
    const checkText=await rl.question('Validation argv as JSON (example ["node","--test"]): ');
    const checks=checkText.trim()?[JSON.parse(checkText)]:[];
    let confirmed=false;
    if(checks.length){confirmed=(await rl.question('Allow these exact checks to execute trusted project code in a sandbox? Type yes: '))==='yes';if(!confirmed)throw new Error('No validation command was authorized; setup stopped.');}
    const dataDir=path.join(os.homedir(),'.agent-relay');
    const config={mode:'native',dataDir,port:4317,maxRounds:3,projects:[{name,directory,checks,checksConfirmed:confirmed,protectedPaths:[]}]};
    fs.writeFileSync(configPath,JSON.stringify(config,null,2)+'\n',{flag:'wx'});
    console.log('\nSaved '+configPath+'\nNext: node bin/relay.mjs doctor\nThen: node bin/relay.mjs start');
  }finally{rl.close();}
} else if(['demo','start','doctor'].includes(command)) {
  const config=load();
  if(command==='start'&&!fs.existsSync(configPath))throw new Error('Run node bin/relay.mjs init first, or start the safe demo with node bin/relay.mjs demo.');
  const mode=command==='demo'?'demo':config.mode||'native';
  const options={...config,mode,dataDir:command==='demo'?path.join(os.homedir(),'.agent-relay-demo'):config.dataDir,autoRun:command!=='doctor'};
  const workflow=await createWorkflow(options);
  if(command==='doctor') {try{console.log(JSON.stringify(await workflow.adapters.doctor(),null,2));}finally{await workflow.close();}}
  else{
    try{
      if(command==='demo'){
        const demoProject=path.join(os.homedir(),'AgentRelayDemoProject');
        if(!fs.existsSync(demoProject)){
          fs.mkdirSync(path.join(demoProject,'test'),{recursive:true});
          fs.writeFileSync(path.join(demoProject,'hello.mjs'),'export const greeting = "Hello";\n');
          fs.writeFileSync(path.join(demoProject,'test','hello.test.mjs'),'import { test } from "node:test";\nimport { strict as assert } from "node:assert";\nimport { greeting } from "../hello.mjs";\ntest("greeting is present",()=>assert.ok(greeting.startsWith("Hello")));\n');
          fs.writeFileSync(path.join(demoProject,'README.md'),'# Agent Relay demo project\n\nThese are source files. Tasks modify isolated copies only.\n');
        }
        if(!workflow.state().projects.some(p=>p.directory===fs.realpathSync(demoProject)))workflow.registerProject({name:'Demo greeting app',directory:demoProject,checks:[[process.execPath,'--test']],checksConfirmed:true});
      }else{
        for(const project of config.projects||[])if(!workflow.state().projects.some(p=>p.directory===fs.realpathSync(project.directory)))workflow.registerProject(project);
      }
      const server=await startDashboard(workflow,{port:config.port??4317});
      console.log('\nAgent Relay · '+mode.toUpperCase()+'\nPrivate dashboard launch link (keep private):\n'+server.launchUrl+'\n\nKeep this terminal open. Ctrl+C stops the runtime.\n');
      let stopping=false;
      const shutdown=async()=>{if(stopping)return;stopping=true;console.log('Stopping; waiting for active processes to terminate…');await server.close();await workflow.close();process.exit(0);};
      process.on('SIGINT',shutdown);process.on('SIGTERM',shutdown);
    }catch(error){await workflow.close();throw error;}
  }
} else {throw new Error('Unknown command. Run node bin/relay.mjs help.');}
