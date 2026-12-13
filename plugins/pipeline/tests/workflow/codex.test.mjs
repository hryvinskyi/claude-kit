import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync, rmSync, existsSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const runner = fileURLToPath(new URL('../../bin/review-codex.mjs', import.meta.url));

// A stand-in for the CLI only. The real workflow chooses the roles, verifies and groups.
function fakeCodex() {
  const fs = require('node:fs');
  const get = flag => process.argv[process.argv.indexOf(flag) + 1];
  const prompt = fs.readFileSync(0, 'utf8');
  if (process.argv.includes('--json')) {
    console.log(JSON.stringify({ type: 'turn.completed', usage: { input_tokens: 100, cached_input_tokens: 80, output_tokens: 4 } }));
  }
  if (process.env.EXPECT_MODEL && get('--model') !== process.env.EXPECT_MODEL) process.exit(9);
  if (process.env.EXPECT_HOLD && !fs.existsSync('.git/pipeline-review.lock')) process.exit(10);
  if (process.argv.includes('review')) {
    if (process.argv.includes('--output-schema') || !prompt.includes('diff')) process.exit(6);
    fs.appendFileSync(process.env.CALLS, 'native\n');
    fs.writeFileSync(get('-o'), process.env.WRONG && fs.readFileSync(process.env.CALLS, 'utf8').split('native').length === 2
      ? 'Native wrong tree' : process.env.PARTIAL ? 'Could not load diff' : 'Native review found no issues.');
    process.exit(0);
  }
  const schema = JSON.parse(fs.readFileSync(get('--output-schema')));
  function check(node) {
    if (node.properties) {
      if (node.additionalProperties !== false || node.required.length !== Object.keys(node.properties).length) process.exit(2);
      Object.values(node.properties).forEach(check);
    }
    if (node.items) check(node.items);
  }
  check(schema);
  if (!process.argv.includes('--ephemeral') || get('--sandbox') !== 'read-only') process.exit(3);
  const role = Object.keys(schema.properties)[0];
  fs.appendFileSync(process.env.CALLS, role + '\n');
  if (process.env.FAIL === role) process.exit(4);
  if (process.env.ONCE === role && fs.readFileSync(process.env.CALLS, 'utf8').split('\n').filter(r => r === role).length === 1) {
    process.exit(4);
  }
  const finding = { file: 'a.js', line: 1, defect: 'wrong sum', rule: 'sum', severity: 'Important',
    confidence: 'confirmed', failure_scenario: 'adds one twice', fix: 'remove extra increment', confirm_by: '' };
  let output;
  if (role === 'findings' && !schema.properties.cleared) {
    if (prompt.includes('Native wrong tree')) {
      fs.writeFileSync(get('-o'), JSON.stringify({ findings: [{ ...finding, file: 'missing.js' }], not_checked: [] }));
      return;
    }
    if (prompt.includes('Could not load diff')) {
      fs.writeFileSync(get('-o'), JSON.stringify({ findings: [], not_checked: ['No diff'] }));
      return;
    }
    if (!prompt.includes('Native review found no issues.')) process.exit(7);
    output = { findings: [], not_checked: [] };
  } else if (role === 'findings') {
    if (!prompt.includes('# Code reviewer')) process.exit(5);
    output = { findings: [finding], cleared: [], readers_checked: [], not_checked: [] };
  } else if (role === 'verdicts') {
    const input = JSON.parse(prompt.split('```json\n').at(-1).split('\n```')[0]);
    output = { verdicts: input.findings.map(item => ({ id: item.id, verdict: item.file === 'missing.js' ? 'not_in_tree' : 'confirmed', file: item.file,
      line: 1, severity: 'Important', evidence: 'a.js:1', trace: 'sum', confirm_by: '' })) };
  } else if (role === 'clusters') {
    const input = JSON.parse(prompt.split('```json\n').at(-1).split('\n```')[0]);
    output = { clusters: [{ cluster: 'sum', ids: input.findings.map(item => item.id) }], distinct_duplicates: [], folded_leads: [] };
  } else {
    output = { gates: process.env.EMPTY ? [] : [{ name: 'lint', command: 'lint', status: 'pass', output_tail: '' }], recipe_hits: [], not_checked: [] };
  }
  if (process.env.PLAUSIBLE && role === 'verdicts') output.verdicts[0].verdict = 'plausible';
  if (process.env.OMIT && role === 'verdicts') output.verdicts = [];
  if (process.env.EDIT && role === 'verdicts') fs.writeFileSync(process.env.EDIT, 'manual edit');
  fs.writeFileSync(get('-o'), JSON.stringify(process.env.INVALID === role ? {} : output));
}

