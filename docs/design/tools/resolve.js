// Resolve a .dc.html artboard per look into plain HTML: run its Component class with a stub
// DCLogic, expand <sc-for> loops and <sc-if> branches, drop event handlers, and fill every
// {{ hole }}. Writes <out>/<look>.html. Usage: node resolve_full.js FILE OUTDIR
const fs = require('fs');
const path = require('path');
const [file, outDir] = process.argv.slice(2);
const src = fs.readFileSync(file, 'utf8');
const script = src.match(/<script type="text\/x-dc"[^>]*>([\s\S]*?)<\/script>/);
if (!script) throw new Error('no dc script in ' + file);
class DCLogic { constructor(props) { this.props = props || {}; this.state = undefined; } setState() {} forceUpdate() {} }
const Component = new Function('DCLogic', script[1] + '\nreturn Component;')(DCLogic);
const body = src.slice(src.indexOf('<x-dc>'), src.indexOf('</x-dc>') + 7);

function lookup(scope, expr) {
  let v = scope;
  for (const k of expr.trim().split('.')) v = (v == null) ? undefined : v[k];
  return v;
}

function fill(text, scope, missing) {
  return text.replace(/\{\{\s*([^}]+?)\s*\}\}/g, (all, expr) => {
    if (expr === 'true' || expr === 'false') return expr;
    if (/^-?\d+(\.\d+)?$/.test(expr)) return expr;
    const v = lookup(scope, expr);
    if (v === undefined || v === null || typeof v === 'function') { missing.add(expr); return ''; }
    return String(v);
  });
}

function expand(text, scope, missing) {
  // innermost loops first, so a loop inside a loop sees its item
  const loop = /<sc-for list="\{\{\s*([\w.$]+)\s*\}\}" as="(\w+)"[^>]*>((?:(?!<sc-for)[\s\S])*?)<\/sc-for>/;
  const branch = /<sc-if value="\{\{\s*([\w.$]+)\s*\}\}"[^>]*>((?:(?!<sc-if)[\s\S])*?)<\/sc-if>/;
  for (;;) {
    let m = text.match(loop);
    if (m) {
      const list = lookup(scope, m[1]) || [];
      const parts = list.map((item, i) => fill(m[3], Object.assign({}, scope, { [m[2]]: item, $index: i }), missing));
      text = text.slice(0, m.index) + parts.join('') + text.slice(m.index + m[0].length);
      continue;
    }
    m = text.match(branch);
    if (m) {
      text = text.slice(0, m.index) + (lookup(scope, m[1]) ? m[2] : '') + text.slice(m.index + m[0].length);
      continue;
    }
    return text;
  }
}

fs.mkdirSync(outDir, { recursive: true });
const report = {};
for (const look of ['daylight', 'drafting', 'graphite', 'midnight']) {
  const vals = new Component({ theme: look }).renderVals();
  const missing = new Set();
  let out = body.replace(/\son[A-Z]\w*="\{\{[^}]*\}\}"/g, '');
  out = expand(out, vals, missing);
  out = fill(out, vals, missing);
  fs.writeFileSync(path.join(outDir, look + '.html'), out);
  report[look] = [...missing];
}
console.log(JSON.stringify(report));
