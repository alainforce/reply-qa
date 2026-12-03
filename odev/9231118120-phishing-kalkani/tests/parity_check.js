// Prints the JS rules-only routing of every question in the given eval files
// as JSON lines. tests/test_router.py compares it with the Python router.
// Usage: node tests/parity_check.js tests/golden_eval.json [more.json ...]
'use strict';
const fs = require('fs');
const path = require('path');

const base = path.resolve(__dirname, '..');
const { createRouter, normalize } = require(path.join(base, 'js', 'router.js'));
const manifest = JSON.parse(fs.readFileSync(path.join(base, 'clips', 'manifest.json'), 'utf8'));
const rules = JSON.parse(fs.readFileSync(path.join(base, 'router', 'rules.json'), 'utf8'));
const router = createRouter(manifest, rules);

for (const file of process.argv.slice(2)) {
  for (const item of JSON.parse(fs.readFileSync(file, 'utf8'))) {
    const { response } = router.route(item.question);
    process.stdout.write(JSON.stringify({
      id: item.id, norm: normalize(item.question),
      clip_id: response.clip_id, confidence: response.confidence, fallback: response.fallback,
    }) + '\n');
  }
}