function fixture(t) {
  const dir = mkdtempSync(join(tmpdir(), 'codex review '));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const file = name => join(dir, name);
  const read = name => JSON.parse(readFileSync(file(name)));
  const write = (name, data) => writeFileSync(file(name), JSON.stringify(data));
  writeFileSync(file('codex'), '#!/usr/bin/env node\n(' + fakeCodex + ')();', { mode: 0o755 });
  for (const name of ['diff', 'claims', 'leads', 'a.js']) write(name, name);
  execFileSync('git', ['init', '-q'], { cwd: dir });
  const args = { mode: 'wave', class: 'S', checkout: dir, diff: file('diff'), base: null, builtin: false,
    security_path: false, max_agents: 8, brief: { scope: 'review a.js', claims: file('claims'),
      leads: file('leads'), readers: null, review_files: [], missed: 'none' } };
  const run = (options = [], env = {}) => {
    write('args.json', args);
    return spawnSync(process.execPath, [runner, file('args.json'), ...options], { encoding: 'utf8', cwd: dir,
      env: { ...process.env, PATH: dir + ':' + process.env.PATH, CALLS: file('.git/calls'), ...env } });
  };
  return { args, file, read, write, run, calls: () => readFileSync(file('.git/calls'), 'utf8').trim().split('\n') };
}

test('wave verifies and groups a finding and delta keeps the wave intact', t => {
  const { args, run, read, calls, file } = fixture(t);
  const wave = run();
  assert.equal(wave.status, 0, wave.stderr);
  assert.deepEqual(calls().sort(), ['clusters', 'findings', 'gates', 'verdicts']);
  const result = read('review-result.json');
  assert.equal(result.findings[0].verdict, 'confirmed');
  assert.deepEqual(result, read('review-workflow.json'));
  Object.assign(args, { mode: 'delta', round: 1 });
  args.brief.already_reported = [file('review-result.json')];
  const delta = run();
  assert.equal(delta.status, 0, delta.stderr);
  assert.equal(read('review-delta-1.json').round, 1);
  assert.deepEqual(result, read('review-result.json'));
});

test('a lost verifier is visible and resume reuses only completed calls', t => {
  const { run, read, calls } = fixture(t);
  const failed = run([], { FAIL: 'verdicts' });
  assert.equal(failed.status, 2, failed.stderr);
  assert.equal(read('review-result.json').unverified.length, 1);
  const resumed = run(['--resume']);
  assert.equal(resumed.status, 0, resumed.stderr);
  assert.deepEqual(read('review-result.json').unverified, []);
  assert.equal(read('review-result.json').findings[0].verdict, 'confirmed');
  assert.equal(calls().filter(name => name === 'findings').length, 1);
  assert.equal(calls().filter(name => name === 'verdicts').length, 2);
});

test('rejects invalid answers, changed input on resume and overwriting a previous run', t => {
  const { run, write, calls, file, read } = fixture(t);
  assert.equal(run([], { INVALID: 'findings' }).status, 2);
  assert.equal(read('review-result.json').members.find(m => m.name === 'lens-b').status, 'dead');
  const answers = readdirSync(file('.review-codex')).filter(n => /^[0-9a-f]{64}\.json$/.test(n));
  assert.equal(answers.length, 1);
  assert.equal(read('.review-codex/' + answers[0]).gates[0].status, 'pass');
  const first = calls();
  write('diff', 'changed');
  assert.equal(run(['--resume']).status, 1);
  assert.equal(run().status, 1);
  assert.deepEqual(calls(), first);
});

test('invalid workflow input starts no agent', t => {
  const { run, args, file } = fixture(t);
  args.class = 'Q';
  assert.match(run().stderr, /class must be/);
  assert.equal(existsSync(file('.git/calls')), false);
});

test('the native review is captured, then converted to the workflow schema', t => {
  const { args, run, calls, read } = fixture(t);
  Object.assign(args, { builtin: true, builtin_scope: 'the supplied diff' });
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  assert.ok(calls().includes('native'));
  assert.equal(read('review-result.json').members.find(m => m.name === 'builtin').status, 'ok');
});

test('resume refuses a stale answer after an untracked source file changes', t => {
  const { run, write, calls } = fixture(t);
  assert.equal(run().status, 0);
  const before = calls();
  write('a.js', 'a new edit');
  assert.equal(run(['--resume']).status, 1);
  assert.deepEqual(calls(), before);
});

