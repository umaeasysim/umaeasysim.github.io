"""웹 DB 자동 업데이트. 웹페이지 저장소의 update/ 폴더에서 GitHub Actions 가 돌린다 (.github/workflows/update-db.yml).

  python update/update.py [--force] [--dry]     --force 켜짐·날짜와 상관없이 확인, --dry 파일을 바꾸지 않고 시험

하는 일
1. config.json 의 auto 가 false 면 아무것도 하지 않는다.
2. 하루 한 번(16시 회차) GameTora 의 파일 목록 하나만 받아 필요한 파일이 바뀌었는지 본다. 나머지 회차는 한국 서버 업데이트 날에만 본다.
3. 바뀐 것이 있으면 받아서(sha256 확인) DB 를 새로 만들고 검사한다 (dbgen.py). 엔진으로 모든 스킬을 넣은 레이스도 돌려 본다 (check.mjs).
4. 문제가 있으면 1 로 끝난다. Actions 가 올리지 않으므로 웹은 예전 DB 그대로다.

한국 서버 업데이트 날은 GameTora 의 한국 일정(ko/foresight/timeline)에서 확정된 것만 읽어 state.json 에 적어 둔다.
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import dbgen, pack

SITE = 'https://gametora.com/'
IMAGES = {'faces': lambda i: f'characters/thumb/chara_stand_{int(i) // 100}_{i}.png', 'icons': lambda i: f'skill_icons/utx_ico_skill_{i}.png', 'supi': lambda i: f'supports/support_card_s_{i}.png'}
PLAN = 'ko/foresight/timeline'
MAX_IMAGES = 80

J = lambda p, d=None: json.load(open(p, encoding='utf-8')) if os.path.exists(p) or d is None else d
day = lambda t: time.strftime('%Y-%m-%d', time.gmtime(t + pack.KST))


def get(url, miss=False):
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(SITE + url, headers={'User-Agent': 'Mozilla/5.0 (compatible; daily-data-check)'}), timeout=60) as r: return r.read()
        except urllib.error.HTTPError as e:
            if miss and e.code == 404: return None
            if n == 2: raise
        except (urllib.error.URLError, TimeoutError):
            if n == 2: raise
        time.sleep(5 * (n + 1))


def due(state, now, slot):
    """이번 회차에 볼지. 매일 회차이거나, 업데이트 날(과 다음 날 아침)인데 아직 새 자료가 안 왔을 때"""
    if slot == 'daily': return '매일 확인'
    d = day(now) if time.gmtime(now + pack.KST).tm_hour >= 12 else day(now - 86400)
    if d in state.get('days', []) and state.get('changed', '') < d: return f'{d} 업데이트'
    return ''


def main():
    force, dry, now = '--force' in sys.argv, '--dry' in sys.argv, time.time()
    if not J(os.path.join(HERE, 'config.json'))['auto'] and not force: return print('자동 업데이트가 꺼져 있습니다 (update/config.json)')
    sf = os.path.join(HERE, 'state.json'); state = J(sf, {}); why = '직접 실행' if force else due(state, now, os.environ.get('SLOT', 'daily'))
    if not why: return print('이번 회차는 볼 날이 아닙니다')
    print(why)
    M = json.loads(get('data/manifests/umamusume.json')); hashes = {}
    for k in (*dbgen.FILES.values(), PLAN):
        if k not in M: raise dbgen.Bad(f'GameTora 파일 목록에 {k} 가 없음')
        hashes[k] = M[k]
    old = state.get('hashes', {}); todo = [k for k in hashes if old.get(k) != hashes[k]]
    new = dict(state)
    if not todo and not state.get('missing'):
        print('바뀐 자료가 없습니다'); return
    with tempfile.TemporaryDirectory() as tmp:
        def fetch(k):
            b = get('data/umamusume/' + urllib.parse.quote(k) + f'.{hashes[k]}.json')
            if not hashlib.sha256(b).hexdigest().startswith(hashes[k]): raise dbgen.Bad(f'{k} 를 잘못 받음')
            return b
        if PLAN in todo:
            t = json.loads(fetch(PLAN)); lim = now - 5 * 86400
            days = {day(e['display_start']) for v in t.values() for e in v if not e.get('is_estimated') and e.get('display_start')}
            new['days'] = sorted(days | {d for d in state.get('days', []) if day(lim) <= d <= day(now)})
        res = {'changed': [], 'new': {}, 'note': []}; miss = []
        if [k for k in todo if k != PLAN] or state.get('missing'):
            for n, k in dbgen.FILES.items():
                with open(os.path.join(tmp, n + '.json'), 'wb') as h: h.write(fetch(k))
                time.sleep(.3)
            count = 0

            def image(kind, i):
                nonlocal count
                count += 1
                if count > MAX_IMAGES: b = None
                else: time.sleep(.3); b = get('images/umamusume/' + IMAGES[kind](i), miss=True)
                if not b and kind != 'icons': miss.append(f'{kind} {i}')
                return b
            work = os.path.join(tmp, 'site'); shutil.copytree(os.path.join(ROOT, 'db'), os.path.join(work, 'db'), ignore=shutil.ignore_patterns('paths')); shutil.copy(os.path.join(ROOT, 'version.json'), work)
            res = dbgen.update(tmp, work, fetch=image, web=True)
            print('\n'.join(res['note']))
            if res['changed']:
                subprocess.run(['node', os.path.join(HERE, 'check.mjs'), os.path.join(ROOT, 'index.html'), work], check=True)
                new['changed'] = day(now)
                if not dry: shutil.copytree(work, ROOT, dirs_exist_ok=True)
        new.update(hashes=hashes, missing=miss)
        if not dry: pack.put(sf, json.dumps(new, ensure_ascii=False, indent=1).encode())
    names = ', '.join(f'{k} {len(v)}' for k, v in res['new'].items())
    print('바뀐 파일:', ', '.join(res['changed']) or '없음', '/ 새로 출시:', json.dumps(res['new'], ensure_ascii=False))
    if out := os.environ.get('GITHUB_OUTPUT'):
        with open(out, 'a', encoding='utf-8') as h: h.write(f"db={'yes' if res['changed'] else ''}\ntitle={'DB ' + day(now) + (' (' + names + ')' if names else '') if res['changed'] else '업데이트 일정 ' + day(now)}\n")


if __name__ == '__main__':
    try: main()
    except dbgen.Bad as e: sys.exit(f'DB 를 바꾸지 않았습니다. {e}')
    except subprocess.CalledProcessError: sys.exit('DB 를 바꾸지 않았습니다. 엔진 시험에 실패했습니다')
    except OSError as e: sys.exit(f'DB 를 바꾸지 않았습니다. 접속 또는 파일 오류: {e}')
