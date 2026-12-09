import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const read = async p => JSON.parse(await fs.readFile(path.join(root, p), 'utf8'));
const manifest = await read('data/manifest.json');
const load = async name => {
  const info = manifest.files[name];
  const bytes = await fs.readFile(path.join(root, 'data', info.path));
  if (crypto.createHash('sha256').update(bytes).digest('hex') !== info.sha256) throw new Error(`Checksum mismatch: ${name}`);
  return JSON.parse(bytes);
};
const [organizations, vacancies, locations, facilities, sources] = await Promise.all([
  load('organizations.json'), load('vacancies.json'), load('vacancy_locations.json'), load('facilities.geojson'), load('sources.json')
]);
const pick = (row, fields) => Object.fromEntries(fields.map(key => [key, row[key] ?? null]));
const descriptions = new Map();
const briefVacancies = vacancies.map((row,index) => {
  const file = `details/${String(Math.floor(index/50)).padStart(3,'0')}.json`;
  if (!descriptions.has(file)) descriptions.set(file, {});
  descriptions.get(file)[row.id] = pick(row, ['requirements','duties']);
  return {...pick(row, ['id','organization_id','employer_name','job_name','salary_text','salary_min','salary_max','salary_quality_flags','currency','schedule','employment','education','experience_raw','work_places','category','modified_at','created_at','source_url']), detail_file:file};
});
const atlas = {
  manifest: {...manifest, files: undefined}, sources,
  organizations: organizations.map(row => pick(row, ['id','name','aliases','inn','ogrn','source_urls','vacancy_count'])),
  vacancies: briefVacancies,
  locations: locations.map(row => pick(row, ['id','vacancy_id','organization_id','address','city','lat','lon','coordinate_status','quality_flags'])),
  facilities: facilities.features.map(feature => ({...feature.properties, lon: feature.geometry.coordinates[0], lat: feature.geometry.coordinates[1]}))
};
await fs.mkdir(path.join(root, 'dist/data'), {recursive: true});
for (const name of ['index.html','styles.css','design.css','app.js','core.js','charts.js','economy-core.js','economy-ui.js','favicon.svg']) await fs.copyFile(path.join(root, name), path.join(root, 'dist', name));
await fs.cp(path.join(root, 'vendor'), path.join(root, 'dist/vendor'), {recursive: true});
await fs.cp(path.join(root, 'assets'), path.join(root, 'dist/assets'), {recursive:true});
await fs.writeFile(path.join(root, 'dist/data/atlas.json'), JSON.stringify(atlas));
await fs.mkdir(path.join(root, 'dist/data/details'), {recursive: true});
for (const [file, content] of descriptions) await fs.writeFile(path.join(root, 'dist/data', file), JSON.stringify(content));
await fs.copyFile(path.join(root, 'data/manifest.json'), path.join(root, 'dist/data/manifest.json'));
for (const info of Object.values(manifest.files)) {
  const target = path.join(root, 'dist/data', info.path);
  await fs.mkdir(path.dirname(target), {recursive: true});
  await fs.copyFile(path.join(root, 'data', info.path), target);
}
const economyManifest=await read('data/economy/manifest.json');
for(const info of Object.values(economyManifest.files)) {
  const source=path.join(root,'data/economy',info.path), bytes=await fs.readFile(source);
  if(crypto.createHash('sha256').update(bytes).digest('hex')!==info.sha256)throw new Error(`Economy checksum mismatch: ${info.path}`);
  const target=path.join(root,'dist/data/economy',info.path);
  await fs.mkdir(path.dirname(target),{recursive:true});await fs.copyFile(source,target);
}
const economy=await read('data/economy/'+economyManifest.files['economy.json'].path);
await fs.writeFile(path.join(root,'dist/data/economy.json'),JSON.stringify({...economy,files:economyManifest.files}));
await fs.copyFile(path.join(root,'data/economy/manifest.json'),path.join(root,'dist/data/economy/manifest.json'));
console.log(JSON.stringify({dataset: manifest.id, organizations: organizations.length, vacancies: vacancies.length, facilities: facilities.features.length,economy:economy.id,projects:economy.projects.length,app_data_bytes: (await fs.stat(path.join(root, 'dist/data/atlas.json'))).size}));
