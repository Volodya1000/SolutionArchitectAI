const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium,expect}=require(path.join(process.cwd(),'frontend/node_modules/@playwright/test'));
(async()=>{
 const record=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
 const answer=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
 const label=process.argv[4] || 'owned-C-answer-99b91a5';
 const dir='docs/technical/evidence/pilot-P04/continuation-2026-12-13/ui';
 const browser=await chromium.launch({headless:true});
 const page=await browser.newPage({baseURL:'http://127.0.0.1:5174',viewport:{width:1440,height:900}});
 try {
  await page.goto(`/tasks/${record.task.task_id}/questions?run=${record.run_id}&questions=all&question=${answer.decision.question_id}`);
  const decision=page.locator(`#decision-${answer.decision.decision_id}`);
  await expect(decision).toContainText(answer.decision.text);
  await expect(decision).toContainText(answer.decision.author);
  await expect(decision.locator('time')).toHaveAttribute('datetime',answer.decision.created_at);
  await expect(page.getByRole('heading').filter({hasText:'Какое из противоречащих исходных условий'})).toContainText('Регламент склада');
  await page.screenshot({path:`${dir}/${label}.png`});
  await page.reload();
  await expect(decision).toContainText(answer.decision.text);
  await expect(decision.locator('time')).toHaveAttribute('datetime',answer.decision.created_at);
  await page.screenshot({path:`${dir}/${label}-reloaded.png`});
  fs.writeFileSync(`${dir}/${label}.json`,JSON.stringify({application_sha:'99b91a55c688c099fb599ad921f52e02b5d5a501',run_id:record.run_id,decision_id:answer.decision.decision_id,author:answer.decision.author,created_at:answer.decision.created_at,answer:answer.decision.text,reload:true,human_locations:true,browser:browser.version()},null,2));
  console.log('Actual saved C answer, author, timestamp, human source titles and reload passed');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
