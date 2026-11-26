import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { EventEmitter } from 'node:events';
import { Store } from './store.mjs';
import { DemoAdapters, NativeAdapters } from './adapters.mjs';
import { applyProposal, contextPacket, files, fingerprint, prepareProposal, safePath, snapshot } from './workspace.mjs';
import { abortCheck, clone, hash, id, redact, RelayError, VERSION } from './util.mjs';
import { guidanceDigest, parseWorkflowReply, recordBrief, recordEvidence } from './assurance.mjs';

const activeStatuses = ['queued','running'];
const finished = ['ready','blocked','cancelled'];

export class Workflow extends EventEmitter {
  constructor(options = {}) {
    super();
    if (!['demo','native'].includes(options.mode || 'demo')) throw new Error('mode must be demo or native');
    this.options = {mode:'demo',maxRounds:3,autoRun:true,...options};
    if(!Number.isInteger(this.options.maxRounds)||this.options.maxRounds<1||this.options.maxRounds>10)throw new Error('maxRounds must be an integer from 1 to 10.');
    this.directory = path.resolve(options.dataDir || path.join(os.homedir(),'.agent-relay'));
    this.store = new Store(this.directory);
    this.adapters = options.adapters || (this.options.mode === 'demo' ? new DemoAdapters(options.demo) : new NativeAdapters({dataDir:this.directory,...options.native}));
    this.active = null; this.closed = false; this.pumping = false;
    this.recover();
    this.timer = setInterval(() => { if (this.options.autoRun) this.tick(); }, options.tickMs || 1500); this.timer.unref();
  }
  event(type,data={},task=null) { const event=this.store.event(type,data,task); this.emit('event',event); return event; }
  save(task) { const latest=this.store.get('task',task.id);if(latest?.messages?.length>task.messages.length)task.messages=latest.messages;task.updatedAt = new Date().toISOString(); this.store.put('task',task); this.emit('change'); return task; }
  task(key) { const task=this.store.get('task',key); if (!task) throw new Error('Task not found.'); return task; }
  project(key) { const project=this.store.get('project',key); if (!project) throw new Error('Project not found.'); return project; }
  recover() {
    for (const task of this.store.all('task')) {
      if (['running','queued','waiting_approval','pausing'].includes(task.status)) {
        task.status='interrupted'; task.pending=null;
        task.note='Runtime restarted. Inspect the preserved workspace, then resume explicitly.';
        this.save(task); this.event('task.recovered',{phase:task.phase},task.id);
      }
    }
    for (const approval of this.store.all('approval')) {
      if (approval.status==='pending') { approval.status='expired'; this.store.put('approval',approval); }
    }
  }
  registerProject(input) {
    if (!input || typeof input.directory!=='string' || typeof input.name!=='string' || !input.name.trim()) throw new Error('Project name and directory are required.');
    const directory=fs.realpathSync(path.resolve(input.directory));
    if (!fs.statSync(directory).isDirectory()) throw new Error('Project must be a directory.');
    const relative=path.relative(directory,this.directory);
    if (relative==='' || (!relative.startsWith('..') && !path.isAbsolute(relative))) throw new Error('Runtime state must be outside the project directory.');
    const back=path.relative(this.directory,directory);
    if (back==='' || (!back.startsWith('..') && !path.isAbsolute(back))) throw new Error('Register original projects outside the runtime state directory.');
    const checks=input.checks || [];
    if (!Array.isArray(checks) || checks.length>5 || checks.some(c=>!Array.isArray(c) || c.length<1 || c.length>30 || c.some(x=>typeof x!=='string' || x.length>2000 || x.includes('\0')))) throw new Error('Checks must be up to five explicit argv arrays.');
    if (checks.length && input.checksConfirmed!==true) throw new Error('Confirm the exact checks before allowing project code to execute in the sandbox.');
    const contextFiles=input.contextFiles || [], protectedPaths=input.protectedPaths || [];
    if (![contextFiles,protectedPaths].every(v=>Array.isArray(v) && v.length<=100 && v.every(x=>typeof x==='string' && x.length<=220))) throw new Error('Invalid context/protected-path list.');
    const manifest=files(directory);
    const project={id:id(),name:input.name.trim().slice(0,100),directory,checks,contextFiles,protectedPaths,checksConfirmed:checks.length>0,files:manifest.length,createdAt:new Date().toISOString()};
    this.store.put('project',project); this.event('project.registered',{id:project.id,name:project.name,directory,files:manifest.length,checks}); this.emit('change');
    return clone(project);
  }
  enqueue(input) {
    const project=this.project(input.projectId);
    if (typeof input.objective!=='string' || !input.objective.trim() || input.objective.length>16_000) throw new Error('Objective must contain 1–16,000 characters.');
    if (input.assurance !== undefined && typeof input.assurance !== 'boolean') throw new Error('Assurance must be a boolean.');
    const scheduledAt=input.scheduledAt ? new Date(input.scheduledAt).toISOString() : null;
    const task={id:id(),projectId:project.id,project:clone(project),objective:input.objective.trim(),status:'queued',phase:'implement',round:0,writer:null,lastWriter:null,checks:[],messages:[],reviews:[],checkpoints:[],pending:null,owner:null,scheduledAt,createdAt:new Date().toISOString(),updatedAt:new Date().toISOString(),note:'Queued for the local runtime.',fallbackUsed:false,changes:[]};
    if (input.assurance) {
      task.phase = 'brief';
      task.assurance = { baseRevision: null, brief: null, checkedRevision: null, evidence: null };
    }
    this.save(task); this.event('task.queued',{objective:task.objective,scheduledAt,assurance:!!task.assurance},task.id);
    if (this.options.autoRun) this.tick();
    return clone(task);
  }
  availability(agent) {
    const value=this.store.get('agent',agent) || {id:agent,available:true,resetAt:null,reason:null};
    if (!value.available && value.resetAt && Date.now()>=value.resetAt) {
      value.available=true; value.reason='Reported reset passed; availability is provisional until the next successful call.';
      this.store.put('agent',value); this.event('quota.reset_due',{agent,resetAt:value.resetAt});
    }
    return value;
  }
  setAvailable(agent) {
    if (!['claude','codex'].includes(agent)) throw new Error('Unknown agent.');
    this.store.put('agent',{id:agent,available:true,resetAt:null,reason:'Owner requested a retry; quota is not yet verified.'});
    this.event('quota.retry_requested',{agent});
    for (const task of this.store.all('task')) if (['waiting_quota','review_pending'].includes(task.status)) { task.status='queued'; this.save(task); }
    if (this.options.autoRun) this.tick();
  }
  unavailable(agent,error,task) {
    this.store.put('agent',{id:agent,available:false,resetAt:error.resetAt>Date.now()?error.resetAt:null,reason:error.message});
    this.event('quota.exhausted',{agent,resetAt:error.resetAt || null,reason:error.message},task.id);
  }
  async tick() {
    if (this.closed || this.active || this.pumping) return;
    this.pumping=true;
    try {
      for (const agent of ['claude','codex']) this.availability(agent);
      for (const task of this.store.all('task')) {
        if (task.status==='waiting_quota' || task.status==='review_pending') {
          const next=this.agentFor(task);
          if (next) {task.status='queued';this.save(task);}
        }
      }
      const task=this.store.all('task').find(t=>t.status==='queued' && (!t.scheduledAt || new Date(t.scheduledAt).getTime()<=Date.now()));
      if (!task) return;
      const controller=new AbortController();
      this.active={id:task.id,controller,promise:null};
      const promise=this.execute(task,controller.signal).catch(error=>{
        const current=this.task(task.id);
        if (error.kind==='aborted') {
          current.status=current.cancelRequested ? 'cancelled' : 'paused'; current.note='Stopped; partial work is preserved. No next writer starts before process termination.';
        } else { current.status='blocked';current.note=redact(error.message); }
        current.owner=null; this.save(current); this.event('task.stopped',{kind:error.kind || 'error',message:current.note},current.id);
      }).finally(()=>{this.active=null;this.emit('change');if (this.options.autoRun) queueMicrotask(()=>this.tick());});
      this.active.promise=promise;
    } finally { this.pumping=false; }
  }
  agentFor(task) {
    if (task.phase==='validate') return 'codex';
    if (task.phase==='handoff_review') return this.availability('claude').available ? 'claude' : null;
    if (task.phase==='review') {
      const other=task.lastWriter==='codex' ? 'claude' : 'codex';
      return this.availability(other).available ? other : null;
    }
    if (this.availability('claude').available) return 'claude';
    if (this.availability('codex').available) return 'codex';
    return null;
  }
  async execute(task,signal) {
    task.status='running'; task.note='Preparing isolated workspace.';this.save(task);
    if (!task.workspace) {
      const base=path.join(this.directory,'tasks',task.id);
      task.workspace=path.join(base,'workspace'); task.baseline=path.join(base,'baseline');
      snapshot(task.project.directory,task.baseline); snapshot(task.baseline,task.workspace);
      task.treeHash=fingerprint(task.workspace);
      if (task.assurance) task.assurance.baseRevision=task.treeHash;
      this.save(task); this.event('workspace.created',{workspace:task.workspace,original:task.project.directory,treeHash:task.treeHash},task.id);
    }
    while (!signal.aborted && !this.closed) {
      task=this.task(task.id);
      if (task.status!=='running') return;
      if (task.assurance) this.checkAssuranceState(task);
      if (task.phase==='implement' && task.lastWriter==='codex' && this.availability('claude').available) {
        task.phase='handoff_review';this.save(task);
      }
      if(task.phase==='implement' && task.round>=this.options.maxRounds){task.status='blocked';task.owner=null;task.note='Repair-round limit reached. Submit a new task after inspection to authorize further work.';this.save(task);return;}
      const agent=this.agentFor(task);
      if (!agent) {
        task.status=task.phase==='review' && task.lastWriter==='codex' ? 'review_pending' : 'waiting_quota';
        task.owner=null;task.note='Waiting for an available agent. No paid fallback or guessed reset.';this.save(task);return;
      }
      task.owner=agent;
      task.note=task.phase==='brief' ? 'The Empress is preparing acceptance criteria.'
        : task.phase==='validate' ? 'Running configured checks.' : `${agent} · ${task.phase.replace('_',' ')}`;
      this.save(task);
      if (task.phase==='validate') { await this.validate(task,signal); continue; }
      const inputTree=fingerprint(task.workspace);
      const context=contextPacket(task.phase==='brief' ? task.baseline : task.workspace,task.project.contextFiles);
      this.event('context.prepared',{agent,phase:task.phase,included:context.files.map(x=>x.path),omitted:context.omitted},task.id);
      let reply;
      try {
        const compact={objective:task.objective,round:task.round,fallbackUsed:task.fallbackUsed,messages:task.messages,checkpoints:task.checkpoints.slice(-4),checks:task.checks,reviews:task.reviews.slice(-3)};
        if (task.assurance) {
          compact.configuredChecks = task.project.checks.map((command, index) => ({ number: index + 1, command }));
          if (task.phase === 'brief') compact.priorBrief = task.assurance.brief;
          else compact.assuranceBrief = task.assurance.brief;
        }
        if (task.phase==='review' || task.phase==='handoff_review') {
          const delta={files:[],omitted:[]};let remaining=80_000;
          for(const diff of this.inspect(task.id).diffs){const size=(diff.before?.length||0)+(diff.after?.length||0);if(size>remaining)delta.omitted.push(diff.path);else{delta.files.push(diff);remaining-=size;}}
          compact.delta=delta;
        }
        reply=await this.adapters.run({agent,phase:task.phase,task:task.assurance ? clone(compact) : compact,context,signal,onEvent:(type,data)=>this.event(type,data,task.id)});
        abortCheck(signal);
        this.store.put('agent',{id:agent,available:true,resetAt:null,checkedAt:new Date().toISOString(),reason:'Last native call succeeded; remaining allowance is not inferred.'});
        if(fingerprint(task.workspace)!==inputTree)throw new RelayError('Workspace changed during agent generation. Re-plan from the actual files.', 'workspace');
        if (task.assurance && (task.phase==='brief' || task.phase==='review')
          && fingerprint(task.baseline)!==task.assurance.baseRevision) {
          throw new RelayError('Original task snapshot changed during assessment. Create a new task.', 'workspace');
        }
        const latest=this.task(task.id);
        if (latest.messages.length!==task.messages.length) {
          this.event('agent.response_superseded',{agent,reason:'Owner instructions arrived; re-planning before applying any proposal.'},task.id);
          task=latest;continue;
        }
        reply=parseWorkflowReply(reply,task.phase,compact);
      } catch(error) {
        if (error.kind!=='quota') throw error;
        this.unavailable(agent,error,task);
        if ((task.phase==='implement' || task.phase==='brief') && agent==='claude') {
          if (task.phase==='implement') task.fallbackUsed=true;
          this.save(task);
          continue;
        }
        task.status=task.phase==='review' && task.lastWriter==='codex' ? 'review_pending' : 'waiting_quota';task.owner=null;task.note='Usage limit reached; state and files are preserved.';this.save(task);return;
      }
      this.event('agent.result',{agent,phase:task.phase,...reply},task.id);
      task.lastResponse=reply;
      if (task.phase==='brief') {
        this.finishBrief(task,reply,agent);
        continue;
      }
      if (task.phase==='implement') {
        if (reply.verdict==='blocked') {task.status='blocked';task.note=reply.summary;task.owner=null;this.save(task);return;}
        if (++task.round>this.options.maxRounds) throw new RelayError('Repair-round limit reached. Inspect results before continuing.', 'limit');
        const proposal=prepareProposal(task.workspace,reply,task.project);
        task.pending={kind:'changes',proposal,agent,summary:reply.summary};this.save(task);
        if (proposal.needsApproval) {
          this.requestApproval(task,'changes',{summary:reply.summary,changes:proposal.changes,digest:proposal.digest,treeHash:proposal.treeHash});return;
        }
        this.finishApply(task);
      } else {
        task.reviews.push({agent,phase:task.phase,treeHash:fingerprint(task.workspace),...reply,time:new Date().toISOString()});
        if (task.assurance && task.phase==='review') {
          task.assurance.evidence=recordEvidence(task,reply,agent,inputTree,this.options.mode==='demo');
          this.event('assurance.reviewed',task.assurance.evidence,task.id);
        }
        if (reply.verdict==='blocked') {task.status='blocked';task.note=reply.summary;task.owner=null;this.save(task);return;}
        const failedCriterion=task.assurance?.evidence?.criteria.some(criterion=>criterion.result==='failed');
        if (reply.verdict==='revise' || task.phase==='review' && failedCriterion) {
          if (task.round>=this.options.maxRounds) {task.status='blocked';task.note='Review requests changes, but repair-round limit has been reached.';task.owner=null;this.save(task);return;}
          task.lastWriter=task.phase==='handoff_review' ? null : task.lastWriter;
          task.phase='implement';this.save(task);continue;
        }
        if (task.phase==='handoff_review') {
          task.lastWriter=null;task.phase='implement';this.save(task);this.event('ownership.returned',{to:'claude',after:'reviewed backup delta'},task.id);continue;
        }
        if (task.assurance && !task.assurance.evidence.supported) {
          task.status='blocked';task.owner=null;task.note='Judgment found incomplete acceptance evidence. Inspect the criterion results before continuing.';
          this.save(task);this.event('assurance.blocked',{reason:task.note},task.id);return;
        }
        task.status=task.project.checks.length ? 'ready' : 'blocked';
        task.note=task.project.checks.length ? 'Independent review and configured checks completed. Inspect the isolated files; original project is unchanged.' : 'Review completed, but no checks were configured. Add checks in a new project registration or inspect manually.';
        task.owner=null;this.save(task);this.event('task.ready',{status:task.status,workspace:task.workspace},task.id);return;
      }
    }
    abortCheck(signal);
  }
  checkAssuranceState(task) {
    const { assurance } = task;
    if (fingerprint(task.workspace)!==task.treeHash) {
      throw new RelayError('Candidate changed outside Relay. Create a new task from the intended source to verify it.', 'workspace');
    }
    if ((task.phase==='brief' || task.phase==='review') && fingerprint(task.baseline)!==assurance.baseRevision) {
      throw new RelayError('Original task snapshot changed. Create a new task before assessing it.', 'workspace');
    }
    if (task.phase!=='brief' && assurance.brief?.inputDigest!==guidanceDigest(task)) {
      task.phase='brief';
      task.checks=[];
      assurance.checkedRevision=null;
      assurance.evidence=null;
      this.save(task);
      this.event('assurance.brief_stale',{reason:'Owner guidance changed.'},task.id);
    }
    if (task.phase==='review' && (assurance.checkedRevision!==task.treeHash
      || task.checks.length!==task.project.checks.length || task.checks.some(check=>check.exitCode!==0))) {
      throw new RelayError('Independent review requires successful configured checks on the current candidate.', 'workspace');
    }
  }
  finishBrief(task,reply,agent) {
    const brief=recordBrief(task,reply,agent);
    task.assurance.brief=brief;
    task.assurance.checkedRevision=null;
    task.assurance.evidence=null;
    task.checks=[];
    task.owner=null;
    if (brief.status==='ready') {
      task.phase='implement';
      task.note='Acceptance criteria and verification plan are ready.';
    } else if (brief.status==='needs_input') {
      task.status='waiting_clarification';
      task.note='The Empress needs a product decision. Send guidance to prepare a revised brief.';
    } else {
      task.status='blocked';
      task.note=!task.project.checks.length
        ? 'No configured checks. Register a project with approved checks and submit a new task.'
        : 'The Empress could not establish a complete verification plan. Inspect the brief and gaps.';
    }
    this.save(task);
    this.event('assurance.brief_recorded',brief,task.id);
  }
  requestApproval(task,kind,detail) {
    const approval={id:id(),taskId:task.id,kind,status:'pending',createdAt:new Date().toISOString(),expiresAt:Date.now()+24*60*60*1000,...detail};
    this.store.transaction(()=>{this.store.put('approval',approval);task.status='waiting_approval';task.owner=null;task.approvalId=approval.id;task.note='Waiting for owner approval of this exact change set.';this.save(task);this.event('approval.requested',{id:approval.id,kind,digest:detail.digest},task.id);});
  }
  finishApply(task) {
    const pending=task.pending;
    const checkpointDir=path.join(this.directory,'tasks',task.id,'checkpoints',String(task.round));
    snapshot(task.workspace,checkpointDir);
    this.event('changes.applying',{digest:pending.proposal.digest,paths:pending.proposal.changes.map(c=>c.path)},task.id);
    task.treeHash=applyProposal(task.workspace,pending.proposal);
    task.checkpoints.push({round:task.round,agent:pending.agent,summary:pending.summary,treeHash:task.treeHash,directory:checkpointDir,time:new Date().toISOString()});
    task.changes.push(...pending.proposal.changes.map(c=>({op:c.op,path:c.path,by:pending.agent,round:task.round})));
    task.lastWriter=pending.agent;task.phase='validate';task.checks=[];task.pending=null;task.approvalId=null;
    if (task.assurance) {
      task.assurance.checkedRevision=null;
      task.assurance.evidence=null;
    }
    this.save(task);this.event('changes.applied',{treeHash:task.treeHash,writer:task.lastWriter},task.id);
  }
  async validate(task,signal) {
    const before=fingerprint(task.workspace);
    if (task.assurance) task.checks=[];
    for (let i=task.checks.length;i<task.project.checks.length;i++) {
      abortCheck(signal);
      const result=await this.adapters.check({cwd:task.workspace,command:[...task.project.checks[i]],signal,onEvent:(type,data)=>this.event(type,data,task.id)});
      abortCheck(signal);
      if (!Number.isInteger(result.exitCode)) throw new RelayError('Check did not report a reliable exit code.', 'protocol');
      if (task.assurance && (!Array.isArray(result.command) || hash(result.command)!==hash(task.project.checks[i]))) {
        throw new RelayError('Check result does not identify the configured command.', 'protocol');
      }
      if (task.assurance && fingerprint(task.workspace)!==before) {
        throw new RelayError('Checks changed tracked snapshot content. Evidence was discarded.', 'workspace');
      }
      task.checks.push(result);this.save(task);this.event('check.completed',result,task.id);
    }
    if (fingerprint(task.workspace)!==before) throw new RelayError('Checks changed tracked snapshot content. Inspect the workspace before continuing.', 'workspace');
    if (task.checks.some(c=>c.exitCode!==0)) {
      if (task.round>=this.options.maxRounds) {task.status='blocked';task.owner=null;task.note='Checks still fail after the configured repair limit.';this.save(task);return;}
      task.phase='implement';this.save(task);return;
    }
    if (task.assurance) task.assurance.checkedRevision=before;
    task.phase='review';this.save(task);
  }
  decide(approvalId,accept) {
    if (typeof accept!=='boolean') throw new Error('Approval decision must be a boolean.');
    const approval=this.store.get('approval',approvalId);
    if (!approval || approval.status!=='pending') throw new Error('Approval is no longer pending.');
    const task=this.task(approval.taskId);
    if (this.active?.id===task.id) throw new Error('Wait for the active process to stop before deciding.');
    if (task.status!=='waiting_approval' || task.approvalId!==approvalId) throw new Error('Approval does not match current task state.');
    if (Date.now()>approval.expiresAt || !task.pending || hash(task.pending.proposal.changes)!==approval.digest || fingerprint(task.workspace)!==approval.treeHash
      || task.assurance && task.assurance.brief?.inputDigest!==guidanceDigest(task)) {
      approval.status='expired';this.store.put('approval',approval);task.status='interrupted';task.pending=null;task.note='Approval expired or workspace changed. Re-plan from the actual files.';this.save(task);this.event('approval.expired',{id:approvalId},task.id);throw new Error(task.note);
    }
    approval.status=accept ? 'accepted' : 'rejected';approval.decidedAt=new Date().toISOString();this.store.put('approval',approval);this.event('approval.decided',{id:approvalId,accepted:accept,digest:approval.digest},task.id);
    if (accept) {this.finishApply(task);task.status='queued';this.save(task);}
    else {task.status='blocked';task.pending=null;task.owner=null;task.note='Owner rejected the proposed change set. Send revised instructions and resume.';this.save(task);}
    if (this.options.autoRun) this.tick();
  }
  message(taskId,text) {
    const task=this.task(taskId);
    if (typeof text!=='string' || !text.trim() || text.length>8000) throw new Error('Message must contain 1–8,000 characters.');
    task.messages.push({id:id(),text:text.trim(),time:new Date().toISOString()});
    if (task.status==='waiting_approval') {
      const approval=this.store.get('approval',task.approvalId);
      if (approval?.status==='pending') {approval.status='expired';this.store.put('approval',approval);}
      task.pending=null;task.approvalId=null;task.status='paused';task.phase=task.assurance ? 'brief' : 'implement';task.note='New instructions invalidate the old proposal. Resume to re-plan.';
    }
    const answering=task.status==='waiting_clarification';
    if (answering) {
      task.status='queued';
      task.note='Guidance received. The Empress will prepare a revised brief.';
    }
    this.save(task);
    this.event('owner.message',{text:text.trim(),delivery:'next checkpoint; does not change permissions'},task.id);
    if (answering && this.options.autoRun) this.tick();
  }
  async pause(taskId,cancel=false) {
    const task=this.task(taskId);
    if (finished.includes(task.status)) throw new Error('Task is already finished.');
    if (task.approvalId) {const approval=this.store.get('approval',task.approvalId);if (approval?.status==='pending') {approval.status='expired';this.store.put('approval',approval);}task.pending=null;task.approvalId=null;}
    if (this.active?.id===taskId) {
      task.status='pausing';task.cancelRequested=cancel;this.save(task);const promise=this.active.promise;this.active.controller.abort();await promise;
    } else {task.status=cancel?'cancelled':'paused';task.owner=null;this.save(task);}
    this.event(cancel?'task.cancelled':'task.paused',{partialWork:'preserved'},taskId);
  }
  resume(taskId) {
    const task=this.task(taskId);
    if (task.assurance?.brief?.status==='needs_input' && task.assurance.brief.inputDigest===guidanceDigest(task)) {
      throw new Error('Send guidance to answer the open clarification before resuming.');
    }
    if (this.active?.id===taskId || activeStatuses.includes(task.status) || task.status==='waiting_approval' || finished.includes(task.status) && task.status!=='blocked') throw new Error('Task cannot be resumed in its current state.');
    task.status='queued';task.pending=null;task.cancelRequested=false;task.owner=null;
    if (task.phase==='implement' && task.round>=this.options.maxRounds) task.note='Repair limit unchanged; submit a new task if another round is needed.';
    this.save(task);this.event('task.resumed',{},taskId);if (this.options.autoRun) this.tick();
  }
  inspect(taskId) {
    const task=this.task(taskId);
    const paths=new Set(task.changes.map(x=>x.path));
    if(task.workspace){const base=new Map(files(task.baseline).map(f=>[f.path,f.hash]));for(const f of files(task.workspace)){if(base.get(f.path)!==f.hash)paths.add(f.path);base.delete(f.path);}for(const p of base.keys())paths.add(p);}
    const diffs=[];
    if (task.workspace) for (const p of paths) {
      const baseline=safePath(task.baseline,p),current=safePath(task.workspace,p);
      diffs.push({path:p,before:fs.existsSync(baseline)?fs.readFileSync(baseline,'utf8').slice(0,128000):null,after:fs.existsSync(current)?fs.readFileSync(current,'utf8').slice(0,128000):null});
    }
    if (task.assurance?.brief) {
      const { evidence, brief }=task.assurance;
      brief.stale=brief.inputDigest!==guidanceDigest(task);
      if (evidence) evidence.stale=evidence.revision!==fingerprint(task.workspace)
        || task.assurance.baseRevision!==fingerprint(task.baseline)
        || evidence.briefDigest!==brief.digest || brief.stale;
    }
    return {...clone(task),diffs};
  }
  state() {
    return {mode:this.options.mode,active:this.active?.id || null,projects:this.store.all('project'),tasks:this.store.all('task').map(t=>({id:t.id,projectId:t.projectId,objective:t.objective,status:t.status,phase:t.phase,owner:t.owner,lastWriter:t.lastWriter,note:t.note,round:t.round,updatedAt:t.updatedAt,scheduledAt:t.scheduledAt})),agents:['claude','codex'].map(a=>this.availability(a)),approvals:this.store.all('approval').filter(x=>x.status==='pending'),version:VERSION};
  }
  async close() { if (this.closed) return;this.closed=true;clearInterval(this.timer);if (this.active) {this.active.controller.abort();await this.active.promise;}this.store.close(); }
}

export async function createWorkflow(options={}) { return new Workflow(options); }
