import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { createWorkflow, DemoAdapters, startDashboard } from '../src/index.mjs';
import { fixture, waitFor } from './helpers.mjs';

function enqueue(fixture, objective, input = {}) {
  return fixture.workflow.enqueue({ projectId: fixture.registered.id, objective, assurance: true, ...input });
}

function settled(workflow, id, status) {
  return waitFor(() => !workflow.active && workflow.task(id).status === status && workflow.inspect(id));
}

test('authenticated dashboard API holds a question, continues other work, and resumes with the owner answer', async () => {
  const f = await fixture();
  const server = await startDashboard(f.workflow, { port: 0 });
  const headers = { 'X-Relay-Token': server.token, 'Content-Type': 'application/json' };
  const post = (route, body) => fetch(server.url + '/api/' + route, { method: 'POST', headers, body: JSON.stringify(body) });
  try {
    const added = await post('tasks', { projectId: f.registered.id, objective: 'Greeting [question]', assurance: true });
    assert.equal(added.status, 201);
    const { id } = await added.json();
    const waiting = await settled(f.workflow, id, 'waiting_clarification');
    assert.equal(waiting.diffs.length, 0);
    assert.equal(waiting.checks.length, 0);
    assert.match(waiting.assurance.brief.questions[0], /greeting/);
    assert.equal((await post('tasks/resume', { id })).status, 400);

    const unrelated = enqueue(f, 'A routine edit', { assurance: false });
    const routine = await settled(f.workflow, unrelated.id, 'ready');
    assert.equal(routine.assurance, undefined);
    assert.equal(f.workflow.task(id).status, 'waiting_clarification');

    assert.equal((await post('tasks/message', { id, text: 'Use Hello from Agent Relay.' })).status, 200);
    await settled(f.workflow, id, 'ready');
    const result = await fetch(server.url + '/api/tasks/' + id, { headers }).then(response => response.json());
    assert.equal(result.assurance.brief.status, 'ready');
    assert.equal(result.assurance.evidence.reviewer, 'codex');
    assert.equal(result.assurance.evidence.simulated, true);
    assert.equal(result.assurance.evidence.revision, result.treeHash);
    assert.equal(result.assurance.evidence.briefDigest, result.assurance.brief.digest);
    assert.deepEqual(result.assurance.evidence.criteria[0].checks, [{ number: 1, exitCode: 0 }]);
    assert.match(fs.readFileSync(path.join(f.project, 'hello.mjs'), 'utf8'), /"Hello";/);
  } finally {
    await server.close();
    await f.cleanup();
  }
});

test('uncovered requirements and projects without registered checks stop before editing', async () => {
  const f = await fixture();
  try {
    const uncovered = enqueue(f, 'Greeting [coverage-gap]');
    const checkless = f.workflow.registerProject({ name: 'No checks', directory: f.project, checks: [] });
    const noChecks = enqueue(f, 'Improve greeting', { projectId: checkless.id });
    for (const { id } of [uncovered, noChecks]) {
      const result = await settled(f.workflow, id, 'blocked');
      assert.equal(result.assurance.brief.criteria[0].verification, 'uncovered');
      assert.equal(result.assurance.evidence, null);
      assert.deepEqual(result.diffs, []);
      assert.equal(result.round, 0);
    }
  } finally { await f.cleanup(); }
});

test('the briefing role cannot add commands or file operations', async () => {
  class InvalidBrief extends DemoAdapters {
    async run(input) {
      const reply = await super.run(input);
      if (input.phase === 'brief' && input.task.objective === 'Unknown command') reply.criteria[0].checkNumbers = [2];
      if (input.phase === 'brief' && input.task.objective === 'Write proposal') reply.changes = [{ op: 'delete', path: 'hello.mjs', content: '' }];
      return reply;
    }
  }
  const f = await fixture({ adapters: new InvalidBrief({ delayMs: 1 }) });
  try {
    for (const [objective, match] of [['Unknown command', /unconfigured check/], ['Write proposal', /cannot propose file operations/]]) {
      const task = enqueue(f, objective);
      const result = await settled(f.workflow, task.id, 'blocked');
      assert.match(result.note, match);
      assert.deepEqual(result.diffs, []);
    }
  } finally { await f.cleanup(); }
});

test('a passing check and positive verdict cannot cover an unsupported acceptance criterion', async () => {
  const f = await fixture();
  try {
    const task = enqueue(f, 'Greeting [review-gap]');
    const result = await settled(f.workflow, task.id, 'blocked');
    assert.equal(result.checks[0].exitCode, 0);
    assert.equal(result.assurance.evidence.verdict, 'complete');
    assert.equal(result.assurance.evidence.supported, false);
    assert.equal(result.assurance.evidence.criteria[0].result, 'insufficient');
  } finally { await f.cleanup(); }
});

