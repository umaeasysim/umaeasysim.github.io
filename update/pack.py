"""시뮬레이터 자료(sim_data_ours.json)를 화면과 따로 두는 파일로 나눈다. 파이썬 기본 기능만 쓴다.

  python data/pack.py build/sim_data_ours.json 받을폴더 [--web]

받을폴더/db/
  fixed.js    게임 DB 에 없는 자료: 코스와 경로, LOH 상대 말, 인기 편성, 랭크 그림, 용어. DB 업데이트로 바뀌지 않는다
  db.js       게임 DB 에서 만든 자료: 스킬, 캐릭터, 서포트 카드, 대회 일정, 엔진용 스킬 표 (dbgen.py 가 다시 만든다)
  img.js      캐릭터 얼굴, 스킬 아이콘, 서포트 카드 그림 (dbgen.py 가 새것만 더한다)
  rules.json  dbgen.py 가 읽는 우리 정리 자료. 화면은 읽지 않는다
받을폴더/version.json   파일마다 버전, 만든 날, 크기, sha256

왜 .js 인가: 설치판은 PC 파일로 열리는데(file://), 브라우저가 옆의 json 읽기(fetch)는 막고 <script src> 는 허용한다.
--web 은 그림과 코스 경로를 낱개 파일로 빼서 필요한 것만 받게 한다. 그림 이름은 내용으로 지어서 자료가 바뀌어도 옛 그림이 섞이지 않는다.
파일 모양을 바꿔 예전 화면이 못 읽게 되면 FMT 를 올린다 (web/core/base.js 의 DB_FMT 도 같이).
"""
import base64, gzip, hashlib, json, os, re, shutil, sys, time

FMT = 1
KST = 9 * 3600
PAGE = ('wasm2', 'ours_ver', 'gfont', 'built', 'db_ver')   # 화면 쪽에 들어가거나 화면이 정하는 것
FIXED = ('courses', 'ev', 'paths', 'tracks', 'missing_courses', 'ban', 'loh', 'sr', 'rb', 'rmin', 'gr', 'sets', 'setver', 'sample', 'terms', 'ecourses', 'ours_courses')
IMG = ('faces', 'icons', 'supi')
SHOW = ('events', 'sk2')   # 보여 주기만 하는 것. 이것만 바뀌면 저장한 계산 결과를 그대로 쓴다 (key 에 넣지 않는다)

js = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':'))
sha = lambda b: hashlib.sha256(b).hexdigest()
today = lambda: time.strftime('%Y-%m-%d', time.gmtime(time.time() + KST))   # 어느 컴퓨터에서 만들어도 한국 날짜


def split(D):
    out = {'fixed': {}, 'db': {}, 'img': {}}
    for k, v in D.items():
        if k not in PAGE:
            out['fixed' if k in FIXED else 'img' if k in IMG else 'db'][k] = v
    return out


def read(root, name):
    """data/<name>.js → {fmt, ver, made, d}"""
    with open(os.path.join(root, 'db', name + '.js'), encoding='utf-8') as h: t = h.read()
    return json.loads(t[t.index(f').{name}=') + len(name) + 3:].rstrip().rstrip(';'))


def data_uri(v):
    m = re.match(r'data:image/(\w+);base64,(.*)$', v) if isinstance(v, str) else None
    return m and (m[1], base64.b64decode(m[2]))


def pic_id(v):   # 그림을 안에 넣었든 파일로 뺐든 같은 그림이면 같은 값
    d = data_uri(v)
    return sha(d[1])[:12] if d else os.path.basename(v).split('.')[0]


