"""게임 DB(GameTora 원본 json)에서 시뮬레이터 자료(db.js, img.js)를 만든다. 파이썬 기본 기능만 쓴다.

웹 자동 업데이트(site/update.py), 라이트 앱의 'DB 업데이트', 집 PC 빌드(build_data.py)가 모두 이 파일을 쓴다.

  python dbgen.py <json/uma_data 폴더> <시뮬레이터 폴더> [그림 폴더]

시뮬레이터 폴더의 db/fixed.js, rules.json 은 읽기만 하고 db.js 와 img.js 만 바꾼다 (파일 모양은 pack.py).
검사에서 이상하면 Bad 를 내고 아무것도 바꾸지 않는다.
필요한 원본(.json): FILES. 그림 폴더: chara/{캐릭터}_{의상}.png, skill/{아이콘}.png, support/{카드}.png (앱의 json/uma_data/images 와 같다)
"""
import base64, gzip, hashlib, json, os, re, sys, time
try:
    from . import pack        # 앱에 묶어 넣을 때
except ImportError:
    import pack

FILES = {   # 저장 이름: GameTora 파일 이름 (앱의 uma_data_updater.MAIN_FILES 와 같다)
    'skills': 'skills', 'character-cards': 'character-cards', 'support-cards': 'support-cards', 'scenarios': 'scenarios',
    'te_ssr': 'training_events - Copy/ssr', 'te_sr': 'training_events - Copy/sr', 'te_friend': 'training_events - Copy/friend', 'te_group': 'training_events - Copy/group',
    'events_cm_jp': 'events/champions-meeting', 'events_cm_ko': 'ko/events/champions-meeting', 'events_loh_jp': 'events/league-of-heroes', 'events_loh_ko': 'ko/events/league-of-heroes'}
QMARK = '35a1235502055c127d8d3fc1ff9f0b00'   # GameTora 가 없는 아이콘 대신 주는 물음표 그림의 md5
FIX = ('distance_type', 'course_distance', 'ground_type', 'ground_condition', 'rotation', 'weather', 'season', 'track_id', 'time', 'running_style', 'motivation', 'is_basis_distance', 'corner_count', 'is_exist_skill_id', 'is_exist_chara_id', 'up_slope_random', 'up_slope_random_later_half', 'down_slope_random', 'is_dirtgrade')
SCN = {24: '해외 적성 Lv 합계', 26: 'U.A.F. 결승 우승 수', 27: '요리 Pt', 28: '연구 Lv', 30: '팬에게 받은 러브', 31: '발전 Pt'}
KIND = {'run': 's1', 'ldr': 's2', 'btw': 's3', 'cha': 's4', 'sho': 'd0', 'mil': 'd1', 'med': 'd2', 'lng': 'd3', 'tur': 't1', 'dir': 't2'}
PH = re.compile(r'^(phase|distance_rate|remain_distance|accumulatetime|is_finalcorner|is_last_straight|last_straight|is_lastspurt|lastspurt|corner|activate_count_(start|middle|end_after|later_half)|change_order_up|compete_fight_count|is_badstart)')


class Bad(Exception):
    """만든 자료가 이상하다. 쓰던 파일은 그대로다"""


def gz(o): return base64.b64encode(gzip.compress(pack.js(o).encode(), 9, mtime=0)).decode()
def kst(v): return time.strftime('%Y-%m-%d', time.gmtime(v + pack.KST)) if v else ''


def korean(s):
    """한국 서버에서 다른 조건과 효과(loc.ko)를 덮어쓴 스킬"""
    k = (s.get('loc') or {}).get('ko') or {}; a = {**s, **k}
    if g := s.get('gene_version'): a['gene_version'] = {**g, **(k.get('gene_version') or {})}
    return a


