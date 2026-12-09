import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {selectProjects,projectSummary,projectTerritories,budgetRows,budgetSummary,rubles} from '../economy-core.js';
import {billions,percent,budgetPage} from '../economy-ui.js';
const projects=[
  {id:'a',source_number:1,title:'Завод',investor:'ООО Тест',location_text:'Саратов, Татищевский',territories:['Город Саратов','Татищевский район'],start_year:2021,planned_end_year:2027,planned_jobs:20},
  {id:'b',source_number:2,title:'Ферма',investor:'Другой',location_text:'Энгельсский',territories:['Энгельсский район'],start_year:2024,planned_end_year:2026,planned_jobs:null},
  {id:'c',source_number:3,title:'Склад',investor:'Другой',location_text:'-',territories:[],start_year:2026,planned_end_year:2029,planned_jobs:0}
];
test('projects use municipal territories independently of the city filter',()=>{
  assert.deepEqual(selectProjects(projects,{district:'Татищевский район',city:'Энгельс'}).map(p=>p.id),['a']);
  assert.deepEqual(selectProjects(projects,{district:'__unknown'}).map(p=>p.id),['c']);
});
test('planned zero is known, missing jobs stay missing',()=>{
  const summary=projectSummary(projects);assert.equal(summary.plannedJobs,20);assert.equal(summary.jobsKnown,2);assert.equal(summary.jobsUnknown,1);
  assert.equal(selectProjects(projects,{jobsOnly:true}).length,2);
  assert.equal(projectSummary(selectProjects(projects,{query:'ничего'})).jobsKnown,0);
});
test('project filters and sorting use planned dates and preserve identities',()=>{
  assert.deepEqual(selectProjects(projects,{end:'2026'}).map(p=>p.id),['b']);
  assert.deepEqual(selectProjects(projects,{end:'2027-2028',query:'Тест'}).map(p=>p.id),['a']);
  assert.deepEqual(selectProjects(projects,{sort:'end'}).map(p=>p.id),['b','a','c']);
  assert.deepEqual(selectProjects(projects,{sort:'jobs'}).map(p=>p.id),['a','c','b']);
});
test('multi-territory chart includes a project in every source territory',()=>{
  assert.equal(projectTerritories(projects).reduce((sum,row)=>sum+row.count,0),3);
  assert.equal(projectSummary(projects).territories,3);
});
test('exact cents export does not round large totals or refund amounts',()=>{
  assert.equal(rubles(18782362460624),'187823624606.24');assert.equal(rubles(-6136227000),'-61362270.00');assert.equal(rubles(1),'0.01');
});
test('small nonzero budget amounts do not display as zero billions',()=>{
  assert.notEqual(billions(100),'0');assert.notEqual(billions(-100),'0');assert.equal(billions(0),'0');
});
test('percentage rounding suppresses negative zero and preserves negative shares',()=>{
  assert.equal(percent(-0.0000039),'0');assert.equal(percent(-0),'0');assert.equal(percent(0),'0');
  assert.equal(percent(-0.006),'-0,01');assert.equal(percent(-1.234),'-1,23');
  assert.equal(percent(1.234),'1,23');assert.equal(percent(-0.04,1),'0');
});
const root=new URL('../data/economy/',import.meta.url);
const manifest=JSON.parse(fs.readFileSync(new URL('manifest.json',root),'utf8'));
const economy=JSON.parse(fs.readFileSync(new URL(manifest.files['economy.json'].path,root),'utf8'));
test('income table keeps tiny refund amounts without rendering a negative zero percent',()=>{
  const ui={escape:String,fmt:String,icon:()=>'',metric:()=>'',sectionTitle:()=>'',note:()=>'',sourceLink:()=>''};
  const html=budgetPage(economy,{budgetTab:'income',budgetDetails:false},ui);
  const tinyRefund=economy.budget.income_groups.find(row=>row.amount_kopecks<0&&Math.abs(row.amount_kopecks/economy.budget.income_kopecks*100)<0.005);
  assert.ok(tinyRefund);assert.ok(html.includes(billions(tinyRefund.amount_kopecks)));
  assert.ok(html.includes('<td class="number">0%</td>'));assert.ok(!html.includes('>-0%</td>'));
});
test('real enacted budget reconciles without summing nested rows twice',()=>{
  const b=economy.budget,s=budgetSummary(b);
  assert.equal(b.expense_sections.length,14);assert.equal(s.deficit,b.deficit_kopecks);
  assert.equal(budgetRows(b).reduce((sum,row)=>sum+row.amount_kopecks,0),b.expenditure_kopecks);
  assert.equal(budgetRows(b,'income').reduce((sum,row)=>sum+row.amount_kopecks,0),b.income_kopecks);
  assert.ok(budgetRows(b,'expenses',true).length>14);
  for(const section of b.expense_sections)assert.equal(b.expense_subsections.filter(row=>row.section_code===section.section_code).reduce((sum,row)=>sum+row.amount_kopecks,0),section.amount_kopecks);
});
test('official indicators have source periods and unemployment is a level',()=>{
  assert.equal(economy.indicators.length,6);
  assert.ok(economy.indicators.every(row=>row.period&&row.source_url&&Number.isFinite(row.value)));
  const unemployment=economy.indicators.find(row=>row.id==='unemployment');assert.equal(unemployment.value_type,'rate');assert.equal(unemployment.value,1.5);
});
test('full register has unique records with traceable source rows',()=>{
  assert.equal(economy.projects.length,239);assert.equal(new Set(economy.projects.map(p=>p.id)).size,239);
  assert.equal(economy.projects.filter(p=>p.planned_jobs===null).length,96);
  assert.ok(economy.projects.every(p=>p.source_locator&&p.status_period==='III квартал 2026'&&p.organization_id===null));
});
test('Duhovnitsky district filter includes both projects under one canonical territory',()=>{
  assert.equal(selectProjects(economy.projects,{district:'Духовницкий район'}).length,2);
  assert.ok(economy.projects.every(p=>!p.territories.includes('Духовницкий')));
  assert.equal(projectSummary(economy.projects).territories,33);
});