def version(name, d):
    if name == 'img': d = {k: {str(i): pic_id(v) for i, v in sorted(x.items(), key=lambda t: str(t[0]))} for k, x in d.items()}
    # 내용이 같으면 언제 어디서 만들어도 같은 값: 항목 순서와 압축 방식(컴퓨터마다 다를 수 있다)은 보지 않는다
    d = {k: base64.b64decode(v) if isinstance(v, str) and v.startswith('H4sI') else v for k, v in d.items()}
    d = {k: sha(gzip.decompress(v)) if isinstance(v, bytes) else v for k, v in d.items()}
    if isinstance(d.get('paths'), dict): d['paths'] = {k: sha(gzip.decompress(base64.b64decode(v))) for k, v in d['paths'].items()}
    return sha(json.dumps(json.loads(js(d)), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode())[:10]


def put(path, b):   # 쓰다가 멈춰도 쓰던 파일이 깨지지 않게 다 쓴 뒤 바꾼다
    with open(path + '.new', 'wb') as h: h.write(b)
    os.replace(path + '.new', path)


def save(root, parts, web=False, made=None):
    """parts = {'db': {...}, ...}. 준 것만 쓰고 나머지 파일은 그대로 둔다"""
    db = os.path.join(root, 'db'); os.makedirs(db, exist_ok=True); made = made or today()
    vf = os.path.join(root, 'version.json'); info = json.load(open(vf, encoding='utf-8'))['parts'] if os.path.exists(vf) else {}

    def file(v):
        d = data_uri(v)
        if not d: return v
        f = f'db/img/{sha(d[1])[:12]}.{d[0]}'; p = os.path.join(root, f)
        if not os.path.exists(p): put(p, d[1])
        return f
    each = lambda o: {k: file(v) for k, v in o.items()} if isinstance(o, dict) else [file(v) for v in o]
    out = {}
    for n, d in parts.items():
        d = dict(d); o = {'fmt': FMT, 'ver': version(n, d), 'made': made}
        if n == 'db': o['key'] = version(n, {k: v for k, v in d.items() if k not in SHOW})
        if web:
            os.makedirs(os.path.join(db, 'img'), exist_ok=True)
            for k in (*IMG, 'sr', 'rb', 'gr'):
                if k in d: d[k] = each(d[k])
            if isinstance(d.get('paths'), dict):
                os.makedirs(os.path.join(db, 'paths'), exist_ok=True)
                for k, v in d['paths'].items(): put(os.path.join(db, 'paths', k + '.gz.b64'), v.encode())
                d['paths'] = 'db/paths/'
        out[n] = f'(self.UMA_SIM=self.UMA_SIM||{{}}).{n}={js({**o, "d": d})};\n'.replace('<', '\\u003c').encode()
        info[n] = {'file': f'db/{n}.js', **{k: v for k, v in o.items() if k != 'fmt'}, 'size': len(out[n]), 'sha256': sha(out[n])}
    for n, b in out.items(): put(os.path.join(db, n + '.js'), b)
    put(vf, json.dumps({'fmt': FMT, 'parts': info}, indent=1).encode())
    return info


def rules():
    """이 폴더의 우리 정리 자료를 dbgen.py 가 읽는 한 파일로 모은다"""
    here = os.path.dirname(os.path.abspath(__file__))
    J = lambda f: json.load(open(os.path.join(here, f), encoding='utf-8'))
    r = J('db_rules.json')
    return {'kr_base': r['kr_base'], 'rate': r['rate'], 'skill_fix': r['skill_fix'], 'events': J('event_rules.json')['events'],
            'coverage': {str(x[0]): [0 if 'none' in k else 1, x[2]] for k, v in J('skill/coverage.json').items() for x in v},
            'evo': {k: {'cond': v['cond']} for k, v in J('evo_rules.json').items()}}


if __name__ == '__main__':
    a, web = [x for x in sys.argv[1:] if x != '--web'], '--web' in sys.argv
    shutil.rmtree(os.path.join(a[1], 'db'), ignore_errors=True)
    for n, v in save(a[1], split(json.load(open(a[0], encoding='utf-8'))), web).items():
        print(n, v['ver'], v['size'])
    put(os.path.join(a[1], 'db', 'rules.json'), js(rules()).encode())
