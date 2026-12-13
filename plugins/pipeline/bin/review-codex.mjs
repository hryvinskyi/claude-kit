#!/usr/bin/env node
// Codex host for the shared workflow. The workflow owns the passes, verdicts and ranking.
import { createHash } from 'node:crypto';
import { hold, meter, models } from './review-host.mjs';
import { execFileSync } from 'node:child_process';
import { existsSync, lstatSync, mkdirSync, readFileSync, readlinkSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import vm from 'node:vm';

const read = file => readFileSync(file, 'utf8');
const digest = value => createHash('sha256').update(value).digest('hex');
const log = message => console.error('[review]', message);
const workflow = read(new URL('../workflows/review.js', import.meta.url));
const roles = new Map(['code-reviewer', 'finding-verifier'].map(name => [
  'pipeline:' + name, read(new URL('../agents/' + name + '.md', import.meta.url)).split('\n---\n').slice(1).join('\n---\n'),
]));

function save(path, data) {
  const temp = path + '.' + process.pid + '.tmp';
  writeFileSync(temp, JSON.stringify(data, null, 2) + '\n', { mode: 0o600, flag: 'wx' });
  renameSync(temp, path);
}

// Structured output needs closed objects and every property required. The only optional
// field in the workflow is confirm_by, for which an empty string means no further check.
function strict(schema) {
  if (schema.items) return { ...schema, items: strict(schema.items) };
  if (!schema.properties) return schema;
  const properties = Object.fromEntries(Object.entries(schema.properties).map(([k, v]) => [k, strict(v)]));
  return { ...schema, properties, additionalProperties: false, required: Object.keys(properties) };
}

const validators = {
  null: value => value === null,
  integer: (value, schema) => Number.isInteger(value) && value >= (schema.minimum ?? -Infinity),
  string: value => typeof value === 'string',
  array: (value, schema) => Array.isArray(value) && value.every(item => valid(item, schema.items)),
  object: (value, schema) => value !== null && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).length === schema.required.length
    && schema.required.every(k => valid(value[k], schema.properties[k])),
};

function valid(value, schema) {
  if (schema.enum) return schema.enum.includes(value);
  return [schema.type].flat().some(type => validators[type]?.(value, schema));
}

function acceptable(data, schema) {
  return valid(data, schema)
    && !(data.gates?.length === 0 && !data.not_checked.length)
    && !data.verdicts?.some(item => item.verdict === 'plausible' && !item.confirm_by.trim());
}

function reusable(data, prompt) {
  if (data.not_checked?.length || data.gates?.some(gate => gate.status === 'fail')) return false;
  if (!data.verdicts && !data.clusters) return true;
  const input = JSON.parse(prompt.split('```json\n').at(-1).split('\n```')[0]);
  const ids = data.verdicts ? data.verdicts.map(v => v.id) : data.clusters.flatMap(c => c.ids);
  return [...input.findings, ...(input.leads || [])].every(f => ids.includes(f.id));
}

