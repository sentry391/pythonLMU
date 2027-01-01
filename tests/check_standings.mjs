// Exercise the real polling callback with simulated API responses, without LMU.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const read = file => fs.readFileSync(new URL('../src/overlays_web/' + file, import.meta.url), 'utf8');
const html = read('standings.html');
const initial = html.match(/id="liveTag"[^>]*>([^<]*)</)[1];
assert.equal(initial, 'EN ESPERA');
const nodes = {liveTag: {dataset: {}, textContent: initial}, rows: {}, footer: {}};
const ctx = vm.createContext({document: {getElementById: id => nodes[id]}});
vm.runInContext(read('app.js'), ctx);
let tick;
ctx.poll = callback => { tick = callback; };
vm.runInContext(html.split('<script>')[1].split('</script>')[0], ctx);

const cars = ['Leader', 'LAP', '+1L', '+1.125', '-', '', null, undefined, '<b>1</b>'].map(
    (gap_leader, i) => ({position:i+1, driver_name:'Pilot', car_class:['Hypercar','HYPERCAR_ELMS'][i] || 'GT3', gap_leader}));
async function check(session, standings, label, state) {
    ctx.api = async path => path === 'session' ? session : standings;
    await tick();
    assert.equal(nodes.liveTag.textContent, label);
    assert.equal(nodes.liveTag.dataset.state, state);
}
const live = {broadcast_status:'live'};
await check(live, cars, 'EN DIRECTO', 'live');
assert.equal(nodes.rows.innerHTML.match(/class="col-gap gap-lead"/g).length, cars.length - 1);
assert.equal(nodes.rows.innerHTML.match(/gap-leader/g).length, 1);
assert.ok(nodes.rows.innerHTML.includes('gap-leader">Leader</div>'));
assert.equal(nodes.rows.innerHTML.match(/>HYPER<\/span>/g).length, 2);
assert.ok(nodes.rows.innerHTML.includes('>GT3</span>'));
assert.ok(nodes.rows.innerHTML.includes('&lt;b&gt;1&lt;/b&gt;'));
await check({broadcast_status:'waiting'}, cars, 'EN ESPERA', 'waiting');
await check({broadcast_status:'replay'}, cars, 'REPETICIÓN', 'replay');
await check(live, cars, 'EN DIRECTO', 'live');
await check({}, cars, 'EN ESPERA', 'waiting');
await check(live, [], 'EN ESPERA', 'waiting');
await check({broadcast_status:'demo'}, cars, 'DEMO', 'demo');
await check(null, cars, 'SIN CONEXIÓN', 'offline');
await check(live, null, 'SIN CONEXIÓN', 'offline');
assert.equal(nodes.footer.innerHTML, 'SIN CONEXIÓN');
await check(live, cars, 'EN DIRECTO', 'live');
console.log('Standings status transitions and gap rendering OK');