def skill_table(rows, fix):
    """엔진용 스킬 표. fix = GameTora 와 한국 클라이언트가 다른 스킬 {번호: [우리가 확인한 때의 GameTora 값, 바른 값]}.
    GameTora 값이 그 뒤로 바뀌었으면 보정하지 않고 GameTora 를 따르며, 그 번호를 돌려준다"""
    def groups(s):
        return [{'p': g.get('precondition', ''), 'c': g.get('condition', ''), 't': g.get('base_time', 0), 'cd': g.get('cd', 0), 'ts': g.get('time_scale', 1),
                 # [종류, 값, 대상, 값 배율 종류, 추가 발동, 대상 세부]
                 'e': [[e['type'], e['value'], e.get('target', 1), e.get('value_scale', 1), e.get('additional_activation', 0), e.get('target_details', 0)] for e in g['effects']]}
                for g in s.get('condition_groups') or []]
    out, stale = {}, []
    for s in rows:
        out[str(s['id'])] = {'r': s.get('rarity', 1), 'a': s.get('activation', 1), 'g': groups(s)}
        if g := s.get('gene_version'): out[str(g['id'])] = {'r': g.get('rarity', 1), 'a': g.get('activation', 1), 'inh': 1, 'g': groups(g)}
    for i, (was, use) in fix.items():
        if i not in out: continue
        if out[i] == was: out[i] = use
        elif out[i] != use: stale.append(i)
    return dict(sorted(out.items(), key=lambda t: int(t[0]))), stale


class Released:
    """한국 출시 여부와 스킬 이름 (앱의 dummy_matcher.UmaDB 와 같은 규칙)"""
    def __init__(self, skills, cards, base):
        self.raw, self.name, self.base, self.cards, self.by_unique = {}, {}, set(base), {int(c['card_id']): bool(c.get('release_ko')) for c in cards}, {}
        for c in cards:
            for u in c.get('skills_unique') or []: self.by_unique.setdefault(str(u), []).append(int(c['card_id']))
        for s in skills:
            i, n = str(s['id']), s.get('name_ko') or s.get('jpname') or ''
            self.raw[i], self.name[i] = s, n
            g = (s.get('gene_version') or {}).get('id')
            if not g and s.get('rarity') in (3, 4, 5) and len(i) == 6 and i[0] == '1': g = '9' + i[1:]   # GameTora 에 계승기 항목이 빠진 고유기
            if g: self.raw[str(g)], self.name[str(g)] = s, n

    def __call__(self, i):
        i = str(i); s = self.raw.get(i)
        if i in self.base or s and str(s['id']) in self.base: return True
        if not s or 'ko' in (s.get('unreleased') or []): return False
        own = [c for c in s.get('char') or [] if c in self.cards] if s.get('rarity') == 6 else self.by_unique.get(str(s['id']))
        return any(self.cards[c] for c in own) if own else 'ko' in (s.get('loc') or {})


def events(src, tracks, ids, rules, now=0):
    """대회 목록. 진행 중 → 한국 예정(가까운 순) → 한국 미정 → 한국 종료(최근 순).
    상태와 순서는 화면이 여는 날에 맞춰 다시 정한다 (web/core/base.js). 그래서 만든 날이 달라도 자료가 같으면 결과가 같다"""
    out = []
    for kind, ko in (('cm', '챔미'), ('loh', 'LOH')):
        jp, kr = ({e['id']: e for e in src[f'events_{kind}_{l}']} for l in ('jp', 'ko'))
        for n in sorted(set(jp) | set(kr)):
            j, k = jp.get(n) or {}, kr.get(n) or {}; r = (k or j).get('race') or {}; tid, s, e = int(r.get('track') or 0), k.get('start'), k.get('end') or k.get('start')
            if int(r.get('course_set') or 0) not in ids: continue
            st = 2 if not s else 1 if now < s else 0 if now <= e else 3
            name = (k.get('name') or j.get('name_en') or j.get('name') or '') if kind == 'cm' else ''
            title = f"{ko} {n}회{' ' + name if name else ''} · {tracks.get(str(tid), '')} {int(r.get('distance') or 0)}m {'더트' if r.get('ground') == 2 else '잔디'}"
            span = lambda a, b: f'{kst(a)}~{kst(b)[5:]}' if a else ''
            out.append(((st, (s, s, j.get('start'), -(s or 0))[st] or 0, n if st == 2 else 0),
                        [title, int(r['course_set']), int(r.get('season') or 1), int(r.get('weather') or 0), int(r.get('condition') or 0),
                         ('한섭 진행 중', '한섭 예정', '한섭 미정 (일섭 개최)', '한섭 종료')[st], span(s, k.get('end')) or '일섭 ' + span(j.get('start'), j.get('end')),
                         r.get('time') or 2, rules.get(f'{kind}{n}', {}).get('basis', ''), [s or 0, k.get('end') or 0, j.get('start') or 0]]))
    return [e for _, e in sorted(out, key=lambda t: t[0])]