test('resume retries a schema-valid verifier answer that omitted the finding', t => {
  const { run, calls } = fixture(t);
  assert.equal(run([], { OMIT: 'yes' }).status, 2);
  assert.equal(run(['--resume']).status, 0);
  assert.equal(calls().filter(name => name === 'verdicts').length, 2);
});

test('a concurrent edit to the report is preserved on resume', t => {
  const { run, file } = fixture(t);
  assert.equal(run([], { FAIL: 'verdicts' }).status, 2);
  const target = file('review-result.json');
  assert.equal(run(['--resume'], { EDIT: target }).status, 1);
  assert.equal(readFileSync(target, 'utf8'), 'manual edit');
});

for (const failure of ['EMPTY', 'PLAUSIBLE']) {
  test('incomplete coverage: ' + failure, t => {
    const { run } = fixture(t);
    const empty = run([], { [failure]: 'yes' });
    assert.equal(empty.status, 2, empty.stderr);
    const resumed = run(['--resume']);
    assert.equal(resumed.status, 0, resumed.stderr);
  });
}

test('resume reuses a completed retry', t => {
  const { run, calls } = fixture(t);
  assert.equal(run([], { ONCE: 'findings', FAIL: 'verdicts' }).status, 2);
  assert.equal(run(['--resume']).status, 0);
  assert.equal(calls().filter(name => name === 'findings').length, 2);
});

test('wrong-tree native review gets a separate report on a resumed run', t => {
  const { args, run, calls, read } = fixture(t);
  Object.assign(args, { builtin: true, builtin_scope: 'the supplied diff' });
  assert.equal(run([], { WRONG: 'yes', FAIL: 'verdicts' }).status, 2);
  const resumed = run(['--resume'], { WRONG: 'yes' });
  assert.equal(calls().filter(name => name === 'native').length, 2, resumed.stderr);
  assert.equal(read('review-result.json').members.find(m => m.name === 'builtin').status, 'rerun');
});

test('corrupted cache entries are retried and edited results survive', t => {
  const { run, read, file, calls, write } = fixture(t);
  assert.equal(run().status, 0);
  const answer = readdirSync(file('.review-codex')).find(n =>
    /^[0-9a-f]{64}\.json$/.test(n) && read('.review-codex/' + n).verdicts);
  writeFileSync(file('.review-codex/' + answer), '{');
  assert.equal(run(['--resume']).status, 0);
  assert.equal(calls().filter(name => name === 'verdicts').length, 2);
  write('review-result.json', { triaged: true });
  assert.equal(run(['--resume']).status, 1);
  assert.deepEqual(read('review-result.json'), { triaged: true });
});

test('resume re-runs native review after incomplete coverage', t => {
  const { args, run, calls } = fixture(t);
  Object.assign(args, { builtin: true, builtin_scope: 'the supplied diff' });
  assert.equal(run([], { PARTIAL: 'yes' }).status, 2);
  assert.equal(run(['--resume']).status, 0);
  assert.equal(calls().filter(name => name === 'native').length, 2);
});

test('a rejected run cannot supply answers after the tree is restored', t => {
  const { run, write, calls, file } = fixture(t);
  assert.equal(run([], { EDIT: file('a.js') }).status, 1);
  write('a.js', 'a.js');
  const before = calls();
  assert.equal(run(['--resume']).status, 1);
  assert.deepEqual(calls(), before);
  assert.ok(!existsSync(file('.git/pipeline-review.lock')));
});

test('counts actual native, formatting and cached calls and freezes the tree', t => {
  const { args, run, calls, read, file } = fixture(t);
  Object.assign(args, { builtin: true, builtin_scope: 'the supplied diff' });
  const env = { PIPELINE_CODEX_MODEL: 'gpt-6.3-astra', EXPECT_MODEL: 'gpt-6.3-astra', EXPECT_HOLD: '1' };
  const wave = run([], env);
  assert.equal(wave.status, 0, wave.stderr);
  assert.ok(!existsSync(file('.git/pipeline-review.lock')));
  const result = () => read('review-result.json');
  assert.equal(result().budget.cli_calls, calls().length);
  assert.equal(result().budget.cli_calls, 6);
  assert.equal(result().budget.tokens, 624);
  assert.equal(result().members[0].model, 'gpt-6.3-astra');
  assert.equal(run(['--resume'], env).status, 0);
  assert.equal(result().budget.cli_calls, 0);
  assert.equal(result().budget.cache_hits, 5);
  assert.equal(result().budget.tokens, 0);
  assert.equal(run(['--resume'], { PIPELINE_CODEX_MODEL: 'other' }).status, 1);
});

