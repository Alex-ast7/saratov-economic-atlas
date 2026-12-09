import {categories, cleanText, normalize, indexData, selectData, summarize, groupCounts, salaryBins, salaryEligible, csv} from './core.js';
import {indicatorsPanel,budgetPage,investmentsPage,projectDetail,economySources} from './economy-ui.js';
import {selectProjects,budgetRows,rubles} from './economy-core.js';
import {donutChart,regionIllustration} from './charts.js';

const $ = selector => document.querySelector(selector);
const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const fmt = value => new Intl.NumberFormat('ru-RU',{maximumFractionDigits:0}).format(value);
const money = value => value == null ? 'Нет данных' : `${fmt(value)} ₽`;
const date = value => value && Number.isFinite(new Date(value).getTime()) ? new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'short',year:'numeric'}).format(new Date(value)) : 'Не указана';
const url = value => {try {const parsed = new URL(value); return ['https:','http:'].includes(parsed.protocol) ? escape(parsed.href) : '#';} catch {return '#';}};
const paths = {
  overview:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  map:'<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3Z"/><path d="M9 3v15m6-12v15"/>',
  labor:'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 12a22 22 0 0 0 18 0M10 12h4v4h-4z"/>',
  budget:'<path d="M3 8h18L12 3ZM5 10v8m7-8v8m7-8v8M3 21h18"/>',
  investments:'<path d="M4 20V4m0 16h16M8 15l4-5 4 2 5-7"/>',
  sources:'<path d="m12 3 9 5-9 5-9-5Zm-9 9 9 5 9-5m-18 5 9 5 9-5"/>',
  search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  pin:'<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  building:'<path d="M3 21h18M5 21V7l7-4 7 4v14M9 9h1m4 0h1M9 13h1m4 0h1m-4 8v-4h4v4"/>',
  download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>',
  external:'<path d="M14 3h7v7m0-7-11 11M10 3H3v18h18v-7"/>',
  close:'<path d="m6 6 12 12M6 18 18 6"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
  target:'<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 1v4m0 14v4M1 12h4m14 0h4"/>',
  coin:'<circle cx="12" cy="12" r="9"/><path d="M9 18V6h5a4 4 0 0 1 0 8H7m0 3h8"/>'
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths[name]??paths.sources}</svg>`;
const nav = [{id:'overview',label:'Обзор области'},{id:'map',label:'Карта и предприятия'},{id:'labor',label:'Рынок труда'},{id:'budget',label:'Бюджет'},{id:'investments',label:'Инвестиции'},{id:'sources',label:'Данные и методика'}];
const descriptions = {
  overview:['ЭКОНОМИКА РЕГИОНА','Саратовская область','Предприятия, рабочие места и экономические связи — на одной карте.'],
  map:['ЭКОНОМИЧЕСКАЯ ГЕОГРАФИЯ','Карта и предприятия','Исследуйте объекты региона и работодателей, которые ищут сотрудников.'],
  labor:['СПРОС НА СОТРУДНИКОВ','Рынок труда','Какие специалисты нужны региону и какие условия предлагают работодатели.'],
  budget:['ГОСУДАРСТВЕННЫЕ ФИНАНСЫ','Бюджет области','Фактические доходы, расходы и структура областного бюджета за полный 2025 год.'],
  investments:['РАЗВИТИЕ РЕГИОНА','Инвестиции','Проекты, территории и плановые рабочие места из официального реестра.'],
  sources:['ПРОВЕРЯЕМОСТЬ ИССЛЕДОВАНИЯ','Данные и методика','Откуда взяты данные, что они показывают и где заканчивается их точность.']
};
let data, selection, map, mapLayer, mapCenter, mapZoom, mapFocus, toastTimer;
const detailCache = new Map();
const state = {page:'overview',city:'',query:'',category:'',sphere:'',salaryOnly:false,employment:'',minimum:0,catalog:'organizations',mapMode:'facilities',tablePage:1,sort:'recent',budgetTab:'expenses',budgetDetails:false,projectDistrict:'',projectEnd:'',projectJobsOnly:false,projectSort:'source'};
const pageSize = 20;

function currentSelection() {
  return selectData(data,{city:state.city,query:state.query,...(state.page==='map'?{category:state.category}:{}),...(state.page==='labor'?{sphere:state.sphere,salaryOnly:state.salaryOnly,employment:state.employment,minimum:state.minimum}:{})});
}
const note = (text,more=true) => `<div class="data-note">${icon('info')}<span>${text}${more?' <a href="#sources">Методика и ограничения</a>':''}</span></div>`;
const sectionTitle = (title,subtitle='',action='') => `<div class="section-heading"><div><h2>${title}</h2>${subtitle?`<p class="section-subtitle">${subtitle}</p>`:''}</div>${action}</div>`;
const sourceLink = (href,label='Открыть источник') => `<a class="button" href="${url(href)}" target="_blank" rel="noopener noreferrer">${icon('external')}${label}</a>`;
const option = (value,label,selected) => `<option value="${escape(value)}"${value===selected?' selected':''}>${escape(label)}</option>`;
const empty = (label='Ничего не найдено',description='Попробуйте изменить запрос или сбросить фильтры.') => `<div class="empty">${icon('search')}<h3>${label}</h3><p>${description}</p><button class="button" data-action="reset">Сбросить фильтры</button></div>`;
function metric(label,value,caption,ico,suffix='') {return `<div class="metric"><div class="metric-top"><span>${label}</span><span class="metric-icon">${icon(ico)}</span></div><div class="metric-value">${value}<small>${suffix}</small></div><div class="metric-caption">${caption}</div></div>`;}
function metrics(kind='overview') {
  const s=summarize(selection);
  if(kind==='labor') return `<div class="metrics">${metric('Вакансии',fmt(s.jobs),'Объявления в текущей выборке','labor')}${metric('Работодатели',fmt(s.organizations),'Есть объявления в выборке','building')}${metric('Медиана «от»',s.median==null?'—':fmt(s.median),`Нижняя граница · ${fmt(s.salarySample)} объявл.`,'coin',s.median==null?'':'₽')}${metric('Доступны на карте',fmt(s.mappable),`${fmt(s.unmapped)} — без точки на карте`,'map')}</div>`;
  return `<div class="metrics">${metric('Экономические объекты',fmt(s.facilities),'Выбранные категории OpenStreetMap','map')}${metric('Работодатели',fmt(s.organizations),'По объявлениям «Работы России»','building')}${metric('Открытые вакансии',fmt(s.jobs),'Объявления одного источника','labor')}${metric('Медиана предложения «от»',s.median==null?'—':fmt(s.median),`Нижняя граница · ${fmt(s.salarySample)} объявл.`,'coin',s.median==null?'':'₽')}</div>`;
}
function bars(items,color='#4f75e8') {
  const max=Math.max(...items.map(row=>row.count),1);
  return items.length?`<div class="rank-bars">${items.map(row=>`<div class="rank-bar"><div class="bar-label"><span title="${escape(row.label)}">${escape(row.label)}</span><b>${fmt(row.count)}</b></div><div class="bar-track"><span style="width:${row.count/max*100}%;background:${color}"></span></div></div>`).join('')}</div>`:'<div class="empty"><p>Нет данных в этой выборке.</p></div>';
}
function mapPanel(expanded=false) {
  const count=state.mapMode==='facilities'?selection.facilities.length:selection.locations.filter(row=>row.coordinate_status==='source_unverified').length;
  return `<section class="panel map-panel">${sectionTitle('Экономика на карте',state.mapMode==='facilities'?'Объекты производства, торговли и услуг':'Указанные в объявлениях места работы',expanded?'':`<a class="button" href="#map">Открыть карту</a>`)}<div class="map-container${expanded?' expanded':''}"><div id="map" class="map" role="region" aria-label="Интерактивная карта экономических объектов Саратовской области"></div><div class="map-controls"><div class="segmented" aria-label="Слой карты"><button type="button" data-map-mode="facilities" class="${state.mapMode==='facilities'?'active':''}" aria-pressed="${state.mapMode==='facilities'}">Объекты OSM</button><button type="button" data-map-mode="vacancies" class="${state.mapMode==='vacancies'?'active':''}" aria-pressed="${state.mapMode==='vacancies'}">Места работы</button></div></div><span class="map-status" id="map-status">В выборке ${fmt(count)} ${state.mapMode==='facilities'?'объектов':'мест работы'}</span><button class="icon-button map-reset" data-action="map-reset" title="Показать всю область" aria-label="Показать всю область">${icon('target')}</button></div><div class="map-legend">${state.mapMode==='facilities'?Object.entries(categories).map(([key,cat])=>`<span class="legend-item"><i class="legend-dot" style="background:${cat.color}"></i>${cat.label}</span>`).join(''):'<span class="legend-item"><i class="legend-dot" style="background:#168b7a"></i>Место работы из объявления</span><span>Координаты источника не проверены на местности</span>'}</div></section>`;
}
function categoryPanel() {
  const total=selection.facilities.length;
  const counts=new Map(groupCounts(selection.facilities,row=>row.object_type,20).map(row=>[row.label,row.count]));
  const chart=donutChart(Object.entries(categories).map(([key,cat])=>({label:cat.label,color:cat.color,value:counts.get(key)??0})),{value:fmt(total),label:'объектов OSM',ariaLabel:'Выбранные объекты OSM по категориям',id:'osm-categories'});
  return `<section class="panel">${sectionTitle('Структура объектов','Выбранные категории OpenStreetMap')}${chart}<div class="category-list">${Object.entries(categories).map(([key,cat])=>`<button class="category-row" data-category="${key}"><i class="legend-dot" style="background:${cat.color}"></i><span class="category-name">${cat.label}<div class="category-bar"><span style="width:${total?(counts.get(key)??0)/total*100:0}%;background:${cat.color}"></span></div></span><strong>${fmt(counts.get(key)??0)}</strong></button>`).join('')}</div><div class="aside-note"><strong>Объект на карте ≠ юридическое лицо.</strong><br>Одна организация может иметь несколько площадок. Охват OSM различается по категориям.</div></section>`;
}
function shortName(name) {
  let text=cleanText(name||'Без названия');
  return text.replace(/^ФИЛИАЛ ПУБЛИЧНОГО АКЦИОНЕРНОГО ОБЩЕСТВА /i,'Филиал ПАО ').replace(/^ОБЩЕСТВО С ОГРАНИЧЕННОЙ ОТВЕТСТВЕННОСТЬЮ /i,'ООО ').replace(/^ГОСУДАРСТВЕННОЕ УЧРЕЖДЕНИЕ ЗДРАВООХРАНЕНИЯ /i,'ГУЗ ');
}
function companyCell(org) {
  const name=shortName(org.name), monogram=name.replace(/^(ООО|АО|ПАО|ИП)\s*[«"']?\s*/i,'').slice(0,2).toLocaleUpperCase('ru');
  return `<div class="company-cell"><span class="employer-monogram" aria-hidden="true">${escape(monogram)}</span><div><button class="cell-name" data-org="${escape(org.id)}" title="${escape(org.name)}">${escape(name)}</button><div class="cell-secondary">${org.inn?'ИНН '+escape(org.inn):'Идентификатор источника'}</div></div></div>`;
}
function overview() {
  const top=selection.organizations.slice(0,5);
  return `${metrics()}<div class="overview-grid">${mapPanel()}${categoryPanel()}</div>${indicatorsPanel(data.economy,economyUI)}<div class="lower-grid"><section class="panel">${sectionTitle('Работодатели с наибольшим спросом','По числу собранных объявлений',`<button class="text-button" data-action="catalog">Весь каталог</button>`)}${top.length?`<div class="table-wrap"><table class="compact"><thead><tr><th>Работодатель</th><th class="number">Вакансии</th></tr></thead><tbody>${top.map(org=>`<tr class="clickable"><td>${companyCell(org)}</td><td class="number"><b>${fmt(org.filtered_count)}</b></td></tr>`).join('')}</tbody></table></div>`:empty()}</section><section class="panel">${sectionTitle('Где нужны сотрудники','Сферы вакансий · число объявлений',`<a class="text-button" href="#labor">Рынок труда</a>`)}${bars(groupCounts(selection.jobs,row=>row.category,5))}</section></div>`;
}
function pagination(total) {
  const pages=Math.max(1,Math.ceil(total/pageSize));state.tablePage=Math.min(state.tablePage,pages);
  const start=total?(state.tablePage-1)*pageSize+1:0, end=Math.min(total,state.tablePage*pageSize);
  return `<div class="pagination"><span>${fmt(start)}–${fmt(end)} из ${fmt(total)}</span><div class="pagination-controls"><button class="button" data-page="${state.tablePage-1}"${state.tablePage<=1?' disabled':''}>Назад</button><span class="page-position">${state.tablePage} / ${pages}</span><button class="button" data-page="${state.tablePage+1}"${state.tablePage>=pages?' disabled':''}>Далее</button></div></div>`;
}
const pageRows = rows => rows.slice((state.tablePage-1)*pageSize,state.tablePage*pageSize);
function organizationCities(orgId) {
  return [...new Set(selection.locations.filter(row=>row.organization_id===orgId).map(row=>row.city).filter(Boolean))];
}
function catalog() {
  const isOrg=state.catalog==='organizations';
  const rows=isOrg?selection.organizations:[...selection.facilities].sort((a,b)=>(!a.name)-(!b.name)||String(a.name).localeCompare(String(b.name),'ru'));
  const pager=pagination(rows.length);
  return `${mapPanel(true)}<div class="section-toolbar"><div class="toolbar-left"><div class="segmented" aria-label="Тип каталога"><button data-catalog="organizations" class="${isOrg?'active':''}" aria-pressed="${isOrg}">Работодатели <span>${fmt(selection.organizations.length)}</span></button><button data-catalog="facilities" class="${!isOrg?'active':''}" aria-pressed="${!isOrg}">Объекты OSM <span>${fmt(selection.facilities.length)}</span></button></div></div><div class="toolbar-right">${!isOrg?`<select class="filter-select" id="category" aria-label="Категория объектов">${option('','Все категории',state.category)}${Object.entries(categories).map(([key,cat])=>option(key,cat.label,state.category)).join('')}</select>`:''}<button class="button" data-action="export-catalog">${icon('download')}Скачать CSV</button></div></div><section class="panel" id="catalog-table">${rows.length?`<div class="table-wrap"><table><thead><tr>${isOrg?'<th>Работодатель</th><th>Города в объявлениях</th><th class="number">Вакансии</th><th class="mobile-hide">Источник</th>':'<th>Объект</th><th>Категория</th><th>Адрес / город</th><th class="mobile-hide">Источник</th>'}</tr></thead><tbody>${pageRows(rows).map(row=>isOrg?`<tr class="clickable"><td>${companyCell(row)}</td><td>${escape(organizationCities(row.id).slice(0,3).join(', ')||'Не указан')}${organizationCities(row.id).length>3?'<span class="cell-secondary">И другие</span>':''}</td><td class="number"><span class="badge">${fmt(row.filtered_count)}</span></td><td class="mobile-hide"><span class="cell-secondary">Работа России</span></td></tr>`:`<tr class="clickable"><td><button class="cell-name" data-facility="${escape(row.id)}">${escape(row.name||'Без названия')}</button><div class="cell-secondary">${escape(row.id)}</div></td><td><span class="legend-item"><i class="legend-dot" style="background:${categories[row.object_type]?.color}"></i>${escape(categories[row.object_type]?.label??row.object_type)}</span></td><td>${escape(row.address||row.city||'В источнике не указан')}</td><td class="mobile-hide"><span class="cell-secondary">OpenStreetMap</span></td></tr>`).join('')}</tbody></table></div>${pager}`:empty()}</section>${!isOrg?`<div style="height:17px"></div>${note('Каталог содержит выбранные объекты OSM. Название и точка на карте не подтверждают действующий статус предприятия; центры полигонов могут быть приблизительными.')}`:''}`;
}
function jobSalary(job) {
  const lo=job.salary_min, hi=job.salary_max;
  if(job.salary_quality_flags?.length) return `<span class="salary-cell">${escape(job.salary_text||'Требует проверки')}<small>Аномалия в исходных границах</small></span>`;
  let salary=job.salary_text;
  if(lo>0&&hi>lo) salary=`${fmt(lo)}–${fmt(hi)} ₽`;
  else if(lo>0) salary=`от ${fmt(lo)} ₽`;
  else if(hi>0) salary=`до ${fmt(hi)} ₽`;
  return `<span class="salary-cell">${escape(salary||'Не указана')}</span>`;
}
function sortedJobs() {
  return [...selection.jobs].sort((a,b)=>state.sort==='salary'?(salaryEligible(b)?b.salary_min:-1)-(salaryEligible(a)?a.salary_min:-1):state.sort==='name'?String(a.job_name).localeCompare(String(b.job_name),'ru'):String(b.modified_at??'').localeCompare(String(a.modified_at??'')));
}
function labor() {
  const bins=salaryBins(selection.jobs), max=Math.max(...bins.map(row=>row.count),1);
  const spheres=[...new Set(data.vacancies.map(row=>row.category).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ru'));
  const employments=[...new Set(data.vacancies.map(row=>row.employment).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ru'));
  const jobs=sortedJobs(), pager=pagination(jobs.length);
  return `<div class="local-filters"><select class="filter-select" id="sphere" aria-label="Сфера вакансии">${option('','Все сферы',state.sphere)}${spheres.map(value=>option(value,value,state.sphere)).join('')}</select><select class="filter-select" id="employment" aria-label="Занятость">${option('','Любая занятость',state.employment)}${employments.map(value=>option(value,value,state.employment)).join('')}</select><select class="filter-select" id="minimum" aria-label="Минимальное предложение от">${[[0,'Любая зарплата'],[30000,'От 30 000 ₽'],[50000,'От 50 000 ₽'],[80000,'От 80 000 ₽'],[120000,'От 120 000 ₽']].map(([value,label])=>option(String(value),label,String(state.minimum))).join('')}</select><label class="check-filter"><input type="checkbox" id="salary-only"${state.salaryOnly?' checked':''}>Без аномалий зарплаты</label></div>${metrics('labor')}<div class="labor-charts"><section class="panel">${sectionTitle('Зарплатные предложения','Нижняя граница, тыс. ₽')}<div class="histogram" role="img" aria-label="${escape(bins.map(row=>`${row.label}: ${row.count}`).join('; '))}">${bins.map(row=>`<div class="histogram-column"><span class="histogram-value">${fmt(row.count)}</span><div class="histogram-bar" style="height:${row.count/max*100}%"></div><span class="histogram-label">${row.label.replace(" тыс.","")}</span></div>`).join('')}</div><p class="chart-footnote">Положительная граница «от», RUB, без аномалий. Период выплаты отдельно не нормализован.</p></section><section class="panel">${sectionTitle('Востребованные профессии','Должности из объявлений')}${bars(groupCounts(selection.jobs,row=>cleanText(row.job_name),5),'#6688e0')}</section><section class="panel">${sectionTitle('Условия работы','Графики · число объявлений')}${bars(groupCounts(selection.jobs,row=>row.schedule,5),'#859bba')}</section></div><section class="panel" id="jobs-table"><div class="section-toolbar"><div><h2>Вакансии региона</h2><p class="section-subtitle">${fmt(jobs.length)} объявлений по выбранным условиям</p></div><div class="toolbar-right"><select class="filter-select" id="sort" aria-label="Сортировка вакансий">${option('recent','Сначала обновлённые',state.sort)}${option('salary','По предложению «от»',state.sort)}${option('name','По названию',state.sort)}</select><button class="button" data-action="export-jobs">${icon('download')}CSV</button></div></div>${jobs.length?`<div class="table-wrap"><table><thead><tr><th>Должность / работодатель</th><th>Предложение</th><th>Город</th><th class="mobile-hide">Занятость</th><th class="mobile-hide">Обновлено</th></tr></thead><tbody>${pageRows(jobs).map(job=>{const cities=[...new Set((data.locationsByJob.get(job.id)??[]).map(l=>l.city).filter(Boolean))];return `<tr class="clickable"><td><button class="cell-name" data-job="${escape(job.id)}">${escape(job.job_name||'Должность не указана')}</button><div class="cell-secondary">${escape(shortName(job.employer_name))}</div></td><td>${jobSalary(job)}</td><td>${escape(cities.join(', ')||'Не указан')}</td><td class="mobile-hide">${escape(job.employment||'Не указана')}</td><td class="mobile-hide"><span class="cell-secondary">${date(job.modified_at)}</span></td></tr>`;}).join('')}</tbody></table></div>${pager}`:empty()}</section><div style="height:17px"></div>${note('<strong>Как читать показатели.</strong> Считаются объявления, а не все рабочие места региона. Медиана — середина нижних зарплатных границ без аномалий. Это не фактическая средняя зарплата. Объявления без координат остаются в таблице.')}`;
}
function sources() {
  const s=data.manifest.summary;
  return `<div class="source-grid"><section class="panel source-card"><div class="source-title-icon">${icon('labor')}</div><h2>Работа России</h2><p>Работодатели, вакансии, предлагаемые условия и указанные места работы.</p><dl class="definition-list"><div><dt>Уникальные объявления</dt><dd>${fmt(s.vacancies)}</dd></div></dl><p>Сохранено 74 страницы. Получено 7 374 строки, удалено 14 повторов.</p>${sourceLink('https://trudvsem.ru/','Портал «Работа России»')}${sourceLink('https://opendata.trudvsem.ru/api/v1/vacancies/region/6400000000000','Открытый API')}</section><section class="panel source-card"><div class="source-title-icon">${icon('map')}</div><h2>OpenStreetMap</h2><p>Производство, торговля, услуги, общепит, банковские объекты и банкоматы.</p><dl class="definition-list"><div><dt>Объекты карты</dt><dd>${fmt(s.osm_facilities)}</dd></div><div><dt>Объекты с названиями</dt><dd>${fmt(s.osm_named_facilities)}</dd></div></dl><p>Получено через Overpass по области RU-SAR.</p>${sourceLink('https://www.openstreetmap.org/','OpenStreetMap')}${sourceLink('https://www.openstreetmap.org/copyright','Лицензия ODbL')}</section></div><section class="panel">${sectionTitle('Правила интерпретации')}<div class="method-list"><div><h3>Работодатель и площадка</h3><p>Организации объединены по ИНН с корректной контрольной суммой или по идентификатору источника. Вакансии связаны с работодателем из объявления.</p></div><div><h3>География</h3><p>Город определяется по адресу источника. Проверка координат выполнена по широкому прямоугольнику области, не по муниципальным границам. ${fmt(s.vacancies_without_mappable_coordinates)} объявлений сохранены без точки на карте.</p></div><div><h3>Зарплатная аналитика</h3><p>Медиана и распределение используют положительную нижнюю границу в рублях без аномалий. ${fmt(s.vacancy_salary_nonpositive)} объявлений имеют неположительную границу, ${fmt(s.vacancy_salary_inverted_ranges)} — перевёрнутую вилку; группы могут пересекаться.</p></div><div><h3>Область исследования</h3><p>Это один временной срез открытых источников. На его основе нельзя строить динамику, оценивать всю занятость или сравнивать доли отраслей экономики. Периоды официальных показателей, бюджета и реестра проектов указаны в соответствующих разделах.</p></div></div></section><section class="panel" style="margin-top:20px">${sectionTitle('Скачать исходные подготовленные данные','JSON и GeoJSON · тот же снимок, который использует сайт')}<div class="download-links"><a class="button" href="./data/manifest.json" download>${icon('download')}Манифест и контрольные суммы</a>${['organizations.json','vacancies.json','facilities.geojson','vacancy_locations.geojson','sources.json'].map(name=>`<a class="button" href="./data/${escape(data.files[name].path)}" download>${icon('download')}${escape(name)}</a>`).join('')}</div></section>`;
}

function render() {
  if(!data) return;
  if(map){mapCenter=map.getCenter();mapZoom=map.getZoom();map.remove();map=null;}
  selection=currentSelection();
  const [eyebrow,title,description]=descriptions[state.page];
  document.body.dataset.page=state.page;
  $('#eyebrow').textContent=eyebrow;$('#page-title').textContent=title;$('#page-description').textContent=description;$('#crumb').textContent=nav.find(item=>item.id===state.page).label;
  $('#heading-source').innerHTML=`${icon('sources')}Данные и методика`;
  $('#hero-actions').hidden=state.page!=='overview';$('#hero-art').hidden=state.page!=='overview';
  if(state.page==='overview'){$('#eyebrow').textContent='ЭКОНОМИЧЕСКИЙ АТЛАС / РЕГИОН 64';$('#page-title').innerHTML='Саратовская <span>область</span>';$('#page-description').textContent='Предприятия, рабочие места и развитие территории. Исследуйте экономику региона через открытые данные.';$('#hero-art').innerHTML=data.regionArt;}
  $('#global-filters').hidden=['sources','budget'].includes(state.page);
  $('.city-control').hidden=state.page==='investments';
  $('#search').placeholder=state.page==='investments'?'Проект, инвестор или территория':'Предприятие, профессия или адрес';
  $('#search').setAttribute('aria-label',state.page==='investments'?'Поиск проектов, инвесторов или территорий':'Поиск по предприятию, профессии или адресу');
  $('#search').value=state.query;$('#city').value=state.city;
  const active=state.query||(state.page==='investments'?(state.projectDistrict||state.projectEnd||state.projectJobsOnly):(state.city||(state.page==='map'&&state.category)||(state.page==='labor'&&(state.sphere||state.salaryOnly||state.employment||state.minimum))));
  $('#reset-filters').hidden=!active;
  $('#filter-note').textContent=!['sources','budget','investments'].includes(state.page)&&state.city ? `Территория: ${state.city==='__unknown'?'город не указан':state.city}. Город определяется по адресу источника; объекты без указанного города не относятся к выборке конкретного города.` : '';
  document.querySelectorAll('.nav-link[data-nav]').forEach(link=>{link.classList.toggle('active',link.dataset.nav===state.page);if(link.dataset.nav===state.page) link.setAttribute('aria-current','page'); else link.removeAttribute('aria-current');});
  $('#view').innerHTML=state.page==='overview'?overview():state.page==='map'?catalog():state.page==='labor'?labor():state.page==='budget'?budgetPage(data.economy,state,economyUI):state.page==='investments'?investmentsPage(data.economy,state,economyUI):sources()+economySources(data.economy,economyUI);
  document.title=`${title} · Экономический атлас`;
  if($('#map')) initMap();
}

function initMap() {
  if(!window.L){$('#map').innerHTML='<div class="map-error">Библиотека карты не загрузилась. Каталог и таблица вакансий доступны ниже.</div>';return;}
  map=L.map('map',{zoomControl:false,scrollWheelZoom:false,preferCanvas:true,minZoom:5,maxZoom:18}).setView(mapCenter??[51.65,46.3],mapZoom??7);
  map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener noreferrer" title="Библиотека интерактивных карт">Leaflet</a>');
  L.control.zoom({position:'topright'}).addTo(map);
  const tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',keepBuffer:1}).addTo(map);
  let errors=0, successes=0;
  tiles.on('tileload',()=>{successes++;});
  tiles.on('tileerror',()=>{errors++; if(errors>=3&&successes===0){const status=$('#map-status');if(status){status.classList.add('error');status.textContent='Подложка карты недоступна. Точки и каталог работают; для подложки нужно подключение к OSM.';}}});
  mapLayer=L.layerGroup().addTo(map);
  const points=state.mapMode==='facilities'?selection.facilities:selection.locations.filter(row=>row.coordinate_status==='source_unverified');
  const draw = () => {
    mapLayer.clearLayers();
    const groups=new Map(), zoom=map.getZoom(), bounds=map.getBounds().pad(.08), size=zoom>=14?32:55;
    for(const point of points){if(!bounds.contains([point.lat,point.lon]))continue;const pixel=map.project([point.lat,point.lon],zoom),key=`${Math.floor(pixel.x/size)}:${Math.floor(pixel.y/size)}`;if(!groups.has(key))groups.set(key,[]);groups.get(key).push(point);}
    for(const group of groups.values()){
      const lat=group.reduce((sum,p)=>sum+p.lat,0)/group.length, lon=group.reduce((sum,p)=>sum+p.lon,0)/group.length;
      if(group.length===1){const point=group[0],color=state.mapMode==='facilities'?categories[point.object_type]?.color:'#4168dd';L.circleMarker([lat,lon],{radius:zoom>=12?6:5,color:'#fff',weight:1.8,fillColor:color,fillOpacity:.95}).bindTooltip(escape(state.mapMode==='facilities'?(point.name||categories[point.object_type]?.label):(data.jobById.get(point.vacancy_id)?.job_name||'Место работы')),{direction:'top'}).on('click',()=>state.mapMode==='facilities'?showFacility(point.id):showJob(point.vacancy_id)).addTo(mapLayer);}
      else {const dimension=group.length>99?49:group.length>9?42:35;L.marker([lat,lon],{icon:L.divIcon({className:`cluster${group.length>99?' large':''}`,html:`<span>${fmt(group.length)}</span>`,iconSize:[dimension,dimension],iconAnchor:[dimension/2,dimension/2]}),title:`${group.length} объектов, приблизить`}).on('click',()=>{if(zoom<16)map.fitBounds(L.latLngBounds(group.map(p=>[p.lat,p.lon])),{padding:[65,65],maxZoom:Math.min(zoom+3,16)});else showPointGroup(group);}).addTo(mapLayer);}
    }
  };
  map.on('moveend',draw);draw();
  if(mapFocus&&mapFocus.mode===state.mapMode&&points.some(point=>point.id===mapFocus.id)){
    L.circleMarker([mapFocus.lat,mapFocus.lon],{radius:12,color:'#c17b22',weight:3,fillColor:'#f7c36d',fillOpacity:.25}).bindTooltip(escape(mapFocus.title),{permanent:true,direction:'top',offset:[0,-12],className:'focus-tooltip'}).addTo(map);
  }
}

async function jobDescription(job) {
  if(!detailCache.has(job.detail_file)){
    const promise=fetch(`./data/${job.detail_file}`).then(response=>{if(!response.ok)throw new Error('Description unavailable');return response.json();});
    detailCache.set(job.detail_file,promise);
    promise.catch(()=>detailCache.delete(job.detail_file));
  }
  const records=await detailCache.get(job.detail_file);
  return records[job.id]??{};
}

function dialog(content,label='Карточка') {
  $('#detail-content').innerHTML=`<div class="detail-top"><span>${label}</span><button class="icon-button" data-action="close-detail" aria-label="Закрыть карточку">${icon('close')}</button></div><div class="detail-body">${content}</div>`;
  if(!$('#details').open)$('#details').showModal();
  $('#details').scrollTop=0;
}
function showJob(id) {
  const job=data.jobById.get(id);if(!job)return;
  const locations=data.locationsByJob.get(id)??[];
  dialog(`<span class="badge blue">${escape(job.category||'Сфера не указана')}</span><h2 id="detail-title">${escape(job.job_name||'Вакансия')}</h2><button class="text-button" data-org="${escape(job.organization_id)}">${escape(shortName(job.employer_name))}</button><div style="font-size:22px;margin:18px 0">${jobSalary(job)}</div><dl class="definition-list"><div><dt>Занятость</dt><dd>${escape(job.employment||'Не указана')}</dd></div><div><dt>График</dt><dd>${escape(job.schedule||'Не указан')}</dd></div><div><dt>Образование</dt><dd>${escape(job.education||'Не указано')}</dd></div><div><dt>Опыт, значение источника</dt><dd>${escape(job.experience_raw??'Не указан')}</dd></div><div><dt>Заявлено рабочих мест</dt><dd>${job.work_places==null?'Не указано':fmt(job.work_places)}</dd></div><div><dt>Обновлено</dt><dd>${date(job.modified_at)}</dd></div></dl><h3>Место работы</h3>${locations.map(location=>`<div class="detail-location"><p>${escape(location.address||'Адрес не указан')}</p><span class="badge ${location.coordinate_status==='source_unverified'?'neutral':'amber'}">${location.coordinate_status==='source_unverified'?'Координаты из объявления, не проверены':'Без точки на карте'}</span>${location.quality_flags?.length?'<p class="cell-secondary">Адрес может описывать доставку или альтернативное место работы.</p>':''}</div>`).join('')}<div id="job-description"><p role="status">Загружаем описание вакансии…</p></div>${job.salary_quality_flags?.length?'<p class="detail-alert">Зарплатные границы источника содержат аномалию. Объявление сохранено, но не участвует в расчёте медианы и распределения.</p>':''}<div class="detail-actions">${sourceLink(job.source_url,'Объявление на портале')}${locations.some(l=>l.coordinate_status==='source_unverified')?`<button class="button" data-job-map="${escape(id)}">${icon('pin')}На карте</button>`:''}</div><p class="detail-source">Источник: «Работа России». Зарплата — предложение работодателя; период выплаты и налоговая база отдельно не нормализованы. ${escape(id)}</p>`,'Вакансия');
  const holder=$('#job-description');
  jobDescription(job).then(detail=>{if(holder.isConnected)holder.innerHTML=(detail.duties?`<h3>Обязанности</h3><p>${escape(cleanText(detail.duties))}</p>`:'')+(detail.requirements?`<h3>Требования</h3><p>${escape(cleanText(detail.requirements))}</p>`:'')||'<p>Описание в источнике не указано.</p>';}).catch(()=>{if(holder.isConnected)holder.innerHTML='<p>Описание не загрузилось. Полное объявление доступно по ссылке на портал.</p>';});
}
function showOrganization(id) {
  const org=data.orgById.get(id);if(!org)return;
  const jobs=data.vacancies.filter(job=>job.organization_id===id),filtered=selection.jobs.filter(job=>job.organization_id===id);
  const cities=[...new Set(jobs.flatMap(job=>(data.locationsByJob.get(job.id)??[]).map(loc=>loc.city)).filter(Boolean))];
  dialog(`<span class="badge">Работодатель из объявлений</span><h2 id="detail-title">${escape(shortName(org.name))}</h2><p class="lede">${escape(cities.join(', ')||'Город в объявлениях не определён')}</p><dl class="definition-list"><div><dt>ИНН</dt><dd>${escape(org.inn||'Не подтверждён')}</dd></div><div><dt>ОГРН из источника</dt><dd>${escape(org.ogrn||'Не указан')}</dd></div><div><dt>Объявлений в снимке</dt><dd>${fmt(jobs.length)}</dd></div><div><dt>С учётом фильтров</dt><dd>${fmt(filtered.length)}</dd></div></dl><div class="detail-actions">${org.source_urls?.[0]?sourceLink(org.source_urls[0],'Профиль работодателя'):''}<button class="button" data-org-map="${escape(id)}">${icon('map')}Места работы</button></div><h3>Вакансии работодателя</h3><p class="detail-count">${fmt(filtered.length)} по текущим условиям${filtered.length>50?' · показаны первые 50':''}</p>${filtered.slice(0,50).map(job=>`<div class="detail-job"><button class="cell-name" data-job="${escape(job.id)}">${escape(job.job_name)}</button><div class="salary-cell">${jobSalary(job)}</div><div class="cell-secondary">${escape(job.schedule||'График не указан')}</div></div>`).join('')||'<p>По текущим фильтрам вакансий нет.</p>'}<p class="detail-alert">Название получено из объявлений, а не проверено в ЕГРЮЛ. Регистрация организации может относиться к другому региону. Связь с конкретной площадкой OSM не подтверждена.</p>`,'Карточка работодателя');
}
function showFacility(id) {
  const facility=data.facilityById.get(id);if(!facility)return;
  const cat=categories[facility.object_type];
  dialog(`<span class="badge blue">${escape(cat?.label??'Объект OSM')}</span><h2 id="detail-title">${escape(facility.name||'Объект без названия')}</h2><p class="lede">${escape(facility.address||facility.city||'Адрес в источнике не указан')}</p><dl class="definition-list"><div><dt>Идентификатор</dt><dd>${escape(id)}</dd></div><div><dt>Город из источника</dt><dd>${escape(facility.city||'Не указан')}</dd></div><div><dt>Широта</dt><dd>${facility.lat.toFixed(6)}</dd></div><div><dt>Долгота</dt><dd>${facility.lon.toFixed(6)}</dd></div><div><dt>Положение точки</dt><dd>${facility.coordinate_method==='osm_bounds_center'?'Центр границ объекта':'Исходная точка OSM'}</dd></div><div><dt>Актуальность объекта</dt><dd>Независимо не проверена</dd></div></dl><div class="detail-actions">${sourceLink(facility.source_url,'Карточка OpenStreetMap')}<button class="button" data-facility-map="${escape(id)}">${icon('pin')}На карте</button></div><p class="detail-source">© OpenStreetMap contributors · ODbL. Объект карты не является подтверждением работающего предприятия.</p>`,'Объект карты');
}
function showPointGroup(points) {
  dialog(`<h2 id="detail-title">Объекты рядом</h2><p class="lede">Несколько записей имеют близкие координаты. Выберите карточку.</p>${points.slice(0,60).map(point=>`<button class="detail-list-button" ${state.mapMode==='facilities'?`data-facility="${escape(point.id)}"`:`data-job="${escape(point.vacancy_id)}"`}>${escape(state.mapMode==='facilities'?(point.name||categories[point.object_type]?.label):(data.jobById.get(point.vacancy_id)?.job_name||'Место работы'))}</button>`).join('')}${points.length>60?'<p>Показаны первые 60 записей. Остальные доступны в каталоге.</p>':''}`,'Выбор объекта');
}
function go(page){if(location.hash!==`#${page}`)location.hash=page;else route();}
function route(){state.page=Object.hasOwn(descriptions,location.hash.slice(1))?location.hash.slice(1):'overview';state.tablePage=1;$('#sidebar').classList.remove('open');$('#menu-button').setAttribute('aria-expanded','false');render();window.scrollTo({top:0,behavior:'instant'});}
function reset(){Object.assign(state,{city:'',query:'',category:'',sphere:'',salaryOnly:false,employment:'',minimum:0,tablePage:1,projectDistrict:'',projectEnd:'',projectJobsOnly:false});render();}
function toast(message){clearTimeout(toastTimer);$('#toast').textContent=message;$('#toast').hidden=false;toastTimer=setTimeout(()=>$('#toast').hidden=true,4000);}
function download(rows,name){const blob=new Blob([csv(rows)],{type:'text/csv;charset=utf-8'}),href=URL.createObjectURL(blob),link=document.createElement('a');link.href=href;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(href),1000);toast(`Сохранено строк: ${fmt(rows.length-1)}`);}
function focusPoint(point){if(map){map.remove();map=null;}mapCenter=[point.lat,point.lon];mapZoom=15;mapFocus={...point,mode:'vacancies',title:data.jobById.get(point.vacancy_id)?.job_name||'Место работы'};$('#details').close();state.mapMode='vacancies';go('map');requestAnimationFrame(()=>$('#map')?.scrollIntoView({block:'center',behavior:'smooth'}));}
function handleClick(event){
  const target=event.target.closest('button,a');if(!target)return;
  if(target.dataset.project){const project=data.economy?.projects.find(row=>row.id===target.dataset.project);if(project)dialog(projectDetail(project,economyUI),'Инвестиционный проект');return;}
  if(target.dataset.budgetTab){state.budgetTab=target.dataset.budgetTab;render();return;}
  if(target.dataset.org){showOrganization(target.dataset.org);return;}
  if(target.dataset.job){showJob(target.dataset.job);return;}
  if(target.dataset.facility){showFacility(target.dataset.facility);return;}
  if(target.dataset.mapMode){state.mapMode=target.dataset.mapMode;render();return;}
  if(target.dataset.catalog){state.catalog=target.dataset.catalog;state.tablePage=1;if(state.catalog==='organizations')state.category='';render();return;}
  if(target.dataset.category){state.category=target.dataset.category;state.catalog='facilities';state.mapMode='facilities';go('map');return;}
  if(target.dataset.page){state.tablePage=Number(target.dataset.page);const y=window.scrollY;render();window.scrollTo(0,y);return;}
  if(target.dataset.jobMap){const point=(data.locationsByJob.get(target.dataset.jobMap)??[]).find(p=>p.coordinate_status==='source_unverified');if(point)focusPoint(point);return;}
  if(target.dataset.orgMap){const point=data.locations.find(p=>p.organization_id===target.dataset.orgMap&&p.coordinate_status==='source_unverified');if(point){state.query=data.orgById.get(target.dataset.orgMap)?.inn||data.orgById.get(target.dataset.orgMap)?.name||'';state.city='';focusPoint(point);}else toast('У работодателя нет координат для карты.');return;}
  if(target.dataset.facilityMap){const point=data.facilityById.get(target.dataset.facilityMap);if(map){map.remove();map=null;}mapCenter=[point.lat,point.lon];mapZoom=16;mapFocus={...point,mode:'facilities',title:point.name||'Объект OSM'};state.mapMode='facilities';state.query='';state.city='';state.category='';$('#details').close();go('map');return;}
  switch(target.dataset.action){
    case 'reset':reset();break;
    case 'catalog':state.catalog='organizations';go('map');requestAnimationFrame(()=>$('#catalog-table')?.scrollIntoView({block:'start',behavior:'smooth'}));break;
    case 'map-reset':map?.setView([51.65,46.3],7);break;
    case 'close-detail':$('#details').close();break;
    case 'export-budget':{const budget=data.economy.budget;download([['Период','Уровень бюджета','Основание','Уровень строки','Код','Статья','Сумма, рублей','Источник'],...budgetRows(budget,state.budgetTab,state.budgetDetails).map(row=>[budget.period,budget.budget_label,budget.basis_label,row.level,row.code,row.label,rubles(row.amount_kopecks),budget.source_url])],'saratov-budget-2025.csv');break;}
    case 'export-projects':{const projects=selectProjects(data.economy.projects,{query:state.query,district:state.projectDistrict,end:state.projectEnd,jobsOnly:state.projectJobsOnly,sort:state.projectSort});download([['Проект','Инвестор','Территория источника','Начало','Плановое завершение','Рабочие места, план','Статус','Период реестра','Строка реестра','Источник'],...projects.map(row=>[row.title,row.investor,row.location_text,row.start_year,row.planned_end_year,row.planned_jobs,row.status,row.status_period,row.source_locator,row.source_file_url])],'saratov-investment-projects.csv');break;}
    case 'export-jobs':download([['Должность','Работодатель','Предложение из источника','Нижняя граница','Верхняя граница','Валюта','Зарплатные флаги','Города','График','Занятость','Источник','Обновлено'],...sortedJobs().map(job=>[job.job_name,job.employer_name,job.salary_text,job.salary_min,job.salary_max,job.currency,job.salary_quality_flags?.join(', '),(data.locationsByJob.get(job.id)??[]).map(l=>l.city||'Не указан').join(', '),job.schedule,job.employment,job.source_url,job.modified_at])],'saratov-vacancies.csv');break;
    case 'export-catalog':state.catalog==='organizations'?download([['Работодатель','ИНН','Объявления в выборке','Источник'],...selection.organizations.map(org=>[org.name,org.inn,org.filtered_count,org.source_urls?.[0]])],'saratov-employers.csv'):download([['Название','Категория','Адрес','Город','Широта','Долгота','Источник'],...selection.facilities.map(row=>[row.name,categories[row.object_type]?.label,row.address,row.city,row.lat,row.lon,row.source_url])],'saratov-osm.csv');break;
  }
}