def build(src, rules, fixed, pic):
    """src = {FILES 의 이름: 읽은 json}, pic(종류, 번호) = 그림 주소 또는 None → (db 자료, 그림 자료, 알림)"""
    D, note, ids = {}, [], {c[0] for c in fixed['courses']}
    raw = {str(s['id']): s for s in src['skills']}; gene = {str(s['gene_version']['id']): s for s in raw.values() if s.get('gene_version')}
    kr = Released(src['skills'], src['character-cards'], rules['kr_base']); cov, EVO = rules['coverage'], rules['evo']
    table, stale = skill_table([korean(s) for s in src['skills']], rules['skill_fix'])
    if stale: note.append('GameTora 값이 바뀌어 한국 보정을 뺀 스킬: ' + ' '.join(stale))
    D['eskills'], D['ours_skills'] = gz(table), sorted(map(int, table))
    # 화면용 스킬 표는 GameTora 값 그대로 (보정 전)
    conv = {}
    for i, t in skill_table([korean(s) for s in src['skills']], {})[0].items():
        s = raw.get(i) or gene[i]
        conv[i] = {'rarity': t['r'], 'group_id': int(i) // 10, 'group_rate': rules['rate'].get(i, 1),
                   'details': [{'precondition': g['p'], 'condition': g['c'], 'float_ability_time': g['t'],
                                'abilities': [{'ability_type': e[0], 'float_ability_value': e[1], 'target_type': e[2], 'ability_value_usage': e[3]} for e in g['e']]} for g in t['g']]}
    D['events'] = events(src, fixed['tracks'], ids, rules['events'])
    D['skills'] = {}; D['sk2'] = {}   # sk2: 스킬 도감용 [일본어 이름, 영어 이름, 분류 태그, [[기본 지속(1/10000초), [[효과 종류, 값]…], 조건, 미리 조건]…]]
    for i in conv:
        s = raw.get(i) or gene.get(i) or {}; g = (s.get('gene_version') or {}) if i not in raw else s
        n = kr.name[i]; D['skills'][i] = [n, g.get('desc_ko') or s.get('desc_ko') or s.get('jpdesc') or '', g.get('iconid') or s.get('iconid') or 0, conv[i]['rarity'], int(kr(i)), conv[i]['group_id'], *(cov.get(i, []))]
        D['sk2'][i] = [s.get('jpname') or '', s.get('enname') or s.get('name_en') or '', ' '.join(s.get('type') or []), [[c.get('base_time', 0), [[e.get('type'), e.get('value')] for e in c.get('effects', [])], c.get('condition') or '', c.get('precondition') or ''] for c in (g.get('condition_groups') or s.get('condition_groups') or [])]]
    D['inh'] = {i: int(g) for g, s in gene.items() if (i := str(s['id'])) in conv and g in conv}   # 고유기 → 계승기 번호. 앞자리만 9로 바꾼 번호가 아닌 것도 있다 (111091 → 92111091)
    D['est'] = {i: f'{SCN[u]}에 따라 커지는 효과를 최대치로 계산합니다' for i, c in conv.items() for d in c['details'] for a in d['abilities'] if (u := a['ability_value_usage']) in SCN and a['ability_type']}
    # 같은 계열 안의 단계. 원본 DB에 없는 새 스킬은 모두 1로 들어 있어서 등급(일반<금색)과 ○◎× 로 다시 매긴다
    D['rate'] = {i: conv[i]['group_rate'] for i in conv}; grp = {}
    for i, c in conv.items():
        if i[0] != '9' and c['rarity'] < 3: grp.setdefault(c['group_id'], []).append(i)
    for g in grp.values():
        jp = {i: (raw.get(i) or {}).get('jpname') or '' for i in g}; up = sorted((i for i in g if D['rate'][i] > 0 and not jp[i].endswith('×')), key=lambda i: (conv[i]['rarity'], jp[i].endswith('◎'), -int(i)))
        for i in g:
            if jp[i].endswith('×'): D['rate'][i] = -1
        for k, i in enumerate(up, 1): D['rate'][i] = k
    fam = {}
    for i, c in conv.items():
        if i[0] != '9' and c['rarity'] < 3 and D['rate'][i] > 0: fam.setdefault(c['group_id'], []).append((D['rate'][i], int(i)))
    D['low'] = {i: [x for r, x in sorted(fam[g], reverse=True) if r < rr] for g in fam for rr, i in fam[g] if len(fam[g]) > 1}   # 먼저 사야 하는 아래 단계
    D['cost'] = {i: raw[i]['cost'] for i in conv if i in raw and raw[i].get('cost') and raw[i]['rarity'] < 3}
    D['evo'], D['evoS'], D['evoC'] = {}, {}, {}   # 의상별, 시나리오별 [진화, 원본], 진화 조건
    for i, s in raw.items():
        p = s.get('pre_evo')
        if s['rarity'] == 6 and p and p.get('card_id') and i in conv and str(p['old']) in conv and kr(i): D['evo'].setdefault(p['card_id'], []).append([int(i), p['old']])
        if s['rarity'] == 6 and p and p.get('scenario_id') and i in conv and str(p['old']) in conv and cov.get(i, [1])[0]: D['evoS'].setdefault(p['scenario_id'], []).append([int(i), p['old']])
    for L2 in [*D['evo'].values(), *D['evoS'].values()]:
        for n, o in L2:
            D['evoC'][n] = EVO.get(str(n), {}).get('cond', []); ic = D['skills'][str(n)][2]
            # 그림이 없거나 물음표 그림(앱이 받을 때 아직 없던 시나리오 아이콘)이면 원본 스킬과 같은 종류의 진화 아이콘으로
            if not pic('icons', ic) or ic in (20311, 20312, 20316): D['skills'][str(n)][2] = D['skills'][str(o)][2] // 10 * 10 + 6
    # 진화 조건의 '○○ 스킬 n개'를 세기 위한 분류
    D['kind'] = {}
    for i, c in conv.items():
        if i in raw and (raw[i]['rarity'] < 3 or raw[i]['rarity'] == 6):
            k = {KIND[t] for t in raw[i]['type'] if t in KIND}
            for d in c['details']:
                for a in d['abilities']:
                    if a['ability_type'] and a['float_ability_value'] > 0: k.add({27: 'speed', 22: 'speed', 31: 'accel', 9: 'reco', 28: 'lane'}.get(a['ability_type'], 'green' if a['ability_type'] < 6 else ''))
            if k - {''}: D['kind'][i] = sorted(k - {''})
    D['sup'] = [[s['support_id'], s['name_ko'], s.get('title_ko') or s['title_ja'], s['rarity'], [x for x in s['hints']['hint_skills'] if str(x) in conv and kr(x)], [x for x in s['event_skills'] if str(x) in conv and kr(x)], s['type']] for s in sorted(src['support-cards'], key=lambda s: (s['rarity'], s.get('release_ko') or ''), reverse=True) if s.get('release_ko')]
    # 서포트 카드 이벤트의 상위(금) 스킬 힌트 레벨: [최소, 최대]. 선택지와 성공·실패에 따라 다르고, 여러 이벤트에서 얻으면 더해진다 (최대 5)
    def gold_hints():
        ev = {}
        def walk(k, x, only=None):
            if not isinstance(x, list): return
            if len(x) >= 2 and isinstance(x[0], (str, int)) and isinstance(x[1], list) and x[1] and all(isinstance(c, list) and len(c) == 2 and isinstance(c[0], str) for c in x[1]): ev.setdefault(k, []).append((x[0] if isinstance(x[0], int) and x[0] >= 10000 else only, x[1])); x = x[2:]
            if len(x) == 2 and isinstance(x[0], int) and x[0] >= 10000 and isinstance(x[1], list): only = x[0]
            for y in x: walk(k, y, only)
        for n in ('ssr', 'sr', 'friend', 'group'):
            for r in src[f'te_{n}']: walk(r[0], r[1:])
        out, miss = {}, []
        for s in D['sup']:
            for g in s[5]:
                if D['skills'][str(g)][3] != 2: continue
                lo, hi, one = 0, 0, []
                for only, ch in ev.get(s[0], []) + ev.get(charof[s[0]], []):
                    if only and only != s[0]: continue
                    per = [[int(v) for r in c[1] for v in ([r[1]] if r[0] == 'sk' and len(r) > 2 and r[2] == g else [p for q in r[2] if q.get('d') == g for p in [q['v']]] if r[0] == 'sr' and len(r) > 2 and isinstance(r[2], list) and all(isinstance(q, dict) for q in r[2]) else []) for v in re.findall(r'\d+', str(v))] for c in ch]
                    al = [v for p in per for v in p]
                    if not al: continue
                    one += al; hi += max(al); lo += min(al) if all(per) else 0
                if one: out.setdefault(s[0], {})[g] = [min(5, max(lo, min(one))), min(5, hi)]
                else: miss.append((s[1], s[2], D['skills'][str(g)][0]))
        note.append(f'카드 금색 힌트 {sum(map(len, out.values()))}, 자료 없음 {len(miss)}'); return out
    charof = {s['support_id']: s['char_id'] for s in src['support-cards']}
    D['gh'] = gold_hints()
    # 그림이 없거나 GameTora 가 물음표 그림을 주는 스킬(본능의 가교 등)은 기본 속도 아이콘으로. 진짜 그림이 생기면 저절로 그것을 쓴다
    for i, v in D['skills'].items():
        if pic('icons', v[2]): continue
        new = {1: 20011, 2: 20012}.get(v[3]) if any(a['ability_type'] in (27, 22) for d in conv[i]['details'] for a in d['abilities']) else None
        note.append(f"아이콘 {'바꿈' if new else '없음'} {i} {v[0]} {v[2]} {new or ''}")
        if new: v[2] = new
    cards = [{'id': int(c['card_id']), 'n': c.get('name_ko') or c.get('name_jp') or '', 't': c.get('title_ko') or c.get('title_jp') or '', 'a': list(c.get('aptitude') or []), 'u': list(c.get('skills_unique') or []), 'ko': int(bool(c.get('release_ko')))} for c in src['character-cards']]
    rawc = {int(c['card_id']): c for c in src['character-cards']}
    own = lambda c: [s for k in ('skills_innate', 'skills_awakening', 'skills_event') for s in (rawc[c['id']].get(k + '_ko') or rawc[c['id']].get(k) or []) if str(s) in conv and kr(s)]
    D['cards'] = [[c['id'], c['n'], c['t'], ''.join(c['a']), c['u'], c['ko'], own(c)] for c in cards]
    D['cev'] = {c['id']: v for c in cards if (v := [s for s in (rawc[c['id']].get('skills_event_ko') or rawc[c['id']].get('skills_event') or []) if str(s) in conv and kr(s)])}   # 그중 캐릭터 이벤트로 얻는 것 (마신표 팝업)
    def lim(c):   # 스킬이 요구하는 거리·각질·바닥. 조건의 모든 갈래에 들어 있을 때만 제한으로 본다
        br = [b + '&' + (d.get('precondition') or '') for d in c['details'] if d['condition'] for b in d['condition'].split('@')]
        out = []
        for k in ('distance_type', 'running_style', 'ground_type'):
            v = [set(re.findall(k + r'==(\d)', b)) for b in br]
            out.append(sorted(int(x) for x in set().union(*v)) if v and all(v) else 0)
        return out
    D['lim'] = {i: l for i in conv if any(l := lim(conv[i]))}
    def fixed(c):   # 레이스 전에 정해지는 조건만: [발동조건 묶음][사전조건, 조건][갈래][항목]
        f = lambda s: [[[FIX.index(m[1]), m[2], int(m[3])] for x in b.split('&') if (m := re.match(r'([a-z_0-9]+)(==|!=|>=|<=|>|<)(-?\d+)$', x)) and m[1] in FIX] for b in s.split('@')]
        return [[f(d.get('precondition') or ''), f(d['condition'])] for d in c['details'] if d['condition']]
    # 육성 시나리오 상한: 1200 + 시나리오가 더해 주는 값(scenarios.json stats). GameTora 시나리오 페이지의 기본 상한과 같다
    D['scn'] = [[s['id'], s.get('name_ko') or s['name_ja'], [1200 + v for v in s['stats']], s['hard_caps'][:5], kst(s.get('start_ko')), kst(s.get('start_ja'))] for s in sorted(src['scenarios'], key=lambda s: s.get('start_ja') or 0)]
    # 다른 스킬이 몇 개 발동해야 켜지는 스킬: {스킬: [종류, 개수]}. 갈래가 여럿이면 가장 쉬운 것
    CK = {'start': '초반', 'middle': '중반', 'end_after': '종반', 'later_half': '후반', 'all': '', 'heal': '회복'}
    def needs(c):
        o = []
        for d in c['details']:
            if d['condition']:
                for b in d['condition'].split('@'):
                    m = re.search(r'activate_count_(start|middle|end_after|later_half|all|heal)(>=|>)(\d+)', b); o.append((m[1], int(m[3]) + (m[2] == '>')) if m else None)
        return None if not o or None in o else list(min(o, key=lambda x: x[1]))
    D['dep'] = {i: v for i, c in conv.items() if (v := needs(c))}
    # 초반(0구간)에 발동을 세는 스킬: 레이스 내내 도는 패시브와 초반 조건 스킬
    D['heal'] = [int(i) for i, c in conv.items() if any(a['ability_type'] == 9 and a['float_ability_value'] > 0 and a['target_type'] == 1 for d in c['details'] for a in d['abilities'])]
    # 짝지은 비교에서 빈자리를 채울 스킬: 거리가 안 맞아 절대 안 켜지고 난수 구간도 없는 일반 스킬. 스킬 수가 같아야 같은 시드의 판이 덜 흔들린다
    D['nul'] = [int(i) for i, c in conv.items() if c['rarity'] == 1 and D['skills'].get(i, [0] * 5)[4] and i[0] != '9' and all('distance_type==' in d['condition'] and 'random' not in d['condition'] and '@' not in d['condition'] and d['float_ability_time'] > 0 and 'activate' not in d['condition'] for d in c['details'] if d['condition'])]
    D['early'] = [int(i) for i, c in conv.items() if any(d['float_ability_time'] == -1 and d['condition'] or re.search(r'(^|[&@])(phase|phase_random|phase_firsthalf|phase_firsthalf_random|phase_laterhalf_random|phase_laterhalf|phase_firstquarter_random)==0(?!\d)', d['condition']) for d in c['details'])]
    # 발동 구간을 나눌 때 보는 조건만 추린다: [조건, 앞 조건, 레이스 전에 정해지는 효과인지] (상세마다 하나)
    def cut(c): return '@'.join('&'.join(x for x in b.split('&') if PH.match(x) and not x.startswith(('corner_count', 'remain_distance_viewer'))) for b in (c or '').split('@'))
    D['ph'] = {i: [[cut(d['condition']), cut(d.get('precondition')), int(d['float_ability_time'] == -1 or any(a['ability_type'] == 10 for a in d['abilities']))] for d in c['details'] if d['condition']] for i, c in conv.items() if D['skills'][i][4]}
    D['fixk'] = FIX; D['fix'] = {i: v for i, c in conv.items() for v in [fixed(c)] if any(b for d in v for p in d for b in p)}
    P = lambda kind, ids: {i: p for i in ids if (p := pic(kind, i))}
    img = {'faces': P('faces', [c['id'] for c in cards]), 'icons': P('icons', sorted({v[2] for v in D['skills'].values()})), 'supi': P('supi', [s[0] for s in D['sup']])}
    return json.loads(pack.js(D)), json.loads(pack.js(img)), note


