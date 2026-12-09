import test from 'node:test';
import assert from 'node:assert/strict';
import {indexData,selectData,summarize,median,salaryEligible,salaryBins,csv,normalize} from '../core.js';

const fixture = () => indexData({
  organizations:[{id:'a',name:'Тест',inn:'123',aliases:[]},{id:'b',name:'Другой',aliases:[]}],
  vacancies:[
    {id:'j1',organization_id:'a',job_name:'Инженер',employer_name:'Тест',currency:'RUB',salary_min:40000,salary_max:60000,salary_quality_flags:[],category:'Промышленность'},
    {id:'j2',organization_id:'a',job_name:'Слесарь',employer_name:'Тест',currency:'RUB',salary_min:80000,salary_max:70000,salary_quality_flags:['inverted_range']},
    {id:'j3',organization_id:'b',job_name:'Учитель',employer_name:'Другой',currency:'RUB',salary_min:60000,salary_max:60000,salary_quality_flags:[]}
  ],
  locations:[
    {id:'l1',vacancy_id:'j1',organization_id:'a',city:'Энгельс',address:'Энгельс, ул. Ленина',coordinate_status:'source_unverified'},
    {id:'l2',vacancy_id:'j1',organization_id:'a',city:'Саратов',coordinate_status:'source_unverified'},
    {id:'l3',vacancy_id:'j2',organization_id:'a',city:'Энгельс',coordinate_status:'missing'},
    {id:'l4',vacancy_id:'j3',organization_id:'b',city:null,coordinate_status:'missing'}
  ],
  facilities:[{id:'f1',name:'Мастерская',object_type:'services',city:'Энгельс'},{id:'f2',name:'Завод',object_type:'production',city:null}]
});
test('city selection preserves jobs without coordinates and all-location identities',()=>{
  const result=selectData(fixture(),{city:'Энгельс'});
  assert.equal(result.jobs.length,2);assert.equal(result.locations.length,2);
  assert.equal(result.facilities.length,1);assert.equal(result.organizations[0].filtered_count,2);
  assert.deepEqual(summarize(result),{jobs:2,organizations:1,facilities:1,median:40000,salarySample:1,mappable:1,unmapped:1});
});
test('mappable counter counts announcements once for multiple addresses',()=>{
  const result=summarize(selectData(fixture()));assert.equal(result.mappable,1);assert.equal(result.unmapped,2);
});
test('unknown city filter does not assign facilities to a nearby city',()=>{
  const result=selectData(fixture(),{city:'__unknown'});assert.deepEqual(result.jobs.map(j=>j.id),['j3']);assert.deepEqual(result.facilities.map(f=>f.id),['f2']);
});
test('search supports employer identity, profession and Russian ё',()=>{
  assert.equal(selectData(fixture(),{query:'123'}).jobs.length,2);
  assert.equal(selectData(fixture(),{query:'инженер'}).jobs.length,1);
  assert.equal(selectData(fixture(),{query:'учитель'}).organizations[0].id,'b');
  assert.equal(normalize('  ПятЁрочка '),'пятерочка');
});
test('object category does not silently filter the labor source',()=>{
  const result=selectData(fixture(),{category:'production'});assert.equal(result.facilities.length,1);assert.equal(result.jobs.length,3);
});
test('salary calculations exclude source anomalies, zero and unknown currencies',()=>{
  const data=fixture();assert.equal(summarize(selectData(data)).median,50000);
  assert.equal(salaryEligible({...data.vacancies[0],salary_min:0}),false);
  assert.equal(salaryEligible({...data.vacancies[0],currency:'USD'}),false);
  assert.equal(selectData(data,{minimum:50000}).jobs.length,1);
  assert.equal(selectData(data,{salaryOnly:true}).jobs.length,2);
  assert.equal(salaryBins(data.vacancies).reduce((s,row)=>s+row.count,0),2);
});
test('median does not manufacture values for an empty set',()=>{
  assert.equal(median([]),null);assert.equal(median([100,30,50]),50);assert.equal(median([30,100]),65);
});
test('empty filters produce consistent zero counters',()=>{
  const result=summarize(selectData(fixture(),{query:'ничегонет'}));
  assert.equal(result.jobs,0);assert.equal(result.organizations,0);assert.equal(result.facilities,0);assert.equal(result.median,null);
});
test('CSV handles quoting, newlines and spreadsheet formula injection',()=>{
  const result=csv([['=2+2','a"b','line\nnext'],['Обычный',null,42]]);
  assert.ok(result.startsWith('\uFEFF'));assert.ok(result.includes('"\'=2+2"'));assert.ok(result.includes('"a""b"'));assert.ok(result.includes('"line\nnext"'));assert.ok(result.endsWith('"Обычный";"";"42"'));
  assert.equal(csv([['-61362270.00',-1,' =2+2']]),'\uFEFF"-61362270.00";"-1";"\' =2+2"');
});
