const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require(path.join(process.cwd(),'frontend/node_modules/@playwright/test'));
(async()=>{
 const baseline=JSON.parse(fs.readFileSync('docs/technical/evidence/pilot-P04/results/baseline-B.json','utf8'));
 const run={...baseline.run,id:'11111111-1111-4111-8111-111111111111',status:'completed',requirements:Array.from({length:20},(_,index)=>({...baseline.run.requirements[0],id:`00000000-0000-4000-8000-${String(index+1).padStart(12,'0')}`,normalized_text:`Проверка строки ${index+1}. ${baseline.run.requirements[0].normalized_text}`,sources:[baseline.run.requirements[0].sources[0]]}))};
 const browser=await chromium.launch({headless:true});const page=await browser.newPage({viewport:{width:1440,height:900}});const requests=[];page.on('console',msg=>console.log('BROWSER',msg.type(),msg.text()));page.on('pageerror',error=>console.log('PAGEERROR',error.message));
 try{
 await page.route('**/api/**',route=>{const req=route.request();if(!new URL(req.url()).pathname.startsWith('/api/'))return route.continue();requests.push(req.method()+' '+new URL(req.url()).pathname);const pathname=new URL(req.url()).pathname;let data=run;if(pathname.endsWith('/history'))data={items:[run],has_more:false};else if(pathname.endsWith('/clarifications'))data={run_id:run.id,history_id:'22222222-2222-4222-8222-222222222222',cycle:0,initialized:false,resume_pending:false,resume_version:0,metadata:null,questions:[],decisions:[],risks:[],requirements:[],completed_cycles:[],conflict_assessments:[]};return route.fulfill({contentType:'application/json',body:JSON.stringify(data)});});
 await page.goto('http://127.0.0.1:5186/.build/scroll-review.html');
 const target='00000000-0000-4000-8000-000000000005';
 try{await page.locator('#requirement-'+target).waitFor({timeout:10000});}catch(error){await page.screenshot({path:'.build/p04-review/scroll-load-error.png'});console.log(await page.locator('body').innerText());throw error;}await page.evaluate(()=>document.fonts.ready);
 const before=await page.evaluate(()=>{const register=document.querySelector('[data-source-register]');const content=document.querySelector('.workspace-content');register.scrollTop=250;content.scrollTop=120;return {registerTop:register.scrollTop,contentTop:content.scrollTop,registerMax:register.scrollHeight-register.clientHeight,contentMax:content.scrollHeight-content.clientHeight};});
 await page.screenshot({path:'.build/p04-review/scroll-before.png'});
 await page.evaluate(()=>{window.__reviewPhase='opening-source';window.__scrollCalls=[];const original=Element.prototype.scrollIntoView;Element.prototype.scrollIntoView=function(...args){window.__scrollCalls.push({phase:window.__reviewPhase,id:this.id,registerTop:document.querySelector('[data-source-register]')?.scrollTop,contentTop:document.querySelector('.workspace-content')?.scrollTop});return original.apply(this,args);};});
 await page.locator('#requirement-'+target+' a').first().evaluate(el=>el.click());
 const stored=await page.evaluate(()=>Object.fromEntries(Object.entries(sessionStorage).filter(([key])=>key.startsWith('source-return:'))));
 await page.evaluate(()=>{window.__reviewPhase='returning';});await page.getByRole('link',{name:'Вернуться к требованию'}).click();
 await page.locator('#requirement-'+target+'[aria-selected=true]').waitFor();
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const after=await page.evaluate(()=>{const register=document.querySelector('[data-source-register]');const content=document.querySelector('.workspace-content');return {registerTop:register.scrollTop,contentTop:content.scrollTop};});
 await page.screenshot({path:'.build/p04-review/scroll-after.png'});
 const result={head:'c5c434ee9c75cb5c11842eb70dd42f96f8baf411',browser:browser.version(),fixture:'Real Requirements/RunResult/SourceLink/SourceReturnLink and production CSS; fixed 800/300 scroll containers; API fixtures only, no backend or LLM.',before,stored,after,scrollCalls:await page.evaluate(()=>window.__scrollCalls),requests};fs.writeFileSync('.build/p04-review/scroll-repro.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify(result));
 assert.equal(after.registerTop,before.registerTop,'Register scroll position must survive source return');assert.equal(after.contentTop,before.contentTop,'Workspace scroll position must survive source return');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
