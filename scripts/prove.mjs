// Prove Landfall on GenLayer Bradbury with real mainnet LI.FI transfers. pchg asks the court; nothing else is needed:
// the promise comes from LI.FI's own record and the delivery from the destination chain. Resumable (results/state.json).
//   node scripts/prove.mjs
import { Wallet } from 'ethers';
import fs from 'fs'; import os from 'os'; import path from 'path'; import url from 'url';
import { client, reader, fees } from './net.mjs';

const ROOT = path.join(path.dirname(url.fileURLToPath(import.meta.url)), '..');
const dep = JSON.parse(fs.readFileSync(path.join(ROOT, 'deployment.json'), 'utf8'));
const AT = dep.address;
const w = await Wallet.fromEncryptedJson(fs.readFileSync(path.join(os.homedir(), '.genlayer', 'keystores', 'pchg.json'), 'utf8'), process.env.PCHG || 'roster-test-chg-2026');
const gl = client(w.privateKey);
const anybody = reader();
const STATE = path.join(ROOT, 'results', 'state.json');
fs.mkdirSync(path.join(ROOT, 'results'), { recursive: true });
const st = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, 'utf8')) : {};
const save = () => fs.writeFileSync(STATE, JSON.stringify(st, null, 2));
const out = (st.transcript = []), checks = (st.checks = []), txs = st.txs || (st.txs = []);
const say = (l) => { console.log(l); out.push(l); save(); };
const check = (label, ok, detail = '') => { checks.push({ label, ok: !!ok, detail }); say(`  ${ok ? 'PASS' : 'FAIL'}  ${label}${detail ? ' | ' + detail : ''}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const read = async (fn, args) => anybody.readContract({ address: AT, functionName: fn, args });

// Real mainnet transfers, found in LI.FI's public analytics feed.
const CASES = [
  { key: 'DELIVERED_BASE_ARB', tx: '0xfdd076c93d0659d442df7f707f722eac6554c911f3773ca0a5ad3338a93c2355', want: 'DELIVERED', label: 'Base -> Arbitrum USDC via Layerswap' },
  { key: 'DELIVERED_BSC_ETH', tx: '0xe8aaa65155d5093fd722f1e9499769ce476ca8bc87734eef520f07629394d06c', want: 'DELIVERED', label: 'BSC -> Ethereum USDT via LI.FI Intents' },
  { key: 'REFUNDED_BSC', tx: '0x27d72c6c1340e950869188846f8c5a67dc7bd341c4c23289dfe9db1953e115f9', want: 'REFUNDED', label: 'a BSC transfer LI.FI refunded' },
];
// No ruling may be stored for these.
const NONE = [
  { key: 'UNKNOWN', tx: '0x' + '00'.repeat(31) + '01', want: 'PENDING', label: 'a hash LI.FI never saw' },
  { key: 'FOREIGN', tx: '0x' + 'ab'.repeat(32), want: 'PENDING', label: 'a LI.FI transaction id, which LI.FI answers with a transfer this hash did not start' },
];

async function rule(c) {
  if (st[c.key]?.final) return st[c.key];
  const hash = await gl.writeContract({ address: AT, functionName: 'rule', args: [c.tx], value: 0n, fees: await fees(gl) });
  txs.push({ label: `rule ${c.key}`, hash }); save();
  let t;
  for (let i = 0; i < 90; i++) {
    await sleep(10000);
    t = await anybody.getTransaction({ hash });
    if (['FINALIZED', 'ACCEPTED', 'UNDETERMINED', 'CANCELED'].includes(t.statusName)) break;
  }
  const v = JSON.parse(await read('verdict', [c.tx]));
  st[c.key] = { hash, status: t?.statusName, result: t?.txExecutionResultName, verdict: v, final: t?.statusName === 'FINALIZED' || t?.statusName === 'ACCEPTED' };
  save();
  return st[c.key];
}

say('Landfall, proven on GenLayer Bradbury with real mainnet LI.FI transfers');
say(`  court ${AT} | asked by pchg ${w.address.toLowerCase()} | the promise: LI.FI's status record; the delivery: two RPCs per chain`);
say('\nrulings');
for (const c of CASES) {
  let r = await rule(c);
  if (r.verdict.exists === false) { say(`    ${c.key}: no ruling stored yet (${r.status}); asking again`); delete st[c.key]; r = await rule(c); }
  const v = r.verdict;
  check(`${c.label}: ${v.verdict}, wanted ${c.want}`, v.verdict === c.want, String(v.why || '').slice(0, 150));
}
say('\nno ruling where there is nothing to rule on');
for (const c of NONE) {
  const r = await rule(c);
  check(`${c.label}: nothing stored`, r.verdict.exists === false, `round ${r.status} ${r.result}`);
}

say('\nreads other contracts gate on');
check('delivered() is true for a DELIVERED transfer', (await read('delivered', [CASES[0].tx])) === true);
check('delivered() is false for a REFUNDED transfer', (await read('delivered', [CASES[2].tx])) === false);
check('delivered() is false for a transfer never ruled', (await read('delivered', [NONE[0].tx])) === false);
const v0 = JSON.parse(await read('verdict', [CASES[0].tx]));
check("the ruling records LI.FI's quoted minimum, what arrived, and both RPCs it read", v0.promised_min === '5059658' && v0.received === '5108719' && v0.sources.delivery.length === 2, `min ${v0.promised_min}, received ${v0.received}, ${v0.sources.delivery.join(' + ')}`);
check('the ruling carries an evidence digest anyone can recompute', /^[0-9a-f]{64}$/.test(v0.evidence));

say('\na final ruling is never changed');
const again = await gl.writeContract({ address: AT, functionName: 'rule', args: [CASES[0].tx], value: 0n, fees: await fees(gl) });
txs.push({ label: 'rule again', hash: again }); save();
for (let i = 0; i < 60; i++) { await sleep(8000); const t = await anybody.getTransaction({ hash: again }); if (['FINALIZED', 'ACCEPTED'].includes(t.statusName)) break; }
const after = JSON.parse(await read('verdict', [CASES[0].tx]));
check('asking again about a ruled transfer leaves the ruling as it was', after.evidence === v0.evidence && after.ruled_at === v0.ruled_at);
const pg = JSON.parse(await read('page', [0, 10]));
check('the court lists exactly the three rulings', pg.total === 3, pg.items.map((i) => i.verdict).join(', '));

const passed = checks.filter((c) => c.ok).length;
say(`\n${passed}/${checks.length} checks passed`);
fs.writeFileSync(path.join(ROOT, 'results', 'proof.json'), JSON.stringify({ court: AT, checks, rulings: Object.fromEntries(CASES.map((c) => [c.key, st[c.key]?.verdict])), txs, transcript: out }, null, 2));
process.exit(passed === checks.length ? 0 : 1);
