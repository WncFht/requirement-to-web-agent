// Diagnostic experiment: expectations come from the cited public requirements.
// This file neither imports nor executes official evaluator tests.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { once } from 'node:events';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { resolve, join, dirname } from 'node:path';
import { mkdtemp, readFile, writeFile, symlink, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';

const [appArg, playwrightArg, outputArg] = process.argv.slice(2);
if (!outputArg) throw new Error('Usage: node public_contract_probe.mjs APP_DIR PLAYWRIGHT_PACKAGE OUTPUT_JSON');
const app = resolve(appArg), output = resolve(outputArg);
const require = createRequire(import.meta.url);
const { chromium, expect: rawExpect } = require(resolve(playwrightArg));
const expect = rawExpect.configure({ timeout: 1800 });
const work = await mkdtemp(join(tmpdir(), 'public-contract-probe-'));
const source = Object.fromEntries(await Promise.all(['app.jsx','server.mjs','style.css','package.json'].map(async n => [n, await readFile(join(app,n),'utf8')])));
const exact = { exact: true };
const role = (p,r,n) => p.getByRole(r,{name:n,...exact});
const variants = [
  { name:'original', kind:'baseline' },
  { name:'renamed-login', kind:'defect', file:'app.jsx', old:'>Login</a>', replacement:'>Enter account</a>' },
  { name:'frozen-banner', kind:'defect', file:'app.jsx', old:'setBanner(b => b >= 3 ? 1 : b + 1)', replacement:'setBanner(1)' },
  { name:'reversed-sort', kind:'defect', file:'app.jsx', old:"sort.dir === 'asc' ? a.departure_time.localeCompare(b.departure_time) : b.departure_time.localeCompare(a.departure_time)", replacement:"sort.dir === 'asc' ? b.departure_time.localeCompare(a.departure_time) : a.departure_time.localeCompare(b.departure_time)" },
  { name:'email-not-saved', kind:'defect', file:'server.mjs', old:"db.prepare('UPDATE users SET email=? WHERE id=?').run(newEmail, req.user.id);", replacement:'// Deliberately omit durable email update.' },
  { name:'wrong-password-accepted', kind:'defect', file:'server.mjs', old:"if (!newEmail || !password) return res.status(400).json({ error: 'Please fill in the new email and password.' });\n    if (req.user.password !== password) return res.status(400).json({ error: 'Incorrect password.' });", replacement:"if (!newEmail || !password) return res.status(400).json({ error: 'Please fill in the new email and password.' }); // Deliberately omit password verification." },
  { name:'presentation-only', kind:'equivalent' },
];
async function home(p,base) { await p.goto(base); await expect(role(p,'region','Ticket search')).toBeVisible(); }
async function login(p) {
  await role(p,'link','Login').click();
  await role(p,'textbox','Email/Username/Mobile number').fill('profile_mailbox_update_user');
  await role(p,'textbox','Password').fill('Password123!');
  await role(p,'button','LOGIN').click();
  await expect(role(p,'link','Sign Out')).toBeVisible();
}
async function mailbox(p) {
  await login(p);
  await role(p,'link','My 12306').click();
  await role(p,'navigation','Personal center menu').getByRole('link',{name:'Personal',...exact}).click();
  await role(p,'navigation','Personal center menu').getByRole('link',{name:'Account security',...exact}).click();
  const region=role(p,'region','Security mailbox');
  await expect(region).toContainText('profile_mailbox_update_user@example.com');
  return region;
}
async function search(p) {
  const region=role(p,'region','Ticket search');
  for(const [field,query,choice] of [['From','shanghai','Shanghai (上海)'],['To','beijing','Beijing (北京)']]) {
    await role(region,'textbox',field).fill(query);await role(p,'button',choice).click();
  }
  await role(region,'textbox','Date').click();await role(p,'button','2026-07-21').click();
  await role(region,'button','Search').click();
  await expect(role(p,'button','Departure Time')).toBeVisible();
}
const checks = [
  { id:'entry', source:['REQ-1.1'], depth:'entry', run:async p => {
    for(const name of ['Login','Register','My 12306','Home','Booking','Travel guide']) await expect(role(p,'link',name)).toBeVisible();
    for(const name of ['From','To','Date']) await expect(role(role(p,'region','Ticket search'),'textbox',name)).toBeVisible();
    await expect(role(role(p,'region','Ticket search'),'button','Search')).toBeEnabled();
  }},
  { id:'banner-transition', source:['SCN-REQ-1.1-01'], depth:'journey', run:async p => {
    const banner=role(p,'region','Home banners');
    for(const n of [1,2,3]) {await expect(role(banner,'img',`Banner ${n}`)).toBeVisible();if(n<3) await role(banner,'button','Next banner').click();}
  }},
  { id:'sort-preserves-set', source:['SCN-REQ-3.5.1-01','REQ-3.1.2','REQ-3.1.3'], depth:'journey', run:async p => {
    await search(p);
    async function order() {
      const entries=[];
      for(const number of ['G1001','G1002','K1003']) {
        const text=p.getByText(number,exact);await expect(text).toBeVisible();
        const row=p.getByRole('row').filter({has:text});await expect(row).toHaveCount(1);
        entries.push({number,top:(await row.boundingBox()).y});
      }
      return entries.sort((a,b)=>a.top-b.top).map(x=>x.number);
    }
    await role(p,'button','Departure Time').click();await expect.poll(order).toEqual(['K1003','G1001','G1002']);
    await role(p,'button','Departure Time').click();await expect.poll(order).toEqual(['G1002','G1001','K1003']);
  }},
  { id:'mailbox-rejects-password', source:['REQ-6.5'], depth:'journey', run:async p => {
    const region=await mailbox(p);await role(region,'button','Edit').click();
    await role(region,'textbox','New e-mail:').fill('profile_user_next@example.com');
    await role(region,'textbox','Confirm your password:').fill('WrongPassword!');
    await role(region,'button','Determine').click();await expect(region).toContainText('Incorrect password.');
    await p.reload();await expect(role(p,'region','Security mailbox')).toContainText('profile_mailbox_update_user@example.com');
  }},
  { id:'mailbox-persists', source:['SCN-REQ-6.5-01','REQ-5.1.2'], depth:'journey', run:async p => {
    const region=await mailbox(p);await role(region,'button','Edit').click();
    await role(region,'textbox','New e-mail:').fill('profile_user_next@example.com');
    await role(region,'textbox','Confirm your password:').fill('Password123!');
    await role(region,'button','Determine').click();await expect(region).toContainText('Security mailbox updated successfully.');
    await expect(region).toContainText('profile_user_next@example.com');
    await p.reload();await expect(role(p,'region','Security mailbox')).toContainText('profile_user_next@example.com');
  }},
  // Deliberately over-specific control: public REQ-6.5 does not mandate a leaf node.
  { id:'strict-mailbox-leaf', source:['REQ-6.5'], depth:'over-specific-control', run:async p => {
    const region=await mailbox(p);await expect(region.getByText('profile_mailbox_update_user@example.com',exact)).toBeVisible();
  }},
];
const browser=await chromium.launch();const results=[];
try {
 for(const variant of variants) {
  const dir=join(work,variant.name);await mkdir(dir);
  const files={...source};
  if(variant.file) {assert.equal(files[variant.file].split(variant.old).length-1,1,variant.name);files[variant.file]=files[variant.file].replace(variant.old,variant.replacement);}
  if(variant.kind==='equivalent') {
    files['app.jsx']=files['app.jsx'].replaceAll('train-number','service-identifier').replaceAll('<p>Current email address: {user.email}</p>','<p>Current email address: <span>{user.email}</span></p>');
    files['style.css']=files['style.css'].replaceAll('train-number','service-identifier');
  }
  for(const [n,body] of Object.entries(files)) await writeFile(join(dir,n),body);
  await symlink(join(app,'node_modules'),join(dir,'node_modules'),'dir');await symlink(join(app,'public'),join(dir,'public'),'dir');
  execFileSync(join(dir,'node_modules/.bin/esbuild'),['app.jsx','--bundle','--format=esm','--jsx=automatic','--minify','--outdir=dist'],{cwd:dir,stdio:'pipe'});
  const {createApp,createDatabase}=await import(pathToFileURL(join(dir,'server.mjs')));
  const report={variant:variant.name,kind:variant.kind,checks:[]};
  for(const check of checks) {
    const db=createDatabase(':memory:');const server=createApp(db).listen(0,'127.0.0.1');await once(server,'listening');
    const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(1800);const started=performance.now();
    try {await home(page,`http://127.0.0.1:${server.address().port}/`);await check.run(page);report.checks.push({id:check.id,status:'passed',duration_ms:Math.round(performance.now()-started)});}
    catch(e) {report.checks.push({id:check.id,status:'failed',duration_ms:Math.round(performance.now()-started),error:e.message.slice(0,1400)});}
    finally {await context.close();await new Promise(r=>server.close(r));db.close();}
  }
  results.push(report);console.log(variant.name,report.checks.map(c=>`${c.id}:${c.status}`).join(' '));
 }
} finally {await browser.close();}
const report={created_at:new Date().toISOString(),work,app,probe_sha256:createHash('sha256').update(await readFile(fileURLToPath(import.meta.url))).digest('hex'),expectations:checks.map(({run,...c})=>c),results};
await mkdir(dirname(output),{recursive:true});await writeFile(output,JSON.stringify(report,null,2)+'\n');
