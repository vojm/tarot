import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { RelayError, abortCheck, redact } from './util.mjs';

export function resolveCli(name, override) {
  const candidates = override ? [path.resolve(override)] : (process.env.PATH || '').split(path.delimiter).flatMap(dir => {
    const base = path.join(dir.replace(/^"|"$/g,''), name);
    return process.platform === 'win32' ? [base + '.exe', base + '.cmd'] : [base];
  });
  for (const candidate of candidates) {
    if (!fs.existsSync(candidate) || !fs.statSync(candidate).isFile()) continue;
    if (candidate.toLowerCase().endsWith('.cmd')) {
      // Resolve only the known npm Codex entrypoint; never interpolate agent inputs into a shell.
      const js = path.join(path.dirname(candidate), 'node_modules', '@openai', 'codex', 'bin', 'codex.js');
      if (name === 'codex' && fs.existsSync(js)) return { command: process.execPath, prefix: [js], path: js };
      continue;
    }
    return { command: candidate, prefix: [], path: candidate };
  }
  throw new RelayError(`${name} executable not found. On Windows use the native .exe, or the standard npm Codex installation. No shell fallback is used.`, 'setup');
}
export function subscriptionEnvironment() {
  const names = ['OPENAI_API_KEY','CODEX_API_KEY','CODEX_ACCESS_TOKEN','ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','ANTHROPIC_BASE_URL','OPENAI_BASE_URL','CLAUDE_CODE_USE_BEDROCK','CLAUDE_CODE_USE_VERTEX','CLAUDE_CODE_USE_FOUNDRY'];
  const present = names.filter(k => process.env[k]);
  if (present.length) throw new RelayError('Subscription-only mode refuses API/custom-provider environment settings: ' + present.join(', ') + '. Start Relay from a clean terminal after checking those settings.', 'auth');
  return { ...process.env, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: '1' };
}
export function launch(executable, args, { cwd, env, signal, onLine = () => {} } = {}) {
  abortCheck(signal);
  const child = spawn(executable.command, [...executable.prefix, ...args], {
    cwd, env, stdio: ['pipe','pipe','pipe'], shell: false, windowsHide: true, detached: process.platform !== 'win32'
  });
  let closed = false, stdout = '', stderr = '', lineBuffer = '', bytes = 0, failure = null;
  const stop = () => {
    if (closed || !child.pid) return;
    if (process.platform === 'win32') {
      const killer = spawn(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'taskkill.exe'), ['/PID', String(child.pid), '/T', '/F'], { windowsHide:true, stdio:'ignore', shell:false });
      killer.on('error', () => child.kill());
      killer.on('close', code => { if(code!==0 && !closed)child.kill(); });
    } else { try { process.kill(-child.pid, 'SIGKILL'); } catch { child.kill('SIGKILL'); } }
  };
  const done = new Promise((resolve,reject) => {
    child.on('error', error => {failure=new RelayError(redact(error.message), 'process');});
    child.stdin.on('error', error => {failure=new RelayError('Agent closed its input stream: '+error.code, 'process');stop();});
    child.stdout.on('data', data => {
      bytes += data.length;
      if (bytes > 8_000_000) { stop(); return; }
      const text = data.toString(); stdout += text; lineBuffer += text;
      let end;
      while ((end = lineBuffer.indexOf('\n')) >= 0) {
        const line = lineBuffer.slice(0,end).replace(/\r$/, ''); lineBuffer = lineBuffer.slice(end+1);
        try { onLine(line); } catch (error) { failure=error;stop(); }
      }
    });
    child.stderr.on('data', data => { if (stderr.length < 100_000) stderr += data.toString(); });
    child.on('close', (code, terminationSignal) => {
      closed = true; signal?.removeEventListener('abort', stop);
      if (lineBuffer && !failure) { try { onLine(lineBuffer); } catch (error) { failure=error; } }
      if (signal?.aborted) reject(new RelayError('Agent process stopped before write ownership can transfer.', 'aborted'));
      else if(failure) reject(failure);
      else if (bytes > 8_000_000) reject(new RelayError('Agent output exceeded the 8 MB limit.', 'protocol'));
      else resolve({ code, terminationSignal, stdout, stderr });
    });
  });
  signal?.addEventListener('abort', stop, { once:true });
  // Callers must await done after stop; write ownership is not transferred merely on a kill request.
  return { child, done, stop };
}
export async function capture(executable, args, options = {}) {
  const controller = new AbortController();
  const forward = () => controller.abort();
  options.signal?.addEventListener('abort', forward, { once:true });
  if (options.signal?.aborted) controller.abort();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs || 15_000);
  try {
    const running = launch(executable, args, { ...options, signal:controller.signal });
    running.child.stdin.end(options.input || '');
    return await running.done;
  } finally { clearTimeout(timer); options.signal?.removeEventListener('abort',forward); }
}
