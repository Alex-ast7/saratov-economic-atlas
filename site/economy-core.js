import {normalize} from './core.js';

export function selectProjects(projects,{query='',district='',end='',jobsOnly=false,sort='source'}={}) {
  const q=normalize(query);
  const selected=projects.filter(project=>(!q||normalize([project.title,project.investor,project.location_text].join(' ')).includes(q))&&(!district||(district==='__unknown'?!project.territories.length:project.territories.includes(district)))&&(!end||end==='2026'&&project.planned_end_year<=2026||end==='2027-2028'&&project.planned_end_year>=2027&&project.planned_end_year<=2028||end==='2029'&&project.planned_end_year>=2029)&&(!jobsOnly||project.planned_jobs!==null));
  return selected.sort((a,b)=>sort==='jobs'?(b.planned_jobs??-1)-(a.planned_jobs??-1):sort==='end'?a.planned_end_year-b.planned_end_year||a.source_number-b.source_number:a.source_number-b.source_number);
}

export function projectSummary(projects) {
  const known=projects.filter(row=>row.planned_jobs!==null);
  return {projects:projects.length,plannedJobs:known.reduce((sum,row)=>sum+row.planned_jobs,0),jobsKnown:known.length,jobsUnknown:projects.length-known.length,territories:new Set(projects.flatMap(row=>row.territories)).size};
}

export function projectTerritories(projects,limit=7) {
  const counts=new Map();
  for(const project of projects) for(const territory of project.territories) counts.set(territory,(counts.get(territory)??0)+1);
  return [...counts].map(([label,count])=>({label,count})).sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label,'ru')).slice(0,limit);
}

export function budgetSummary(budget) {
  const social=budget.expense_sections.filter(row=>['07','08','09','10','11'].includes(row.section_code)).reduce((sum,row)=>sum+row.amount_kopecks,0);
  return {income:budget.income_kopecks,expenditure:budget.expenditure_kopecks,deficit:budget.expenditure_kopecks-budget.income_kopecks,social,socialShare:budget.expenditure_kopecks?social/budget.expenditure_kopecks*100:null};
}

export function budgetRows(budget,tab='expenses',details=false) {
  if(tab==='income') return budget.income_groups.map(row=>({...row,level:'group'}));
  return budget.expense_sections.flatMap(section=>[{...section,level:'section'},...(details?budget.expense_subsections.filter(row=>row.section_code===section.section_code).map(row=>({...row,level:'subsection'})):[])]);
}

export function rubles(kopecks) {
  const amount=BigInt(kopecks), sign=amount<0n?'-':'', absolute=amount<0n?-amount:amount;
  return sign+(absolute/100n).toString()+'.'+(absolute%100n).toString().padStart(2,'0');
}
