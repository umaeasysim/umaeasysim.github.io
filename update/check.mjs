// 새 DB 로 엔진이 도는지 본다. node check.mjs <index.html> <db/ 가 든 폴더>
// 스킬 표의 모든 스킬을 나눠 달고 짧게 달려서, 읽지 못하는 스킬이나 끝나지 않는 레이스가 있으면 1 로 끝난다
import fs from 'node:fs';
import path from 'node:path';
import { gunzipSync } from 'node:zlib';
const [html, dir] = process.argv.slice(2), gun = s => gunzipSync(Buffer.from(s, 'base64'));
for (const n of ['fixed', 'db', 'img']) new Function('self', fs.readFileSync(path.join(dir, 'db', n + '.js'), 'utf8'))(globalThis);   // 브라우저가 읽는 방식 그대로
const { fixed, db, img } = globalThis.UMA_SIM, page = fs.readFileSync(html, 'utf8');
const fail = m => { console.error('엔진 시험 실패: ' + m); process.exit(1); };
const fmt = +/DB_FMT=(\d+)/.exec(page)?.[1];
if ([fixed, db, img].some(p => p.fmt !== fmt)) fail(`화면이 읽는 형식 ${fmt} 과 자료 형식이 다름`);
const wasm = gun(/"wasm2":"([^"]+)"/.exec(page)[1]), skills = JSON.parse(gun(db.d.eskills)), x = (await WebAssembly.instantiate(wasm, {})).instance.exports;
const put = o => { const b = Buffer.from(typeof o == 'string' ? o : JSON.stringify(o)), p = x.alloc(b.length); new Uint8Array(x.memory.buffer, p, b.length).set(b); return [p, b.length]; };
const get = p => JSON.parse(Buffer.from(new Uint8Array(x.memory.buffer, p, x.out_len())).toString());
if (x.init(...put(`{"courses":${gun(fixed.d.ecourses)},"skills":${JSON.stringify(skills)}}`))) fail('자료 묶음을 읽지 못함');
const ids = Object.keys(skills), PER = 20, N = 9, courses = [10606, 10906, 10501]; let races = 0;
for (let i = 0; i < ids.length; i += PER * N) {
  const horses = Array.from({ length: N }, (_, h) => ({ name: `${h}`, st: h % 4 + 1, style: h % 4 + 1, mood: 5, speed: 1600, stamina: 1200, power: 1200, guts: 1200, wiz: 1200, ground: [7, 7], dist: [7, 7, 7, 7], styles: [7, 7, 7, 7],
    skills: ids.slice(i + h * PER, i + (h + 1) * PER).map(s => [+s, 1]) }));
  const course = courses.filter(c => fixed.d.ours_courses.includes(c))[i / (PER * N) % courses.length | 0] ?? 10606;
  if (x.race(...put({ seed: 1, course, condition: 1, weather: 1, season: 1, time: 2, kr45: true, horses }))) fail(`레이스를 받지 않음 (스킬 ${ids[i]} 부터 ${PER * N}개)`);
  const r = get(x.batch(1, 4)); races += 4;
  if (r.length != N || r.some(h => !(h.time > 0) || !Number.isFinite(h.time))) fail(`결과가 이상함 (스킬 ${ids[i]} 부터) ${JSON.stringify(r[0]).slice(0, 200)}`);
}
console.log(`엔진 시험 통과: 스킬 ${ids.length}개, 레이스 ${races}판`);
