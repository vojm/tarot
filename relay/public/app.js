const $=s=>document.querySelector(s);
function el(tag,attrs={},...children){const n=document.createElement(tag);for(const[k,v]of Object.entries(attrs)){if(k==='class')n.className=v;else if(k.startsWith('on'))n.addEventListener(k.slice(2),v);else if(v!==false&&v!=null)n.setAttribute(k,v);}for(const child of children.flat(Infinity)){if(child!=null)n.append(child instanceof Node?child:document.createTextNode(String(child)));}return n;}
let state=null,selected=null,currentView='workspace',lastEvent=0,eventCache=[],busy=false,lastDetail='';
const drafts=new Map();
const nice=s=>String(s||'').replaceAll('_',' ');
const when=v=>new Date(v).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});
function toast(message){$('#toast').textContent=message;$('#toast').classList.remove('hidden');}
async function api(route,data){const response=await fetch('/api/'+route,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const value=await response.json();if(response.status===401){showLogin();throw new Error(value.error);}if(!response.ok)throw new Error(value.error||'Request failed');return value;}
async function action(route,data){try{await api(route,data);$('#toast').classList.add('hidden');await refresh();}catch(e){toast(e.message);}}
function showLogin(){$('#auth').classList.remove('hidden');$('#shell').classList.add('hidden');}
function showShell(){$('#auth').classList.add('hidden');$('#shell').classList.remove('hidden');}
async function login(token){await api('session',{token});history.replaceState(null,'',location.pathname);showShell();await refresh();}
$('#login').addEventListener('submit',async e=>{e.preventDefault();try{await login($('#token').value);}catch(e){$('#login-error').textContent=e.message;}});
function view(name){currentView=name;for(const n of document.querySelectorAll('.view'))n.classList.toggle('hidden',n.id!==name+'-view');for(const n of document.querySelectorAll('.nav'))n.classList.toggle('active',n.dataset.view===name);$('#view-label').textContent=name.toUpperCase();const titles={workspace:['Let the work move forward.','Claude builds. Codex checks. You decide what matters.'],approvals:['A decision, with all the context.','Protected changes wait here. Nothing is approved by silence.'],activity:['Every step leaves a trail.','Inspect commands, check results, decisions, and handoffs.'],setup:['A small, dependable setup.','Register trusted projects and verify your native agent clients.']};$('#page-title').textContent=titles[name][0];$('#page-subtitle').textContent=titles[name][1];}
for(const n of document.querySelectorAll('.nav'))n.addEventListener('click',()=>view(n.dataset.view));
$('#new-task').addEventListener('click',()=>{if(!state?.projects.length){view('setup');toast('Register a project first.');return;}$('#task-dialog').showModal();});
$('#close-dialog').addEventListener('click',()=>$('#task-dialog').close());
$('#task-form').addEventListener('submit',async event=>{
  event.preventDefault();
  const form=event.currentTarget;
  const data=new FormData(form);
  try {
    const scheduled=data.get('scheduledAt');
    const task=await api('tasks',{
      projectId:data.get('projectId'), objective:data.get('objective'),
      assurance:data.get('assurance')==='on',
      scheduledAt:scheduled ? new Date(scheduled).toISOString() : null,
    });
    selected=task.id;
    lastDetail='';
    $('#task-dialog').close();
    form.reset();
    view('workspace');
    await refresh();
  } catch(error) { toast(error.message); }
});
$('#project-form').addEventListener('submit',async e=>{e.preventDefault();const data=new FormData(e.currentTarget);try{await api('projects',{name:data.get('name'),directory:data.get('directory'),checks:JSON.parse(data.get('checks')||'[]'),checksConfirmed:data.get('confirm')==='on',protectedPaths:String(data.get('protected')).split(',').map(v=>v.trim()).filter(Boolean)});e.currentTarget.reset();await refresh();toast('Project registered. New tasks use isolated copies.');}catch(e){toast(e.message);}});
$('#doctor').addEventListener('click',async()=>{const b=$('#doctor');b.disabled=true;$('#doctor-result').textContent='Checking native clients…';try{$('#doctor-result').textContent=JSON.stringify(await api('doctor',{}),null,2);}catch(e){$('#doctor-result').textContent=e.message;}finally{b.disabled=false;}});
function renderAgents(){const container=$('#agents');container.replaceChildren();for(const a of state.agents){const task=state.tasks.find(t=>t.id===state.active),active=task?.owner===a.id;const role=a.id==='claude'?'PREFERRED IMPLEMENTER':'VALIDATION · REVIEW · BACKUP';const status=active?nice(task.phase):a.available?(state.mode==='demo'?'Ready when needed':a.checkedAt?'Last call succeeded':'Eligible · not probed'):a.resetAt?'Reset '+when(a.resetAt):'Waiting for allowance';container.append(el('article',{class:'agent-card'},el('div',{class:'agent-icon '+(a.id==='codex'?'codex':'')},a.id==='claude'?'✳':'⌘'),el('div',{},el('div',{class:'agent-name'},a.id==='claude'?'Claude':'Codex'),el('div',{class:'agent-role'},role)),el('div',{class:'agent-state '+(!a.available?'waiting':'')},status,!a.available?el('button',{class:'retry',onclick:()=>action('agents/retry',{agent:a.id})},'Request retry'):null)));}}
function renderTasks(){const list=$('#tasks');list.replaceChildren();$('#task-count').textContent=state.tasks.length;if(!state.tasks.length)list.append(el('div',{class:'empty'},'Your queue is clear.',el('p',{},'Add one focused task to get started.')));for(const t of [...state.tasks].reverse()){const project=state.projects.find(p=>p.id===t.projectId);list.append(el('button',{class:'task-row '+(selected===t.id?'selected':''),onclick:()=>{selected=t.id;lastDetail='';refresh();}},el('div',{class:'task-title'},t.objective),el('div',{class:'task-meta'},el('span',{},project?.name||'Project'),el('span',{class:'pill '+t.status},nice(t.status)))));}}
function renderProjects(){const root=$('#projects'),select=$('#project-select');root.replaceChildren();const current=select.value;select.replaceChildren();for(const p of state.projects){root.append(el('div',{class:'project-item'},p.name,el('small',{},p.directory),el('small',{},p.checks.length+' configured check(s) · '+p.files+' source files')));select.append(el('option',{value:p.id},p.name));}if([...select.options].some(o=>o.value===current))select.value=current;if(!state.projects.length)root.append(el('p',{class:'muted'},'Register an existing small project below.'));}
function changeView(c){return el('details',{},el('summary',{},c.op+' · '+c.path+(c.reason?' · approval required':'')),c.reason?el('p',{class:'warning'},c.reason):null,el('div',{class:'diff-grid'},el('div',{},el('span',{class:'mini-label'},'BEFORE'),el('pre',{class:'diff-before'},c.before??'(new file)')),el('div',{},el('span',{class:'mini-label'},'AFTER'),el('pre',{class:'diff-after'},c.op==='delete'?'(deleted)':c.content??c.after??'(deleted)'))));}
function renderApprovals(){const root=$('#approvals');root.replaceChildren();$('#approval-count').textContent=state.approvals.length;if(!state.approvals.length)root.append(el('div',{class:'empty'},'No decisions waiting.',el('p',{},'Routine source changes can continue inside isolated copies.')));for(const a of state.approvals){root.append(el('article',{class:'approval-card'},el('h3',{},a.summary),el('p',{},'Applies only to the isolated task copy. Approval expires '+new Date(a.expiresAt).toLocaleString()+'.'),el('p',{class:'mono'},'Action '+a.digest.slice(0,16)+' · '+a.changes.length+' file(s)'),...a.changes.map(changeView),el('div',{class:'actions'},el('button',{onclick:()=>action('approvals/decide',{id:a.id,accept:true})},'Approve these changes once'),el('button',{class:'secondary',onclick:()=>action('approvals/decide',{id:a.id,accept:false})},'Reject'))));}}
function renderEvents(){const root=$('#events');root.replaceChildren();if(!eventCache.length){root.append(el('div',{class:'empty'},'Activity will appear here.'));return;}for(const event of [...eventCache].reverse().slice(0,120)){root.append(el('article',{class:'event'},el('time',{},when(event.time)),el('b',{},event.type),el('details',{},el('summary',{},event.data.summary||event.data.message||event.data.agent||event.task?.slice(0,8)||'Details'),el('pre',{},JSON.stringify(event.data,null,2)))));}}
function renderAssurance(task) {
  const { brief, evidence }=task.assurance || {};
  if (!brief) return null;
  const heading=el('div',{class:'mini-label'},'THE EMPRESS · DELIVERY ASSURANCE');
  const section=el('section',{class:'assurance'},heading,el('p',{},brief.summary));
  if (brief.stale) section.append(el('p',{class:'warning'},'Previous brief. New guidance is pending.'));
  if (brief.questions.length) {
    section.append(el('h3',{},'Questions for you'),el('ul',{},...brief.questions.map(question=>el('li',{},question))));
  }
  if (evidence) {
    const prefix=evidence.simulated ? 'Simulated evidence' : 'Judgment’s evidence';
    const status=evidence.stale ? ' · stale' : evidence.supported ? ' · all criteria supported' : ' · gaps remain';
    section.append(el('p',{class:'mono'},prefix+status+' · revision '+evidence.revision.slice(0,12)));
    section.append(el('p',{},evidence.summary));
  }
  const assessments=new Map((evidence?.criteria || []).map(item=>[item.criterionId,item]));
  if (brief.criteria.length) {
    const items=brief.criteria.map(criterion=>{
      const assessment=assessments.get(criterion.id);
      const mapping=criterion.checkNumbers.length ? 'Check '+criterion.checkNumbers.join(', ') : nice(criterion.verification);
      const result=assessment ? nice(assessment.result) : mapping;
      const level=result==='supported'&&!evidence?.stale ? 'ready'
        : ['uncovered','failed','insufficient'].includes(result) ? 'blocked' : '';
      return el('li',{},
        el('div',{class:'criterion-title'},
          el('strong',{},criterion.id+' · '+criterion.requirement),
          el('span',{class:'pill '+level},result)),
        el('p',{class:'muted'},mapping+' · '+criterion.expectedEvidence),
        assessment ? el('p',{},assessment.evidence) : null);
    });
    section.append(el('ul',{class:'criteria'},...items));
  }
  return section;
}
async function renderDetail(){
  if(!selected)return;
  const task=await api('tasks/'+selected);
  const signature=JSON.stringify([task.updatedAt,task.status,task.reviews.length,task.checks.length,task.assurance?.evidence?.stale]);
  if(signature===lastDetail)return;
  lastDetail=signature;
  const root=$('#detail');
  root.className='';
  const stopped=['ready','cancelled'].includes(task.status);
  const waitingForInput=task.status==='waiting_clarification';
  const canPause=!stopped&&!['paused','interrupted','blocked','waiting_approval','waiting_quota','waiting_clarification','review_pending'].includes(task.status);
  const canResume=['paused','interrupted','blocked'].includes(task.status)
    && (task.assurance?.brief?.status!=='needs_input' || task.assurance.brief.stale);
  const content=el('div',{class:'detail-body'},
    el('p',{class:'detail-note'},task.note),
    el('div',{class:'mono'},task.workspace||'Workspace will be created when this task starts.'),
    el('div',{class:'actions'},
      canPause ? el('button',{class:'secondary',onclick:()=>action('tasks/pause',{id:task.id})},'Pause') : null,
      canResume ? el('button',{onclick:()=>action('tasks/resume',{id:task.id})},'Resume') : null,
      !stopped&&task.status!=='blocked' ? el('button',{class:'secondary',onclick:()=>action('tasks/cancel',{id:task.id})},'Cancel') : null,
      task.status==='waiting_approval' ? el('button',{onclick:()=>view('approvals')},'Inspect approval') : null));
  const assurance=renderAssurance(task);
  if(assurance)content.append(assurance);
  content.append(el('div',{class:'mini-label'},'CHECKPOINTS'));const timeline=el('ul',{class:'timeline'});for(const c of task.checkpoints)timeline.append(el('li',{},el('b',{},c.agent+' · round '+c.round),el('p',{},c.summary),el('span',{class:'mono'},c.treeHash.slice(0,12))));if(!task.checkpoints.length)timeline.append(el('li',{},'No checkpoint yet.'));content.append(timeline);
  if(task.checks.length){content.append(el('div',{class:'mini-label'},'CHECK EVIDENCE'));for(const [index,c] of task.checks.entries())content.append(el('div',{class:'check-result '+(c.exitCode!==0?'failed':'')},el('strong',{},'Check '+(index+1)+' · Exit '+c.exitCode+' · '+c.command.join(' ')),el('p',{class:'muted'},c.sandbox),el('details',{},el('summary',{},'Output'),el('pre',{},c.stdout+c.stderr))));}
  if(task.reviews.length){content.append(el('div',{class:'mini-label'},'SECOND OPINION'));for(const r of task.reviews)content.append(el('details',{},el('summary',{},r.agent+' · '+r.verdict),el('p',{},r.summary),el('ul',{},...r.notes.map(n=>el('li',{},n)))));}
  if(task.diffs.length){content.append(el('div',{class:'mini-label'},'CHANGES FROM ORIGINAL SNAPSHOT'));for(const d of task.diffs)content.append(changeView({...d,op:d.after===null?'delete':'write',content:d.after}));}
  if (!stopped) {
    const field=el('input',{
      name:'message', required:true, 'aria-label':waitingForInput ? 'Answer to The Empress' : 'Task guidance',
      placeholder:waitingForInput ? 'Answer the open questions…' : 'Send guidance for the next checkpoint…',
    });
    const submit=el('button',{type:'submit'},waitingForInput ? 'Answer and resume' : 'Send');
    field.value=drafts.get(task.id)||'';
    field.addEventListener('input',()=>drafts.set(task.id,field.value));
    const form=el('form',{class:'message-form',onsubmit:async event=>{
      event.preventDefault();
      const text=field.value.trim();
      if (!text) return;
      submit.disabled=true;
      try {
        await api('tasks/message',{id:task.id,text});
        drafts.delete(task.id);
        field.value='';
        $('#toast').classList.add('hidden');
        await refresh();
      } catch(error) { toast(error.message); }
      finally { submit.disabled=false; }
    }},field,submit);
    const hint=waitingForInput ? 'Relay re-queues this task with your answer.'
      : 'Messages are delivered at the next checkpoint. New instructions invalidate pending change approvals.';
    content.append(form,el('p',{class:'hint'},hint));
  }
  if(task.messages.length)content.append(el('details',{},el('summary',{},'Your instructions · '+task.messages.length),...task.messages.map(m=>el('p',{},m.text))));
  const stale=task.status==='ready'&&task.assurance?.evidence?.stale;
  root.replaceChildren(el('div',{class:'detail-header'},el('div',{class:'eyebrow'},'TASK / '+task.id.slice(0,8)),el('h2',{},task.objective),el('span',{class:'pill '+(stale?'blocked':task.status)},stale?'evidence stale':nice(task.status))),content);
}
async function refresh(){
  if (busy) return;
  busy=true;
  try {
    state=await api('state');
    showShell();
    $('#version').textContent='Prototype v'+state.version;
    $('#mode').textContent=state.mode==='demo'?'DEMO · NO MODEL CALLS':'NATIVE · LOCAL';
    $('#banner').textContent=state.mode==='demo'
      ? 'Demo mode: agent replies, quota limits, and check results are simulated. No subscriptions or commands are used.'
      : 'Native prototype: trusted, small text projects only. Changes stay in isolated copies; verify Windows adapters before unattended use.';
    $('#demo-hint').classList.toggle('hidden',state.mode!=='demo');
    $('#connection').textContent='Local runtime connected';
    renderAgents();
    renderTasks();
    renderProjects();
    renderApprovals();
    const events=await api('events?after='+lastEvent);
    if (events.length) {
      lastEvent=events.at(-1).seq;
      eventCache.push(...events);
      eventCache=eventCache.slice(-500);
      renderEvents();
    }
    await renderDetail();
  } catch(error) {
    $('#connection').textContent='Local runtime unavailable';
    if (!$('#shell').classList.contains('hidden')) toast(error.message);
  } finally { busy=false; }
}
const token=new URLSearchParams(location.hash.slice(1)).get('token');if(token){try{await login(token);}catch(e){showLogin();$('#login-error').textContent=e.message;}}else{try{state=await api('state');showShell();await refresh();}catch{showLogin();}}
setInterval(()=>{if(!$('#shell').classList.contains('hidden'))refresh();},1200);
