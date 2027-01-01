/*
 * Real Chromium geometry check, using only the Node standard library.
 * No LMU, OBS, external network requests or runtime dependencies.
 * Run with NARRATOR_CHROME pointing to Chrome/Chromium if not on PATH.
 */
import './check_standings.mjs';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const banner = fs.readFileSync(path.join(root, 'src/narrador_lmu/banner.html'), 'utf8');
const reportPath = path.join(root, 'narrator-layout-results.json');
const fixture = {
    status: 'live', track: 'Watkins Glen International', session: 'ENTRENAMIENTOS',
    clock: '02:05:10', name: 'Tom Butler#1054', category: 'GT3', rank: 'P7',
    metric: '1:49,828', vehicle: '911GT3R Custom Team 2026 #397', ve: '91%',
    detail: 'Vuelta completada', title: 'MEJOR VUELTA PERSONAL',
    story: 'Tom Butler#1054 marca 1:49,828 en GT3. Mejora en 1,49 s. Está a 4,75 s del mejor tiempo de su categoría.',
    secondary: { title: 'VUELTAS COMPLETADAS', name: 'Alex Beale', category: 'Hypercar',
        rank: 'P5', metric: '10', detail: 'Total en esta sesión' },
};
const cases = [
    { name: 'full-hd', width: 1920, height: 1080, data: fixture, wantDual: true },
    { name: 'half-hd', width: 960, height: 540, data: fixture, wantDual: true },
    { name: '720p', width: 1280, height: 720, data: fixture, wantDual: true },
    { name: 'small-no-secondary', width: 640, height: 360, data: fixture,
        settings: { secondary: false }, wantDual: false },
    { name: 'long-category-and-story', width: 960, height: 540,
        settings: { height: 35, width: 90 }, data: {
            ...fixture, category: 'LMP2_ELMS', name: 'Andrzej Mikulski',
            story: 'Andrzej Mikulski marca 1:49,828 en LMP2_ELMS. Mejora en 1,49 s. Encadena 2 vueltas de mejora personal, con una ganancia total de 2,81 s. Está a 4,75 s del mejor tiempo de su categoría.',
        } },
    { name: 'record-without-extra-text', width: 960, height: 540,
        data: { ...fixture, title: 'MEJOR VUELTA DE CATEGORÍA',
            story: 'Tom Butler#1054 marca el mejor tiempo de GT3: 1:49,828.' } },
];
const harness = `
const fixtureCases = ${JSON.stringify(cases)};
const results=[];
function bounds(id) {
    const r=$(id).getBoundingClientRect();
    return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height};
}
function clipped(id) {
    const e=$(id);
    return e.getClientRects().length>0 && e.textContent.trim()!=='' &&
        (e.scrollWidth>e.clientWidth+1 || e.scrollHeight>e.clientHeight+1);
}
function within(a,b){return a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1}
function stacked(rank,category,name){
    const r=bounds(rank),c=bounds(category),n=bounds(name);
    return r.width>0&&c.width>0&&n.width>0&&c.top>=r.bottom-1&&
        n.left>=Math.max(r.right,c.right)-1;
}
for(const t of fixtureCases){
    const d=t.data, b=$('banner'), scene=$('scene');
    scene.style.width=t.width+'px';scene.style.height=t.height+'px';
    cfg={...defaults,...t.settings};resetLiveHeight();lastData=d;apply(false);
    b.classList.remove('waiting');showReplay(d);
    put('status','DATOS LMU');put('context',d.track+' · '+d.session);put('clock',d.clock);
    put('rank',d.rank);put('name',d.name);put('category',d.category);
    put('sub',[d.vehicle,d.ve?'VE '+d.ve:''].filter(Boolean).join(' · '));
    put('metric',d.metric);put('detail',d.detail);put('headline',d.title);
    layoutStory(d);
    const dual=b.classList.contains('dual'),bannerBounds=bounds('banner');
    const visibleIds=['rank','category','name','metric','headline','story'];
    if(dual)visibleIds.push('secondaryRank','secondaryMeta','secondaryName','secondaryMetric');
    const failures=[];
    if(!stacked('rank','category','name'))failures.push('primary rank/category not stacked beside name');
    if(dual&&!stacked('secondaryRank','secondaryMeta','secondaryName'))failures.push('secondary rank/category not stacked beside name');
    if(t.wantDual!==undefined&&dual!==t.wantDual)failures.push('unexpected secondary panel visibility');
    if(bannerBounds.height>t.height*cfg.height/100+1)failures.push('banner exceeds configured maximum');
    for(const id of visibleIds){
        if(!$(id).textContent.trim())continue;
        if(clipped(id))failures.push(id+' is clipped');
        if(!within(bounds(id),bannerBounds))failures.push(id+' lies outside banner');
    }
    const story=$('story'),lineHeight=parseFloat(getComputedStyle(story).lineHeight);
    results.push({name:t.name,width:t.width,height:t.height,dual,
        bannerHeight:Math.round(bannerBounds.height),
        storyLines:story.textContent?Math.round(story.scrollHeight/lineHeight):0,
        elements:Object.fromEntries(visibleIds.map(id=>[id,bounds(id)])),
        failures});
}
const report=document.createElement('pre');report.id='layout-report';report.textContent=JSON.stringify(results);
document.body.append(report);
`;

// Preserve the actual application CSS and layout functions; replace only
// the network polling bootstrapping with deterministic offline fixtures.
if (!banner.includes("control=location.pathname!='/overlay'") || !banner.includes('apply();update();</script>')) {
    throw new Error('Banner bootstrap changed; update the offline browser fixture.');
}
const page = banner.replace("control=location.pathname!='/overlay'", 'control=false')
    .replace('apply();update();</script>', harness + '</script>');