def check(db, img, old, old_img):
    """새 자료가 쓸 만한지. 이상하면 Bad"""
    bad = []
    for k in old:
        if k not in db: bad.append(f'{k} 없음'); continue
        a, b = len(old[k] or ()), len(db[k] or ())
        # 게임 자료는 늘기만 한다. 조금 줄면 GameTora 가 고친 것으로 보고, 많이 줄면 잘못 받은 것으로 본다
        if type(db[k]) is not type(old[k]) or b < a - max(3, a * .02): bad.append(f'{k} {a} → {b}')
    for what, f in (('한국 출시 스킬', lambda d: sum(bool(v[4]) for v in d['skills'].values())), ('한국 출시 캐릭터', lambda d: sum(bool(c[5]) for c in d['cards'])),
                    ('한국 일정이 있는 대회', lambda d: sum('일섭' not in e[6] for e in d['events']))):
        if 'skills' in db and f(db) < f(old) - 2: bad.append(f'{what} {f(old)} → {f(db)}')
    for k in old_img:
        if len(img.get(k) or ()) < len(old_img[k]) - 3: bad.append(f'그림 {k} {len(old_img[k])} → {len(img.get(k) or ())}')
    for k, i, all_ in (('skills', 0, .001), ('cards', 1, 0), ('sup', 1, 0)):
        v = list(db[k].values()) if isinstance(db[k], dict) else db[k]
        if sum(not x[i] for x in v) > len(v) * all_: bad.append(f'{k} 이름이 빈 것 {sum(not x[i] for x in v)}개')
    for k, n in (('faces', len(db['cards'])), ('supi', len(db['sup']))):
        if len(img[k]) < n * .97: bad.append(f'그림 {k} {len(img[k])}/{n}')
    lost = [c[0] for c in db['cards'] for s in c[4] if str(s) not in db['skills']]
    if lost: bad.append(f'고유 스킬이 스킬 표에 없는 캐릭터 {lost[:5]}')
    if bad: raise Bad(' / '.join(bad))


