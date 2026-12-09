export const categories = {
  production: {label:'Производство', color:'#193fa7'},
  retail: {label:'Торговля', color:'#547dfa'},
  services: {label:'Услуги', color:'#9181d8'},
  food_services: {label:'Общепит', color:'#6bb9e9'},
  bank: {label:'Банки', color:'#273d73'},
  atm: {label:'Банкоматы', color:'#c4d0eb'}
};
export const normalize = value => String(value ?? '').toLocaleLowerCase('ru').replaceAll('ё','е').replace(/\s+/g,' ').trim();
export const cleanText = value => String(value ?? '').replace(/<[^>]*>/g,' ').replace(/&nbsp;|&#160;/g,' ').replace(/&quot;/g,'"').replace(/&amp;/g,'&').replace(/\s+/g,' ').trim();
export const median = values => {
  if (!values.length) return null;
  const sorted = [...values].sort((a,b)=>a-b), middle = Math.floor(sorted.length/2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle-1]+sorted[middle])/2;
};
export function salaryEligible(job) {
  return job.currency === 'RUB' && !(job.salary_quality_flags?.length) && Number.isFinite(job.salary_min) && job.salary_min > 0 && (job.salary_max == null || job.salary_max >= job.salary_min);
}
export function indexData(data) {
  data.orgById = new Map(data.organizations.map(row=>[row.id,row]));
  data.jobById = new Map(data.vacancies.map(row=>[row.id,row]));
  data.facilityById = new Map(data.facilities.map(row=>[row.id,row]));
  data.locationsByJob = new Map();
  for (const location of data.locations) {
    if (!data.locationsByJob.has(location.vacancy_id)) data.locationsByJob.set(location.vacancy_id, []);
    data.locationsByJob.get(location.vacancy_id).push(location);
  }
  for (const job of data.vacancies) job.search = normalize([job.job_name,job.employer_name,data.orgById.get(job.organization_id)?.inn,job.category,...(data.locationsByJob.get(job.id)??[]).map(l=>l.address)].join(' '));
  for (const facility of data.facilities) facility.search = normalize([facility.name,facility.address,facility.city,categories[facility.object_type]?.label].join(' '));
  return data;
}
export function selectData(data, filters={}) {
  const {city='', query='', category='', sphere='', salaryOnly=false, employment='', minimum=0} = filters;
  const q = normalize(query);
  const locationMatches = row => !city || (city === '__unknown' ? !row.city : row.city === city);
  const jobs = data.vacancies.filter(job => (!q || job.search.includes(q)) && (!sphere || job.category === sphere) && (!employment || job.employment === employment) && (!salaryOnly || salaryEligible(job)) && (!minimum || salaryEligible(job) && job.salary_min >= minimum) && (!city || (data.locationsByJob.get(job.id)??[]).some(locationMatches)));
  const jobIds = new Set(jobs.map(row=>row.id));
  const locations = data.locations.filter(row=>jobIds.has(row.vacancy_id) && locationMatches(row));
  const facilities = data.facilities.filter(row => (!q || row.search.includes(q)) && (!category || row.object_type === category) && locationMatches(row));
  const orgCounts = new Map();
  for (const job of jobs) orgCounts.set(job.organization_id,(orgCounts.get(job.organization_id)??0)+1);
  const organizations = data.organizations.filter(row=>orgCounts.has(row.id)).map(row=>({...row,filtered_count:orgCounts.get(row.id)})).sort((a,b)=>b.filtered_count-a.filtered_count || String(a.name).localeCompare(String(b.name),'ru'));
  return {jobs,locations,facilities,organizations};
}
export function groupCounts(rows, value, limit=6) {
  const counts = new Map();
  for (const row of rows) {const key = value(row) || 'Не указано'; counts.set(key,(counts.get(key)??0)+1);}
  return [...counts].map(([label,count])=>({label,count})).sort((a,b)=>b.count-a.count || a.label.localeCompare(b.label,'ru')).slice(0,limit);
}
export function summarize(selection) {
  const salaryJobs = selection.jobs.filter(salaryEligible);
  const mappable = new Set(selection.locations.filter(row=>row.coordinate_status==='source_unverified').map(row=>row.vacancy_id));
  return {jobs:selection.jobs.length, organizations:selection.organizations.length, facilities:selection.facilities.length, median:median(salaryJobs.map(row=>row.salary_min)), salarySample:salaryJobs.length, mappable:mappable.size, unmapped:selection.jobs.length-mappable.size};
}
export function salaryBins(jobs) {
  const ranges = [[0,30000,'До 30 тыс.'],[30000,50000,'30–50 тыс.'],[50000,80000,'50–80 тыс.'],[80000,120000,'80–120 тыс.'],[120000,Infinity,'От 120 тыс.']];
  return ranges.map(([low,high,label])=>({label,count:jobs.filter(job=>salaryEligible(job)&&job.salary_min>=low&&job.salary_min<high).length}));
}
export function csv(rows) {
  const quote = value => '"'+String(value??'').replaceAll('"','""')+'"';
  const safe = value => {const text=String(value??'');return !/^-?\d+(?:\.\d+)?$/.test(text)&&/^\s*[=+@-]/.test(text) ? "'"+text : value;};
  return '\uFEFF'+rows.map(row=>row.map(value=>quote(safe(value))).join(';')).join('\r\n');
}