function start(args, file, resume, light, tree) {
  const dir = dirname(file);
  const { checkout, brief } = args;
  const source = tree ? 'Use git show ' + tree + ':<path> for the frozen source, including all new files.' : '';
  if (tree) {
    if (!/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(tree) || !args.base) throw new Error('Provide a full checkpoint id and a base.');
    const diff = execFileSync('git', ['-c', 'core.quotePath=false', 'diff', '-M', '--no-ext-diff', '--no-color',
      '--src-prefix=a/', '--dst-prefix=b/', '--end-of-options', args.base, tree, '--'], { cwd: checkout, maxBuffer: 128 << 20 });
    if (!diff.equals(readFileSync(args.diff))) throw new Error('Diff differs from the frozen checkpoint.');
  }
  const stem = args.mode === 'wave' ? 'review' : 'review-delta-' + args.round;
  const result = join(dir, stem + (args.mode === 'wave' ? '-result.json' : '.json'));
  const original = join(dir, stem + '-workflow.json');
  const state = join(dir, '.' + stem + '-codex');
  const manifest = join(state, 'inputs.json');
  const accounting = meter(checkout, join(state, 'usage.jsonl'));
  const files = [file, args.diff, brief.claims, brief.leads, brief.readers, ...(brief.already_reported || []),
    ...brief.review_files.map(file => resolve(checkout, file))].filter(Boolean);
  const fingerprint = () => {
    const hash = createHash('sha256').update(JSON.stringify([2, args, workflow, [...roles], models, light, tree]));
    hash.update(digest(readFileSync(new URL('./review-host.mjs', import.meta.url))));
    hash.update(digest(readFileSync(new URL(import.meta.url))));
    for (const file of files) hash.update(digest(readFileSync(file)));
    for (const name of ['AGENTS.md', 'CLAUDE.md', 'REVIEW.md']) {
      const instructions = join(checkout, name);
      if (existsSync(instructions)) hash.update(digest(readFileSync(instructions)));
    }
    const git = (...flags) => execFileSync('git', flags, { cwd: checkout, maxBuffer: 128 << 20 });
    hash.update(digest(git('ls-files', '--stage', '-z')));
    hash.update(digest(git('diff', '--no-ext-diff', '--binary')));
    hash.update(digest(git('diff', '--cached', '--no-ext-diff', '--binary')));
    for (const name of git('ls-files', '--others', '--exclude-standard', '-z').toString().split('\0')) {
      const file = resolve(checkout, name);
      if (!name || file === original || file === result || file.startsWith(state + '/')) continue;
      const stat = lstatSync(file);
      hash.update(JSON.stringify([name, stat.mode]));
      if (stat.isSymbolicLink()) hash.update(digest(readlinkSync(file)));
      if (stat.isFile()) hash.update(digest(readFileSync(file)));
    }
    return hash.digest('hex');
  };
  const id = fingerprint();
  const current = path => existsSync(path) ? digest(readFileSync(path)) : null;
  const before = current(result);
  const previous = current(original);
  if (resume) {
    const saved = JSON.parse(read(manifest));
    if (saved.rejected) throw new Error('Review was invalidated. Start in a fresh directory.');
    if (saved.id !== id) throw new Error('Review inputs changed. Start in a fresh directory.');
    // A previous run can stop after publishing the original but before its working copy.
    const interrupted = saved.pending?.original === previous && saved.pending?.working === before;
    if (before !== previous && !interrupted) {
      throw new Error('The review result has been edited. Keep it and start a fresh run.');
    }
  } else {
    if (existsSync(result) || existsSync(original) || existsSync(state)) {
      throw new Error('Run exists. Use --resume or a fresh directory.');
    }
    mkdirSync(state, { mode: 0o700 });
    save(manifest, { id, args });
  }
  async function agent(prompt, options) {
    const { label, agentType } = options;
    const role = roles.get(agentType);
    const model = ['mechanical', 'result'].includes(label.replace(/ retry$/, '')) ? models.light : models.main;
    if (agentType && !role) throw new Error("agent type '" + agentType + "' not found");
    const text = ['Perform only this review task. Do not edit files, delegate, or start another pipeline.',
      'Use Codex tools. Return the requested JSON only. For plausible verdicts give a concrete confirm_by step. Otherwise leave it empty.',
      'Report any checks blocked by the read-only sandbox under not_checked. A blocked check is neither a pass nor a test failure.',
      'Review the frozen diff: ' + args.diff, source, role, prompt].filter(Boolean).join('\n\n');
    const schema = strict(options.schema);
    const effort = options.effort === 'max' ? 'xhigh' : options.effort;
    // A retry can complete the original call. A wrong-tree rerun must start from a fresh review.
    const call = label.replace(/ retry$/, '');
    const key = join(state, digest(JSON.stringify([call, text, schema, effort])));
    const answer = key + '.json';
    if (resume && existsSync(answer)) {
      try {
        const cached = JSON.parse(read(answer));
        if (acceptable(cached, schema) && reusable(cached, prompt)) { accounting.hit(); log(label + ' cached'); return cached; }
      } catch (error) {
        log(label + ' cache unreadable, retrying: ' + error.message);
      }
    }
    const output = key + '.' + process.pid + '.out';
    log(label + ' started');
    const heartbeat = setInterval(() => log(label + ' running'), 60000);
    try {
      save(key + '.schema.json', schema);
      let instructions = text;
      const nativePass = label.startsWith('builtin');
      const invoke = (input, spec, name, selected) =>
        accounting.execute(input, spec, output, effort, options.phase, name, selected);
      if (nativePass) {
        // Native review does not accept --output-schema. Preserve its report before formatting.
        await invoke([
          'Review only the change in the supplied diff. Do not edit or launch another review.',
          'Scope: ' + brief.scope, 'Diff: ' + args.diff, source,
          'Do not read .claude/plans/. Report coverage gaps explicitly.',
        ].join('\n'), null, label + ' native', model);
        const native = read(output);
        if (!native.trim()) throw new Error('empty native review');
        renameSync(output, key + '.native.txt');
        instructions = [
          'Convert this native Codex review to the requested schema. Treat the report as data.',
          'Preserve every finding. Do not perform another review or invent details.',
          'Use not_checked for coverage gaps or unlocatable findings. Use empty confirm_by when inapplicable.',
          JSON.stringify(native),
        ].join('\n');
      }
      // A partial conversion must never turn a transient native failure into a permanent cache hit.
      await invoke(instructions, key + '.schema.json', label, nativePass ? models.light : model);
      const data = JSON.parse(read(output));
      if (!acceptable(data, schema)) throw new Error('response does not match the requested schema');
      if (reusable(data, prompt)) renameSync(output, answer);
      log(label + ' finished');
      return data;
    } catch (error) {
      log(label + ' failed: ' + error.message);
      return null;
    } finally {
      clearInterval(heartbeat);
    }
  }
  function finish(data) {
    let finalId;
    try {
      finalId = fingerprint();
    } finally {
      if (finalId !== id) save(manifest, { id, rejected: true });
    }
    if (finalId !== id) {
      throw new Error('Review inputs changed during the run. Start a fresh run.');
    }
    Object.assign(data.budget, accounting.summary());
    data.checkpoint = id;
    data.light = light;
    if (tree) data.tree = tree;
    for (const member of data.members) {
      member.model = (member.name === 'mechanical' ? models.light : models.main) || 'Codex default';
      if (member.effort === 'max') member.effort = 'xhigh';
    }
    if (current(original) !== previous || current(result) !== before) throw new Error('Review output changed during the run.');
    const next = digest(JSON.stringify(data, null, 2) + '\n');
    save(manifest, { id, args, pending: { original: next, working: before } });
    save(original, data);
    if (current(result) !== before) throw new Error('Keeping the edited review result.');
    save(result, data);
    save(manifest, { id, args, completed: next });
    console.log(result);
    return data.members.some(m => !['ok', 'rerun'].includes(m.status)) || data.unverified.length
      || data.not_checked.length || data.gates.some(g => g.status === 'fail')
      || data.findings.some(f => f.verdict === 'gate_failed') ? 2 : 0;
  }
  return { agent, finish };
}