def update(raw_dir, root, images=None, fetch=None, web=False):
    """root 의 db.js, img.js 를 새로 만든다. 바뀐 것이 없으면 파일을 건드리지 않는다.
    fetch(종류, 번호) = 그림 바이트 또는 None (웹 업데이트가 새 그림을 받을 때만 준다)
    → {'changed': [바뀐 파일], 'made': 날짜, 'note': [알림], 'new': {무엇: [이름]}}"""
    J = lambda p: json.load(open(p, encoding='utf-8'))
    try:
        fixed, old, old_img = (pack.read(root, n) for n in ('fixed', 'db', 'img')); rules = J(os.path.join(root, 'db', 'rules.json'))
        src = {n: J(os.path.join(raw_dir, n + '.json')) for n in FILES}
    except (OSError, ValueError) as e:
        raise Bad(f'자료를 읽지 못함: {e}') from e
    if fixed['fmt'] != pack.FMT: raise Bad(f"자료 형식이 다름: {fixed['fmt']} / {pack.FMT}")
    seen = {}

    def pic(kind, i):
        if (kind, i) in seen: return seen[kind, i]
        v = old_img['d'][kind].get(str(i))
        if not v:
            b, p = None, images and os.path.join(images, *{'faces': ('chara', f'{int(i) // 100}_{i}.png'), 'icons': ('skill', f'{i}.png'), 'supi': ('support', f'{i}.png')}[kind])
            if p and os.path.exists(p):
                with open(p, 'rb') as h: b = h.read()
            elif fetch: b = fetch(kind, i)
            if b and b[:4] == b'\x89PNG' and hashlib.md5(b).hexdigest() != QMARK: v = 'data:image/png;base64,' + base64.b64encode(b).decode()
        seen[kind, i] = v
        return v
    try:
        db, img, note = build(src, rules, fixed['d'], pic)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as e:   # GameTora 가 파일 모양을 바꿨다
        raise Bad(f'GameTora 자료 모양이 달라짐: {type(e).__name__} {e}') from e
    check(db, img, old['d'], old_img['d'])
    new = {'캐릭터': [f'{c[1]} {c[2]}' for c in db['cards'] if c[5] and c[0] not in {x[0] for x in old['d']['cards'] if x[5]}],
           '서포트 카드': [f'{s[1]} {s[2]}' for s in db['sup'] if s[0] not in {x[0] for x in old['d']['sup']}],
           '스킬': [v[0] for i, v in db['skills'].items() if v[4] and not (old['d']['skills'].get(i) or [0] * 5)[4]]}
    parts = {n: d for n, d, o in (('db', db, old), ('img', img, old_img)) if pack.version(n, d) != o['ver']}
    if parts: pack.save(root, parts, web)
    return {'changed': list(parts), 'made': pack.today() if parts else old['made'], 'note': note, 'new': {k: v for k, v in new.items() if v}}


if __name__ == '__main__':
    try:
        r = update(*sys.argv[1:4])
    except Bad as e:
        sys.exit(f'DB 를 바꾸지 않았습니다. {e}')
    print('\n'.join(r['note'])); print('바뀐 파일:', ', '.join(r['changed']) or '없음', r['made'], r['new'] or '')
