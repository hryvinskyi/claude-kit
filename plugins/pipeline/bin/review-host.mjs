// Process accounting for the Codex host. Never persist commands, prompts or event bodies.
import { execFileSync, spawn } from 'node:child_process';
import { appendFileSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';
import { randomUUID } from 'node:crypto';

export function hold(checkout) {
  const name = execFileSync('git', ['rev-parse', '--git-path', 'pipeline-review.lock'], { cwd: checkout, encoding: 'utf8' }).trimEnd();
  const path = resolve(checkout, name);
  const marker = JSON.stringify({ pid: process.pid, id: randomUUID() });
  try {
    writeFileSync(path, marker, { mode: 0o600, flag: 'wx' });
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
    const owner = JSON.parse(readFileSync(path, 'utf8'));
    if (!Number.isSafeInteger(owner.pid) || owner.pid <= 0) throw new Error('Invalid review lock: ' + path);
    try {
      process.kill(owner.pid, 0);
      throw new Error('Review in progress in this checkout, pid ' + owner.pid);
    } catch (e) {
      if (e.code !== 'ESRCH') throw e;
      unlinkSync(path);
      writeFileSync(path, marker, { mode: 0o600, flag: 'wx' });
    }
  }
  return () => {
    if (readFileSync(path, 'utf8') === marker) unlinkSync(path);
  };
}

export const models = {
  main: process.env.PIPELINE_CODEX_MODEL || 'gpt-6.3-astra',
  routine: process.env.PIPELINE_CODEX_MODEL || 'gpt-6.2-sol',
  light: process.env.PIPELINE_CODEX_LIGHT_MODEL || process.env.PIPELINE_CODEX_MODEL || 'gpt-6.1-terra',
};

export function reviewRoute(label, options, size) {
  const name = label.split(' ')[0];
  const effort = options.effort === 'max' ? 'xhigh' : options.effort;
  if (name === 'mechanical' || name === 'result') return { model: models.light, effort: 'medium' };
  if (name === 'verify') {
    // The shared workflow selects its strong tier for L and critical batches.
    return { model: models.routine, effort: options.model === 'opus' ? 'xhigh' : 'medium' };
  }
  if (name === 'lens-b' || name.startsWith('delta-')) {
    return { model: models.routine, effort: name === 'lens-b' && size === 'S' ? 'high' : 'xhigh' };
  }
  return { model: models.main, effort };
}

export function meter(checkout, path) {
  const calls = [];
  const run = randomUUID();
  const started = Date.now();
  let hits = 0;
  const limit = Number(process.env.PIPELINE_CODEX_MAX_CALLS ?? Infinity);
  if (limit !== Infinity && (!Number.isSafeInteger(limit) || limit < 1)) throw new Error('Invalid PIPELINE_CODEX_MAX_CALLS');

  async function execute(prompt, schema, output, effort, phase, label, model) {
    if (calls.length >= limit) throw new Error('CLI call budget exhausted. Review incomplete.');
    const record = { run, phase, label, model: model || null, effort, started_ms: Date.now(), usage: [] };
    calls.push(record);
    const mode = schema ? ['--output-schema', schema] : ['review'];
    const child = spawn('codex', ['exec', '--ephemeral', '--json', '--sandbox', 'read-only',
      ...(model ? ['--model', model] : []), '-c', 'model_reasoning_effort=' + JSON.stringify(effort),
      '-o', output, ...mode, '-'], { cwd: checkout, stdio: ['pipe', 'pipe', 'pipe'], timeout: 900000 });
    let tail = '';
    const stream = createInterface({ input: child.stdout });
    stream.on('line', line => {
      if (!line.includes('turn.completed')) return;
      let event;
      try { event = JSON.parse(line); } catch { return; }
      if (event.type !== 'turn.completed' || !event.usage) return;
      const { input_tokens, cached_input_tokens = 0, output_tokens } = event.usage;
      if ([input_tokens, cached_input_tokens, output_tokens].every(n => Number.isSafeInteger(n) && n >= 0)
          && cached_input_tokens <= input_tokens) {
        record.usage.push({ input_tokens, cached_input_tokens, output_tokens });
      }
    });
    try {
      await new Promise((ok, fail) => {
        child.stderr.on('data', data => { tail = (tail + data).slice(-600); });
        child.on('error', fail);
        child.stdin.on('error', error => { if (error.code !== 'EPIPE') fail(error); });
        child.stdin.end(prompt);
        child.on('close', (code, signal) => {
          if (code === 0) ok();
          else fail(new Error('codex exec ' + (signal || code) + ': ' + tail.trim()));
        });
      });
      record.ok = true;
    } finally {
      record.elapsed_ms = Date.now() - record.started_ms;
      appendFileSync(path, JSON.stringify(record) + '\n', { mode: 0o600 });
    }
  }

  return {
    execute,
    hit() { hits++; },
    summary() {
      const tokens = calls.flatMap(c => c.usage).reduce((sum, u) => sum + u.input_tokens + u.output_tokens, 0);
      return { cli_calls: calls.length, cache_hits: hits, tokens, missing_usage: calls.filter(c => !c.usage.length).length,
        elapsed_ms: Date.now() - started, run };
    },
  };
}