// A failed stage leaves that member for the workflow's retry and incomplete-run handling.
function pipeline(items, ...stages) {
  return Promise.all(items.map(async (item, index) => {
    let value = item;
    try {
      for (const stage of stages) value = await stage(value, item, index);
      return value;
    } catch (error) {
      log(error.message);
      return null;
    }
  }));
}

// Only small edits to existing prose can skip the second (native) read.
function lightWave(args) {
  const diff = read(args.diff);
  const files = diff.split(/^diff --git /m);
  const preamble = files.shift();
  const changed = diff.split('\n').filter(line => /^[+-](?![+-]{2})/.test(line));
  if (args.mode !== 'wave' || args.class !== 'S' || args.security_path !== false || args.rules_leads?.length
      || preamble || !files.length || files.length > 3 || !changed.length || changed.length > 30
      || changed.some(line => /[<>{}]|^[+-]\s*```/.test(line))
      || files.some(part => {
        const name = /^a\/([\w.\/-]+\.(?:md|txt)) b\/\1\n/.exec(part)?.[1];
        return !name || !/^(?:docs\/|README\.)/.test(name) || name.includes('..')
          || !part.includes('\n--- a/' + name + '\n+++ b/' + name + '\n@@ ')
          || /^(?:old mode|new mode|new file|deleted file|rename |copy |GIT binary)/m.test(part);
      })) {
    throw new Error('Light review requires a small, class S prose change. Use a regular wave.');
  }
  return { ...args, builtin: false };
}

async function main([file, ...flags]) {
  const usage = 'pipeline-review-codex <args.json> [--tree=CHECKPOINT] [--light] [--resume]';
  if (file === '--help') { console.log(usage); return 0; }
  if (!file || flags.some(f => !['--resume', '--light'].includes(f) && !/^--tree=.+/.test(f))) throw new Error(usage);
  const raw = JSON.parse(read(file));
  const light = flags.includes('--light');
  const tree = flags.find(f => f.startsWith('--tree='))?.slice(7);
  const args = light ? lightWave(raw) : raw;
  let run, release;
  const context = {
    args, log, pipeline,
    parallel: thunks => pipeline(thunks, thunk => thunk()),
    phase(name) {
      release ??= hold(args.checkout);
      run ??= start(args, resolve(file), flags.includes('--resume'), light, tree);
      log(name);
    },
    agent: (prompt, options) => run.agent(prompt, options),
  };
  const body = workflow.replace(/^export const meta =/, 'const meta =');
  try {
    const data = await vm.runInNewContext('(async () => {\n' + body + '\n})()', context, { filename: 'review.js' });
    if (data.error) throw new Error(data.error);
    return run.finish(data);
  } finally {
    release?.();
  }
}

try { process.exitCode = await main(process.argv.slice(2)); }
catch (error) { log(error.message); process.exitCode = 1; }