const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'lmu-layout-'));
try {
    const file = path.join(temp, 'overlay.html');
    fs.writeFileSync(file, page, 'utf8');
    const binary = process.env.NARRATOR_CHROME || 'google-chrome';
    const result = spawnSync(binary, [
        '--headless=new', '--disable-gpu', '--disable-dev-shm-usage',
        '--no-sandbox', '--disable-background-networking', '--no-first-run',
        '--window-size=1920,1080', '--user-data-dir='+path.join(temp, 'profile'),
        '--dump-dom', pathToFileURL(file).href,
    ], { encoding: 'utf8', timeout: 60000, maxBuffer: 8*1024*1024 });
    if (result.error || result.status !== 0) {
        throw new Error('Cannot run Chromium: '+(result.error?.message || result.stderr || result.status));
    }
    const match = result.stdout.match(/<pre id="layout-report">([\s\S]*?)<\/pre>/);
    if (!match) throw new Error('Chromium did not produce the layout report.');
    const reports = JSON.parse(match[1]);
    fs.writeFileSync(reportPath, JSON.stringify(reports, null, 2)+'\n');
    for (const r of reports) {
        console.log(r.name+': '+r.bannerHeight+' px, '+r.storyLines+' story lines, '+(r.dual?'dual':'single')+
            (r.failures.length?' FAIL: '+r.failures.join('; '):' OK'));
    }
    if (reports.length !== cases.length || reports.some(r=>r.failures.length)) process.exitCode = 1;
} finally {
    fs.rmSync(temp, { recursive: true, force: true, maxRetries: 3 });
}

// Exercise the real loopback server and the separate OBS browser audio page.
const audioTest = spawnSync(process.platform === 'win32' ? 'python' : 'python3',
    [path.join(root, 'tests/check_narrator_audio.py')], {stdio: 'inherit', timeout: 45000});
if (audioTest.error || audioTest.status !== 0) {
    throw new Error('Chromium audio check failed: ' + (audioTest.error || audioTest.status));
}

// Run the actual standalone weather view with synthetic snapshots and no network.
const weatherFolder = fs.mkdtempSync(path.join(os.tmpdir(), 'lmu-weather-'));
try {
    const weather = fs.readFileSync(path.join(root, 'src/narrador_lmu/weather.html'), 'utf8');
    const meteoFile = path.join(weatherFolder, 'weather.html');
    const exercise = `
      for (const width of [360, 720, 1440]) {
        el('panel').style.width=width+'px';
        for(const weather of [{rain:'Lluvia fuerte',wetness:100,wetnessTrend:'up',air:19,track:26,trackTrend:'down',wind:120},
            {rain:'Sin lluvia',air:18,track:25,wetness:0},{rain:'Llovizna',wetness:82},{track:20}]) {
          render({status:'live',weather});
          if(el('panel').hidden || el('sky').hidden === !!weather.rain) throw Error('weather visibility');
          for (const elem of document.querySelectorAll('section>div,header,small,b')) {
            if (elem.offsetWidth && elem.scrollWidth > elem.clientWidth+1) {
              document.body.textContent=width+'px overflow: '+elem.innerText;
              throw Error('overflow');
            }
          }
        }
        const tyres = [{kind:'watch',focused:true,name:'Luis <b>Reyes</b>',number:'51',energyLaps:3},
                       {kind:'watch',name:'Ana',number:'7'}];
        render({status:'live', weather:{rain:'Sin lluvia',forecast:{minutes:10,chance:70},tyres}});
        if(el('strategy').hidden || !el('prediction').textContent.includes('70 % · ~10 min') ||
           !el('cars').textContent.startsWith('#51 Luis <b>') || el('cars').children.length ||
           !el('cars').textContent.includes('VE ~3 vueltas') ||
           el('more').textContent!=='+1' || el('strategy').scrollWidth>width+1 ||
           el('panel').getBoundingClientRect().height>width/7.2+1) throw Error('strategy size or text');
        render({status:'live',weather:{tyres:[{kind:'forced',name:'Sara'}]}});
        if(el('panel').hidden || el('reason').textContent!=='PARADA OBLIGATORIA' ||
           el('prediction').textContent) throw Error('required stop');
        render({status:'live',weather:{rain:'Lluvia'}});
        if(!el('strategy').hidden || el('cars').textContent) throw Error('stale tyre cue');
      }
      for(const status of ['replay','stale','waiting','live']) {
        render({status,weather:status==='live'?{}:{rain:'Lluvia'}});
        if(!el('panel').hidden) throw Error('stale weather');
      }
      document.body.textContent='Weather OK';`;
    fs.writeFileSync(meteoFile, weather.replace('\nrefresh();', '\n'+exercise));
    const meteo = spawnSync(process.env.NARRATOR_CHROME || 'google-chrome', [
        '--headless=new','--disable-gpu','--disable-dev-shm-usage','--no-sandbox',
        '--window-size=1600,600','--user-data-dir='+path.join(weatherFolder,'weather-profile'),
        '--dump-dom',pathToFileURL(meteoFile).href
    ], {encoding:'utf8', timeout:30000});
    if (meteo.status !== 0 || !meteo.stdout.includes('<body>Weather OK')) {
        throw Error('Weather geometry or stale data: '+meteo.stdout?.slice(-500));
    }
    console.log('Weather: full and partial measurements, stale and replay states OK');
} finally {
    fs.rmSync(weatherFolder, { recursive: true, force: true, maxRetries: 3 });
}