test('Judgment cannot skip an acceptance criterion in a positive review', async () => {
  class OmittedCriterion extends DemoAdapters {
    async run(input) {
      const reply = await super.run(input);
      if (input.phase === 'review') reply.assessments = [];
      return reply;
    }
  }
  const f = await fixture({ adapters: new OmittedCriterion({ delayMs: 1 }) });
  try {
    const task = enqueue(f, 'Improve greeting');
    const result = await settled(f.workflow, task.id, 'blocked');
    assert.match(result.note, /one assessment per acceptance criterion/);
    assert.equal(result.assurance.evidence, null);
  } finally { await f.cleanup(); }
});

test('repairs keep the brief frozen and a mismatched candidate invalidates the final evidence', async () => {
  const briefs = [];
  class OneRepair extends DemoAdapters {
    async run(input) {
      const reply = await super.run(input);
      if (input.phase === 'implement') briefs.push(input.task.assuranceBrief.digest);
      if (input.phase === 'review' && input.task.round === 1) reply.assessments[0].result = 'failed';
      return reply;
    }
  }
  const f = await fixture({ adapters: new OneRepair({ delayMs: 1 }) });
  try {
    const task = enqueue(f, 'Improve greeting');
    const result = await settled(f.workflow, task.id, 'ready');
    assert.deepEqual(briefs, [result.assurance.brief.digest, result.assurance.brief.digest]);
    assert.equal(result.round, 2);
    assert.equal(result.assurance.evidence.stale, false);
    fs.writeFileSync(path.join(result.workspace, 'hello.mjs'), 'export const greeting = "Changed";\n');
    assert.equal(f.workflow.inspect(task.id).assurance.evidence.stale, true);
  } finally { await f.cleanup(); }
});

test('owner guidance expires protected proposals and forces a new brief', async () => {
  const f = await fixture();
  try {
    const task = enqueue(f, 'Improve greeting [approval]');
    const first = await settled(f.workflow, task.id, 'waiting_approval');
    assert.deepEqual(first.diffs, []);
    const approval = f.workflow.state().approvals[0];
    f.workflow.message(task.id, 'Preserve the exported function signature.');
    assert.throws(() => f.workflow.decide(approval.id, true), /no longer pending/);
    assert.equal(f.workflow.inspect(task.id).assurance.brief.stale, true);
    f.workflow.resume(task.id);
    const second = await settled(f.workflow, task.id, 'waiting_approval');
    assert.notEqual(second.assurance.brief.digest, first.assurance.brief.digest);
    f.workflow.decide(f.workflow.state().approvals[0].id, true);
    const result = await settled(f.workflow, task.id, 'ready');
    assert.equal(result.assurance.evidence.supported, true);
    assert.ok(result.diffs.some(diff => diff.path.startsWith('test/')));
  } finally { await f.cleanup(); }
});

test('an Empress task resumes after a quota takeover with a different reviewer', async () => {
  const f = await fixture();
  try {
    const task = enqueue(f, 'Improve greeting [quota]');
    const held = await settled(f.workflow, task.id, 'review_pending');
    assert.equal(held.lastWriter, 'codex');
    assert.equal(held.assurance.evidence, null);
    f.workflow.setAvailable('claude');
    const result = await settled(f.workflow, task.id, 'ready');
    assert.equal(result.assurance.evidence.reviewer, 'claude');
    assert.equal(result.assurance.evidence.briefDigest, held.assurance.brief.digest);
  } finally { await f.cleanup(); }
});

test('an unanswered question survives restart and resumes with guidance', async () => {
  const f = await fixture();
  let reopened;
  try {
    const task = enqueue(f, 'Greeting [question]');
    await settled(f.workflow, task.id, 'waiting_clarification');
    await f.workflow.close();
    reopened = await createWorkflow({
      dataDir: path.join(f.root, 'state'),
      adapters: new DemoAdapters({ delayMs: 1 }),
    });
    assert.equal(reopened.task(task.id).status, 'waiting_clarification');
    assert.throws(() => reopened.resume(task.id), /answer the open clarification/);
    reopened.message(task.id, 'Use the sample greeting.');
    assert.equal((await settled(reopened, task.id, 'ready')).assurance.evidence.supported, true);
  } finally {
    await reopened?.close();
    await f.cleanup();
  }
});
