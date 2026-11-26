import { decodeReply, hash, parseReply, RelayError, replySchema } from './util.mjs';

const briefStatuses = ['ready', 'needs_input', 'blocked'];
const verificationKinds = ['check', 'inspection', 'uncovered'];
const findings = ['supported', 'failed', 'insufficient'];
const text = { type: 'string' };
const objects = properties => ({
  type: 'object', additionalProperties: false, properties, required: Object.keys(properties),
});
const briefSchema = objects({
  status: { type: 'string', enum: briefStatuses },
  summary: text,
  criteria: { type: 'array', items: objects({
    requirement: text, expectedEvidence: text,
    verification: { type: 'string', enum: verificationKinds },
    checkNumbers: { type: 'array', items: { type: 'integer' } },
  }) },
  questions: { type: 'array', items: text },
});
const assessmentSchema = objects({
  ...replySchema.properties,
  assessments: { type: 'array', items: objects({
    criterionId: text, result: { type: 'string', enum: findings }, evidence: text,
  }) },
});

export function workflowSchema(phase, task) {
  if (phase === 'brief') return briefSchema;
  if (phase === 'review' && task.assuranceBrief) return assessmentSchema;
  return replySchema;
}

function requireContract(condition, message) {
  if (!condition) throw new RelayError(message, 'protocol');
}

function nonempty(value, max) {
  return typeof value === 'string' && !!value.trim() && value.length <= max;
}

function parseBrief(value, configuredChecks) {
  const message = 'The Empress returned an invalid brief.';
  requireContract(value && typeof value === 'object' && !Array.isArray(value), message);
  if ('changes' in value) throw new RelayError('The Empress cannot propose file operations.', 'policy');
  requireContract(briefStatuses.includes(value.status) && nonempty(value.summary, 4000)
    && Array.isArray(value.criteria) && value.criteria.length <= 12
    && Array.isArray(value.questions) && value.questions.length <= 5
    && value.questions.every(question => nonempty(question, 1000)), message);
  requireContract(value.status !== 'ready' || !!value.criteria.length && !value.questions.length,
    'A ready brief needs criteria and must resolve its open questions.');
  requireContract(value.status !== 'needs_input' || !!value.questions.length,
    'A clarification request must include a question.');
  const criteria = value.criteria.map(criterion => {
    requireContract(criterion && nonempty(criterion.requirement, 1600) && nonempty(criterion.expectedEvidence, 1600)
      && verificationKinds.includes(criterion.verification) && Array.isArray(criterion.checkNumbers), message);
    const { requirement, verification, expectedEvidence, checkNumbers } = criterion;
    requireContract(checkNumbers.length <= configuredChecks.length
      && checkNumbers.every(number => Number.isInteger(number) && number >= 1 && number <= configuredChecks.length)
      && new Set(checkNumbers).size === checkNumbers.length
      && (verification === 'check' ? checkNumbers.length > 0 : checkNumbers.length === 0),
    'The Empress referenced an invalid, missing, or unconfigured check.');
    return { requirement: requirement.trim(), verification, expectedEvidence: expectedEvidence.trim(), checkNumbers: [...checkNumbers] };
  });
  return { status: value.status, summary: value.summary.trim(), criteria, questions: value.questions.map(q => q.trim()) };
}

export function parseWorkflowReply(raw, phase, task) {
  const value = decodeReply(raw);
  if (phase === 'brief') return parseBrief(value, task.configuredChecks);
  const reply = parseReply(value, phase);
  if (phase !== 'review' || !task.assuranceBrief) return reply;
  const ids = new Set(task.assuranceBrief.criteria.map(criterion => criterion.id));
  requireContract(Array.isArray(value.assessments) && value.assessments.length === ids.size,
    'Judgment must return one assessment per acceptance criterion.');
  const assessments = value.assessments.map(assessment => {
    requireContract(assessment && ids.delete(assessment.criterionId) && findings.includes(assessment.result)
      && nonempty(assessment.evidence, 2000), 'Judgment returned an invalid or duplicate criterion assessment.');
    return { criterionId: assessment.criterionId, result: assessment.result, evidence: assessment.evidence.trim() };
  });
  return { ...reply, assessments };
}

export function guidanceDigest(task) {
  return hash([task.objective, task.messages.map(message => message.text)]);
}

export function recordBrief(task, reply, agent) {
  const criteria = reply.criteria.map((criterion, index) => ({ id: `AC${index + 1}`, ...criterion }));
  const inputDigest = guidanceDigest(task);
  const needsCoverage = criteria.some(criterion => criterion.verification === 'uncovered') || !task.project.checks.length;
  const status = reply.status === 'ready' && needsCoverage ? 'blocked' : reply.status;
  return {
    ...reply, criteria, status, agent, inputDigest,
    digest: hash([inputDigest, task.assurance.baseRevision, task.project.checks, criteria]),
  };
}

export function recordEvidence(task, reply, reviewer, revision, simulated) {
  const brief = task.assurance.brief;
  const byCriterion = new Map(reply.assessments.map(assessment => [assessment.criterionId, assessment]));
  const criteria = brief.criteria.map(criterion => {
    const assessment = byCriterion.get(criterion.id);
    const checks = criterion.checkNumbers.map(number => ({
      number, exitCode: task.checks[number - 1]?.exitCode ?? null,
    }));
    const missingChecks = checks.some(check => check.exitCode !== 0);
    return {
      ...assessment, checks,
      result: missingChecks ? 'insufficient' : assessment.result,
      evidence: missingChecks ? 'A mapped check lacks a successful result on this revision.' : assessment.evidence,
    };
  });
  return {
    revision, briefDigest: brief.digest, reviewer, simulated, verdict: reply.verdict, criteria,
    summary: reply.summary, supported: criteria.every(criterion => criterion.result === 'supported'),
  };
}