async function start(){
  $('#nav').innerHTML=nav.map(item=>`<a class="nav-link" data-nav="${item.id}" href="#${item.id}">${icon(item.id)}${item.label}</a>`).join('');
  $('#search-icon').innerHTML=icon('search');$('#pin-icon').innerHTML=icon('pin');$('#menu-button').innerHTML=icon('menu');
  $('#menu-button').addEventListener('click',()=>{const open=$('#sidebar').classList.toggle('open');$('#menu-button').setAttribute('aria-expanded',String(open));});
  try{
    const [response,manifestResponse,economyResponse]=await Promise.all([fetch('./data/atlas.json'),fetch('./data/manifest.json'),fetch('./data/economy.json').catch(()=>null)]);
    if(!response.ok||!manifestResponse.ok)throw new Error('Не удалось получить файлы снимка.');
    const [loaded,manifest]=await Promise.all([response.json(),manifestResponse.json()]);
    if(loaded.manifest.id!==manifest.id)throw new Error('Версии данных не совпадают. Обновите страницу.');
    data=indexData(loaded);data.regionArt=regionIllustration(data.facilities);data.files=manifest.files;data.economy=economyResponse?.ok?await economyResponse.json():null;
    const cities=[...new Set(data.locations.map(row=>row.city).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ru'));
    $('#city').innerHTML=option('','Вся область','')+cities.map(city=>option(city,city,'')).join('')+option('__unknown','Город не указан','');
    $('#loading').hidden=true;$('#app').hidden=false;
    document.addEventListener('click',handleClick);
    $('#global-filters').addEventListener('submit',event=>event.preventDefault());
    let searchTimer;$('#search').addEventListener('input',event=>{clearTimeout(searchTimer);const value=event.target.value;searchTimer=setTimeout(()=>{state.query=value;state.tablePage=1;render();},160);});
    $('#city').addEventListener('change',event=>{state.city=event.target.value;state.tablePage=1;if(state.city&&state.city!=='__unknown'){const points=data.locations.filter(p=>p.city===state.city&&p.coordinate_status==='source_unverified');if(points.length){mapCenter=[points[Math.floor(points.length/2)].lat,points[Math.floor(points.length/2)].lon];mapZoom=11;if(map){map.remove();map=null;}}}else{mapCenter=undefined;mapZoom=undefined;if(map){map.remove();map=null;}}render();});
    $('#reset-filters').addEventListener('click',reset);
    $('#view').addEventListener('change',event=>{const element=event.target,key={'category':'category','sphere':'sphere','employment':'employment','minimum':'minimum','salary-only':'salaryOnly','sort':'sort','budget-details':'budgetDetails','project-district':'projectDistrict','project-end':'projectEnd','project-jobs-only':'projectJobsOnly','project-sort':'projectSort'}[element.id];if(key){state[key]=['salaryOnly','budgetDetails','projectJobsOnly'].includes(key)?element.checked:key==='minimum'?Number(element.value):element.value;state.tablePage=1;render();}});
    document.addEventListener('keydown',event=>{if(event.key==='/'&&!$('#global-filters').hidden&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)&&!$('#details').open){event.preventDefault();$('#search').focus();}if(event.key==='Escape'){$('#sidebar').classList.remove('open');$('#menu-button').setAttribute('aria-expanded','false');}});
    $('#details').addEventListener('click',event=>{if(event.target===$('#details')&&event.clientX<$('#details').getBoundingClientRect().left)$('#details').close();});
    window.addEventListener('hashchange',route);route();
  }catch(error){$('#loading').classList.add('error');$('#loading-status').textContent=`Данные не загрузились. ${error.message}`;const retry=document.createElement('button');retry.className='button';retry.textContent='Повторить загрузку';retry.addEventListener('click',()=>location.reload());$('#loading').append(retry);console.error(error);}
}
const economyUI={escape,fmt,icon,metric,sectionTitle,note,bars,sourceLink,option,pagination,pageRows,empty};
start();