test('a second review cannot replace the lock owned by an active review', t => {
  const { run, write, read, file } = fixture(t);
  const owner = { pid: process.pid };
  write('.git/pipeline-review.lock', owner);
  assert.equal(run().status, 1);
  assert.deepEqual(read('.git/pipeline-review.lock'), owner);
  assert.ok(!existsSync(file('.git/calls')));
});

test('light mode omits only the native pass for small prose edits', t => {
  const { args, file, run, calls, read } = fixture(t);
  Object.assign(args, { builtin: true, builtin_scope: 'the supplied diff' });
  writeFileSync(file('diff'), 'diff --git a/docs/a.md b/docs/a.md\n--- a/docs/a.md\n+++ b/docs/a.md\n@@ -1 +1 @@\n-Title\n+Heading\n');
  const wave = run(['--light']);
  assert.equal(wave.status, 0, wave.stderr);
  assert.deepEqual(calls().sort(), ['clusters', 'findings', 'gates', 'verdicts']);
  assert.equal(read('review-result.json').light, true);
});

test('light mode refuses a risk path or a source file', t => {
  const { args, file, run } = fixture(t);
  writeFileSync(file('diff'), 'diff --git a/a.js b/a.js\n--- a/a.js\n+++ b/a.js\n@@ -1 +1 @@\n-x\n+y\n');
  assert.equal(run(['--light']).status, 1);
  args.security_path = true;
  writeFileSync(file('diff'), 'diff --git a/a.md b/a.md\n--- a/a.md\n+++ b/a.md\n@@ -1 +1 @@\n-x\n+y\n');
  assert.equal(run(['--light']).status, 1);
  assert.ok(!existsSync(file('.git/calls')));
});

test('a hard CLI limit leaves incomplete coverage visible', t => {
  const { run, calls, read } = fixture(t);
  const wave = run([], { PIPELINE_CODEX_MAX_CALLS: '2' });
  assert.equal(wave.status, 2, wave.stderr);
  assert.equal(calls().length, 2);
  assert.ok(read('review-result.json').unverified.length);
});

test('checkout review pins the submitted diff to the supplied Git tree', t => {
  const { args, file, run, read } = fixture(t);
  const git = (...flags) => execFileSync('git', flags, { cwd: args.checkout, encoding: 'utf8' }).trimEnd();
  git('add', 'a.js');
  args.base = git('write-tree');
  writeFileSync(file('a.js'), 'a = 1;\n');
  git('add', 'a.js');
  const tree = git('write-tree');
  const option = '--tree=' + tree;
  const rejected = run([option]);
  assert.equal(rejected.status, 1);
  assert.match(rejected.stderr, /frozen checkpoint/);
  assert.ok(!existsSync(file('.git/calls')));
  writeFileSync(file('diff'), git('diff', args.base, tree) + '\n');
  const wave = run([option]);
  assert.equal(wave.status, 0, wave.stderr);
  assert.equal(read('review-result.json').tree, tree);
});

test('Codex routes actual CLI calls and reports the same models for the review lenses', t => {
  const { args, run, read, file } = fixture(t);
  Object.assign(args, { class: 'L', security_path: true });
  const result = run([], { PIPELINE_CODEX_MODEL: '', PIPELINE_CODEX_LIGHT_MODEL: '' });
  assert.equal(result.status, 0, result.stderr);
  const receipts = readFileSync(file('.review-codex/usage.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  const expected = {
    'lens-a': ['gpt-6.3-astra', 'high'],
    'lens-b': ['gpt-6.2-sol', 'xhigh'],
    'lens-c': ['gpt-6.3-astra', 'high'],
    mechanical: ['gpt-6.1-terra', 'medium'],
  };
  for (const [label, pair] of Object.entries(expected)) {
    const member = read('review-result.json').members.find(m => m.name === label);
    const call = receipts.find(c => c.label === label);
    assert.deepEqual([member.model, member.effort], pair);
    assert.deepEqual([call.model, call.effort], pair);
  }
  const verify = receipts.find(c => c.label.startsWith('verify '));
  assert.deepEqual([verify.model, verify.effort], ['gpt-6.2-sol', 'xhigh']);
});
