import { createHash, randomUUID } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';

export const VERSION = '0.2.0';
export const id = () => randomUUID();
export const hash = value => createHash('sha256').update(typeof value === 'string' || Buffer.isBuffer(value) ? value : JSON.stringify(value)).digest('hex');
export const clone = value => structuredClone(value);
export const sleep = async (ms, signal) => { try { await delay(ms, undefined, { signal }); } catch(error) { if(signal?.aborted) throw new RelayError('Operation interrupted.', 'aborted'); throw error; } };
export class RelayError extends Error {
  constructor(message, kind = 'error', resetAt = null) { super(message); this.name = 'RelayError'; this.kind = kind; this.resetAt = resetAt; }
}
export const abortCheck = signal => { if (signal?.aborted) throw new RelayError('Operation interrupted at the owner\'s request.', 'aborted'); };
export function redact(value) {
  return String(value).replace(/\b(?:sk|sess)-[A-Za-z0-9_-]{12,}\b/g, '[REDACTED]')
    .replace(/(Bearer\s+)[A-Za-z0-9._~-]+/gi, '$1[REDACTED]')
    .replace(/((?:api[_-]?key|access[_-]?token|refresh[_-]?token|password)\s*[=:]\s*)[^\s,;]+/gi, '$1[REDACTED]');
}
export function limitError(value) {
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  return /\b(usage_limit_exceeded|usageLimitExceeded|rateLimitExceeded|rate_limit_exceeded|rate_limit_error|quota_exceeded)\b/i.test(text)
    || /you(?:'|’)ve hit your (?:usage )?limit|you have reached your (?:usage )?limit/i.test(text);
}
export function decodeReply(value) {
  if (typeof value === 'string') {
    const cleaned = value.trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
    try { value = JSON.parse(cleaned); } catch { throw new RelayError('Agent returned invalid structured output; no changes were applied.', 'protocol'); }
  }
  return value;
}
export function parseReply(value, phase) {
  value = decodeReply(value);
  if (!value || typeof value !== 'object' || Array.isArray(value)
    || typeof value.summary !== 'string' || !Array.isArray(value.changes) || value.changes.length > 12
    || !['complete', 'revise', 'blocked'].includes(value.verdict)
    || !Array.isArray(value.notes) || value.notes.some(x => typeof x !== 'string')) {
    throw new RelayError('Agent response did not match the workflow contract.', 'protocol');
  }
  if (phase !== 'implement' && value.changes.length) throw new RelayError('A reviewer attempted to change files; review rejected.', 'policy');
  for (const change of value.changes) {
    if (!change || !['write', 'delete'].includes(change.op) || typeof change.path !== 'string'
      || typeof change.content !== 'string' || Buffer.byteLength(change.content) > 128_000) {
      throw new RelayError('Agent proposed an invalid or oversized file operation.', 'policy');
    }
    if (change.op === 'delete' && change.content !== '') throw new RelayError('Delete proposals must contain empty content.', 'policy');
  }
  return { summary: value.summary.slice(0, 12_000), changes: value.changes, verdict: value.verdict, notes: value.notes.map(x => x.slice(0, 6000)).slice(0, 20) };
}
export const replySchema = {
  type: 'object', additionalProperties: false,
  properties: {
    summary: { type: 'string' }, verdict: { type: 'string', enum: ['complete', 'revise', 'blocked'] },
    notes: { type: 'array', items: { type: 'string' } },
    changes: { type: 'array', items: { type: 'object', additionalProperties: false,
      properties: { op: { type: 'string', enum: ['write', 'delete'] }, path: { type: 'string' }, content: { type: 'string' } }, required: ['op', 'path', 'content'] } }
  }, required: ['summary', 'verdict', 'notes', 'changes']
};
