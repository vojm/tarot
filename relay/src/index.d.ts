import { EventEmitter } from 'node:events';

export type Agent = 'claude' | 'codex';
export type Phase = 'brief' | 'implement' | 'validate' | 'review' | 'handoff_review';
export type Status = 'queued' | 'running' | 'waiting_approval' | 'waiting_clarification' | 'waiting_quota' | 'paused' | 'pausing' | 'interrupted' | 'ready' | 'review_pending' | 'blocked' | 'cancelled';
export interface FileChange { op:'write'|'delete'; path:string; content:string; }
export interface AgentReply { summary:string; verdict:'complete'|'revise'|'blocked'; notes:string[]; changes:FileChange[]; }
export interface AcceptanceCriterion {
  requirement:string;
  verification:'check'|'inspection'|'uncovered';
  expectedEvidence:string;
  checkNumbers:number[];
}
export interface BriefReply {
  status:'ready'|'needs_input'|'blocked';
  summary:string;
  criteria:AcceptanceCriterion[];
  questions:string[];
}
export interface CriterionAssessment {
  criterionId:string;
  result:'supported'|'failed'|'insufficient';
  evidence:string;
}
export interface AssuranceReviewReply extends AgentReply { assessments:CriterionAssessment[]; }
export interface RecordedBrief extends BriefReply {
  criteria:(AcceptanceCriterion & { id:string })[];
  agent:Agent;
  inputDigest:string;
  digest:string;
  stale?:boolean;
}
export interface DeliveryEvidence {
  revision:string;
  briefDigest:string;
  reviewer:Agent;
  simulated:boolean;
  verdict:AgentReply['verdict'];
  criteria:(CriterionAssessment & { checks:{number:number;exitCode:number|null}[] })[];
  summary:string;
  supported:boolean;
  stale?:boolean;
}
export interface AssuranceState {
  baseRevision:string|null;
  brief:RecordedBrief|null;
  checkedRevision:string|null;
  evidence:DeliveryEvidence|null;
}
export interface CheckResult { command:string[]; exitCode:number; stdout:string; stderr:string; sandbox:string; }
export interface ProjectInput { name:string; directory:string; checks:string[][]; checksConfirmed:boolean; protectedPaths?:string[]; contextFiles?:string[]; }
export interface Project extends ProjectInput { id:string; createdAt:string; files:number; }
export interface TaskSummary { id:string; projectId:string; objective:string; status:Status; phase:Phase; owner:Agent|null; lastWriter:Agent|null; note:string; round:number; scheduledAt:string|null; updatedAt:string; }
export interface RelayEvent { seq:number; time:string; task:string|null; type:string; data:Record<string,unknown>; }
export interface AdapterRunInput { agent:Agent; phase:Exclude<Phase,'validate'>; task:Record<string,unknown>; context:{files:{path:string;content:string}[];omitted:string[];manifest:{path:string;bytes:number}[]}; signal:AbortSignal; onEvent:(type:string,data:Record<string,unknown>)=>void; }
type BriefRunInput = AdapterRunInput & { phase:'brief' };
type StandardRunInput = AdapterRunInput & { phase:Exclude<Phase,'brief'|'validate'> };
export interface Adapters { run(input:AdapterRunInput):Promise<AgentReply|BriefReply|AssuranceReviewReply>; check(input:{cwd:string;command:string[];signal:AbortSignal;onEvent:(type:string,data:Record<string,unknown>)=>void}):Promise<CheckResult>; doctor():Promise<Record<string,unknown>>; }
export interface WorkflowOptions { mode?:'demo'|'native'; dataDir?:string; maxRounds?:number; autoRun?:boolean; tickMs?:number; adapters?:Adapters; demo?:{delayMs?:number}; native?:{cliPaths?:Partial<Record<Agent,string>>;timeoutMs?:number}; }
export interface WorkflowState {mode:'demo'|'native';active:string|null;projects:Project[];tasks:TaskSummary[];agents:{id:Agent;available:boolean;resetAt:number|null;reason:string|null}[];approvals:Record<string,unknown>[];version:string;}
export class Workflow extends EventEmitter {
  constructor(options?:WorkflowOptions);
  registerProject(input:ProjectInput):Project;
  enqueue(input:{projectId:string;objective:string;scheduledAt?:string|null;assurance?:boolean}):TaskSummary;
  state():WorkflowState;
  inspect(taskId:string):TaskSummary & {assurance?:AssuranceState} & Record<string,unknown>;
  message(taskId:string,text:string):void;
  pause(taskId:string,cancel?:boolean):Promise<void>;
  resume(taskId:string):void;
  decide(approvalId:string,accept:boolean):void;
  setAvailable(agent:Agent):void;
  tick():Promise<void>;
  close():Promise<void>;
  on(event:'event',listener:(event:RelayEvent)=>void):this;
}
export function createWorkflow(options?:WorkflowOptions):Promise<Workflow>;
export function startDashboard(workflow:Workflow,options?:{port?:number}):Promise<{url:string;launchUrl:string;token:string;close():Promise<void>}>;
export class DemoAdapters implements Adapters {
  constructor(options?:{delayMs?:number});
  run(input:BriefRunInput):Promise<BriefReply>;
  run(input:StandardRunInput):Promise<AgentReply|AssuranceReviewReply>;
  run(input:AdapterRunInput):ReturnType<Adapters['run']>;
  check(input:Parameters<Adapters['check']>[0]):Promise<CheckResult>;
  doctor():Promise<Record<string,unknown>>;
}
export class NativeAdapters implements Adapters {
  constructor(options:{dataDir:string;cliPaths?:Partial<Record<Agent,string>>;timeoutMs?:number});
  run(input:BriefRunInput):Promise<BriefReply>;
  run(input:StandardRunInput):Promise<AgentReply|AssuranceReviewReply>;
  run(input:AdapterRunInput):ReturnType<Adapters['run']>;
  check(input:Parameters<Adapters['check']>[0]):Promise<CheckResult>;
  doctor():Promise<Record<string,unknown>>;
}
export class RelayError extends Error {constructor(message:string,kind?:string,resetAt?:number|null);kind:string;resetAt:number|null;}
