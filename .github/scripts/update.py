#!/usr/bin/env python3
# 星轮猎手 · 公开排行榜同步脚本
# 从公共消息通道拉取全量成绩 → 过滤测试脏数据 → 归并 v2/v3 → 生成 data/leaderboard.json 供 GitHub Pages / 游戏读取
import hashlib, json, os, re, sys, time, unicodedata, urllib.request
from datetime import datetime, timedelta, timezone

TOPIC = 'xl6_lb_v2_r8m4t2q9w5x3'
HOSTS = ['https://ntfy.envs.net', 'https://ntfy.mzte.de']
IGNORE_TS = {1797950077560,1797950081665,1797950093760,1797950097432,1797950106706,1797950111802,1797950175632,1797950188559,1797950195498}
# v81.0 紧急修复：测试/诊断机器人的 cid 永久拉黑（本地回归与探针曾误发到公共通道，必须从榜单与 UID 注册表剔除）
TEST_CIDS = {
    # v74/v75 诊断脚本「诊断玩家」u=99
    'c3607095c18df448484','c6c84fd6f73344d8c8a','cc0c10e569a7a463caa','c3c829ae9ee82478a9e','cce11d1b01e8c4a3395',
    'c349d36aaeaa9492c85','c06887b6e6c494ef988','cc3e46b63f50d4b578c','ca485770d8240471faa','c28b17a1b35d04a94ba','caa083ee80da54c098d',
    # 本地回归/改名/昵称探针误发（违规昵称986140、毛巴鸡）
    'c2ddabf810dc747ac8d','c7470f7fcec5f4b88ae',
    # 未注册默认名「无名猎手」的自动化测试记录
    'cc7d1beea60384aa48b','c12292a91d73d420ebc','cc838d920154c4819b8','c316952befdb1443d8a','c093504cdb2764a54b1',
    'cef7469019da84834aa','cf89e7dfcbd964c2697','cefa4ca850cfe46d3b6','c2e7a063d409b443cae','c2c0e1e9ded154877b8',
    'cc68ea78df20c4611bb','cbcdd034464ac4c4898','cebc8bfcd2b464ad8a9','cc31f167223684349b5','c4435c6c6ea6b44a497',
    'c5e30ee4423ef47e2ac','c18cb3e3a060249159e','ce6e66f4d288b4b858a',
    # v69–v74 早期探针夹具（闻鸢/1212/无名猎手/甲/乙/丙/A/B/星岚/夜航）留下的大量合成历史记录
    'legacy:闻鸢','legacy:1212','legacy:无名猎手','legacy:甲','legacy:乙','legacy:丙','legacy:A','legacy:B','legacy:星岚','legacy:夜航',
}
# 新客户端用 cid 哈希生成 [100000, 900099999] 的稳定 UID；旧客户端 max+1 产生的 15/99/100/101/102 等临时号一律作废重排
LB_UID_MIN = 100000
# 玩家手动申诉：真实玩家 cd0f5...（现名 夜航）被旧临时号逻辑改成 UID100，恢复为原账号 UID14（与历史 cid 同一账号）
UID_OVERRIDES = {'cd0f5b1606a70410eb4': 14}
TRIAL_LEN = 3
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UID_FILE = os.path.join(ROOT, 'data', 'uids.json')
REDEEM_FILE = os.path.join(ROOT, 'data', 'redeem.json')
CID_RE = re.compile(r'^[A-Za-z0-9_\-]{6,40}$')

GOLD_MAX = 99999999
GOLD_REJECTED = []


def fetch(host):
    req = urllib.request.Request(host + '/' + TOPIC + '/json?poll=1&since=all', headers={'User-Agent': 'StarwheelHunter-Leaderboard/1.0', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(req, timeout=18) as r:
        return r.read().decode('utf-8', 'ignore').splitlines()

def parse(lines):
    out = []
    for line in lines:
        if not line.strip(): continue
        try: ev = json.loads(line)
        except Exception: continue
        if ev.get('event') != 'message': continue
        msg = ev.get('message')
        try: d = json.loads(msg) if isinstance(msg, str) else msg
        except Exception: continue
        if not isinstance(d, dict) or d.get('v') not in (2, 3): continue
        ts = int(d.get('ts') or 0)
        if ts in IGNORE_TS: continue
        n = str(d.get('n') or '').strip()[:12]
        if not n: continue
        # v70.2：f 是累计通关关卡总数（旧记录用重数 t×3 还原下限）
        _f = max(0, min(9999, int(d.get('f') or 0)))
        _t = max(0, min(3333, int(d.get('t') or 0)))
        f = max(_f, min(9999, _t * TRIAL_LEN))
        p = max(0, int(d.get('p') or 0))
        pw = max(0, int(d.get('pw') or 0)) if d.get('v') == 3 else 0
        dp = None
        if d.get('dp') is not None:
            try: dp = int(d.get('dp'))
            except Exception: dp = None
        pd = str(d.get('pd') or '').strip()
        if pd and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', pd): pd = ''
        rec = {'v': 3 if d.get('v') == 3 else 2, 'n': n, 'f': f, 'p': p, 'pw': pw,
               't': _t, 'w': 1 if d.get('w') else 0,
               'd': max(0, int(d.get('d') or 0)), 'k': max(0, int(d.get('k') or 0)), 'ts': ts}
        if d.get('g') is not None:
            try:
                _g = max(0, min(9999999999, int(d.get('g'))))
                if _g <= GOLD_MAX: rec['g'] = _g
                else: GOLD_REJECTED.append(_g)
            except Exception: pass
        if dp is not None: rec['dp'] = dp
        if pd: rec['pd'] = pd
        cid = str(d.get('cid') or '').strip()
        if cid and (cid.startswith('legacy:') or not CID_RE.match(cid)): cid = ''
        if cid and cid in TEST_CIDS: continue
        if cid: rec['cid'] = cid
        if d.get('u') is not None:
            try:
                u = int(d.get('u'))
                if 0 <= u <= 999999999: rec['u'] = u
            except Exception: pass
        if d.get('reg'): rec['reg'] = 1
        if d.get('claim'):
            cl = filter_name(str(d.get('claim')).strip()[:12])
            if cl: rec['claim'] = cl
        if d.get('rename'): rec['rename'] = 1
        reps = d.get('replaces')
        if isinstance(reps, dict): reps = list(reps.keys())
        if isinstance(reps, list):
            reps = [str(x).strip()[:12] for x in reps if str(x).strip()]
            if reps: rec['replaces'] = reps
        if d.get('from'): rec['replaces'] = list(dict.fromkeys((rec.get('replaces') or []) + [str(d.get('from')).strip()[:12]]))
        out.append(rec)
    return out

# v71.0：违规昵称统一为「违规昵称 + 六位数字」（同一账号/cid 稳定派生，旧惩罚名一并迁移）
PENALTY_PREFIX = '违规昵称'
PENALTY_OLD = ('孙俊伟', '孙俊伟个🐔⑧', '孙俊伟💩', '孙俊伟🐔⑧')
def penalty_name(seed):
    h = hashlib.sha1(('xl6-penalty:' + str(seed or '')).encode('utf-8')).hexdigest()
    return PENALTY_PREFIX + str(100000 + int(h[:12], 16) % 900000)
def is_penalty_name(n):
    n = str(n or '').strip()
    if re.fullmatch(r'违规昵称\d{6}', n): return True
    return n in PENALTY_OLD
JIAN_CHARS = '建剑健舰见件简渐荐践鉴键箭监间减检拣捡柬茧俭剪坚兼肩艰奸尖煎溅涧谏贱缄蒹搛戋笺缣鹣犍毽劒劍艦見簡漸薦踐鑑鍵監間減檢撿繭儉堅兼艱姦尖'
WEI_CHARS = '伟威维卫围违委尾纬伪巍唯惟韦炜玮娓萎畏喂慰苇为位味未胃谓尉蔚魏薇微嵬闱沩偉維衛圍違緯偽韋煒瑋娓萎畏餵慰葦為位味未胃謂尉蔚魏'
_TRANS = str.maketrans({'а':'a','в':'b','е':'e','к':'k','м':'m','н':'h','о':'o','р':'p','с':'c','т':'t','у':'y','х':'x','і':'i','ј':'j','ѕ':'s','α':'a','β':'b','ε':'e','ι':'i','κ':'k','ν':'v','ο':'o','ρ':'p','τ':'t','υ':'u','χ':'x'})
_SEP = re.compile(r"[\s\u200b-\u200f\u2060\ufeff·•・_\-—–.。,，、!！?？#*~'\"`|\\/()（）\[\]【】{}<>《》:：;；]")
def name_violation(raw):
    norm = unicodedata.normalize('NFKC', str(raw or '')).lower()
    norm = ''.join(_TRANS.get(ch, ch) for ch in norm)
    norm = _SEP.sub('', norm)
    cjk = ''.join(ch for ch in norm if '\u3400' <= ch <= '\u9fff')
    if '建伟' in cjk or '建偉' in cjk: return 'literal'
    for i in range(len(cjk) - 1):
        if cjk[i] in JIAN_CHARS and cjk[i + 1] in WEI_CHARS: return 'evade'
    if re.search(r'(?:jian|jien|jan|jain)(?:wei|wai|way|vei|wey|伟|威|维|卫|围|违|偉|維|衛|圍|違)', norm): return 'evade'
    if re.search(r'[建剑健舰见件简渐荐践鉴键箭监间减检拣捡柬茧俭剪坚兼肩艰奸尖](?:wei|wai|way|vei|wey)', norm): return 'evade'
    lat = re.sub(r'[^a-z0-9@$]', '', norm)
    lat = (lat.replace('1','i').replace('3','e').replace('4','a').replace('5','s').replace('7','t').replace('0','o').replace('@','a').replace('$','s'))
    if re.search(r'(?:jianwei|jienwei|janwei|jainwei|jianwai|jianway|jianvei|jianwey|jianwee|jianewi|janeewi)', lat): return 'evade'
    if lat in ('jw', 'jv'): return 'evade'
    return ''

def filter_name(n, seed=None):
    n = str(n or '').strip()[:12]
    if is_penalty_name(n):
        return n if re.fullmatch(r'违规昵称\d{6}', n) else penalty_name(seed or n)
    k = name_violation(n)
    if k in ('evade', 'literal'): return penalty_name(seed or n)
    return n

def load_snapshot(path):
    """读取上一版 leaderboard.json 作为历史底稿，避免公共消息通道 12 小时过期把老玩家纪录清空。"""
    out = []
    try:
        with open(path, encoding='utf-8') as f: data = json.load(f)
    except Exception:
        return out
    for e in (data.get('records') or []):
        if not isinstance(e, dict): continue
        cid = str(e.get('cid') or '').strip()
        if cid and cid in TEST_CIDS: continue
        n = filter_name(str(e.get('n') or '').strip()[:12], cid or None)
        if not n: continue
        rec = {'v': 3 if e.get('v') == 3 else 2, 'n': n,
               'f': max(0, min(9999, int(e.get('f') or 0))), 'p': max(0, int(e.get('p') or 0)),
               'pw': max(0, int(e.get('pw') or 0)), 't': max(0, min(3333, int(e.get('t') or 0))),
               'w': 1 if e.get('w') else 0, 'd': max(0, int(e.get('d') or 0)),
               'k': max(0, int(e.get('k') or 0)), 'ts': max(0, int(e.get('ts') or 0))}
        if e.get('g') is not None:
            try:
                _g = max(0, min(9999999999, int(e.get('g'))))
                if _g <= GOLD_MAX: rec['g'] = _g
            except Exception: pass
        if e.get('dp') is not None:
            try: rec['dp'] = int(e.get('dp'))
            except Exception: pass
        pd = str(e.get('pd') or '').strip()
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', pd): rec['pd'] = pd
        if cid: rec['cid'] = cid
        if e.get('u') is not None:
            try:
                u = int(e.get('u'))
                if 0 <= u <= 999999999: rec['u'] = u
            except Exception: pass
        out.append(rec)
    return out

def norm_name(n, renames):
    cur = filter_name(n)
    if is_penalty_name(cur): return cur
    for _ in range(12):
        nx = filter_name(renames.get(cur, cur))
        if not nx or nx == cur: break
        cur = nx
        if is_penalty_name(cur): break
    return cur

def rec_uid_key(e):
    if isinstance(e.get('u'), int): return ('u', e['u'])
    if e.get('cid'): return ('c', e['cid'])
    return ('n', e.get('n'))

def board(records, key):
    best = {}
    for e in records:
        v = e.get(key, 0)
        if v <= 0: continue
        k = rec_uid_key(e)
        cur = best.get(k)
        if cur is None or v > cur.get(key, 0) or (v == cur.get(key, 0) and e.get('ts', 0) and e.get('ts', 0) < cur.get('ts', 0)):
            best[k] = e
    arr = list(best.values())
    arr.sort(key=lambda e: (-e.get(key, 0), -e.get('f', 0), -e.get('p', 0), e.get('ts', 0), e.get('u', 999999999)))
    return arr[:60]

def weekly_profit_board(records, week_start_str, week_end_str, week_start_ms):
    """赌王·本周（v82.45 起每周一 00:00 北京时间重置）：新客户端按 pd 落在本周一~周日区间的 dp 最新值聚合；旧客户端回退到本周内 ts 的历史最高 p。"""
    groups = {}
    for e in records:
        ts = int(e.get('ts') or 0)
        pd = str(e.get('pd') or '').strip()
        pd_valid = bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', pd))
        has_pd = pd_valid and (week_start_str <= pd <= week_end_str)
        if has_pd:
            try: v = int(e.get('dp') or 0)
            except Exception: v = 0
        elif pd_valid:
            # 新客户端的跨周旧记录：即使上传时间在本周，也不能拿历史最高 p 冒充本周净盈利
            continue
        else:
            if ts < week_start_ms: continue
            v = max(0, int(e.get('p') or 0))
        k = rec_uid_key(e)
        cur = groups.get(k)
        if cur is None:
            groups[k] = {'v': v, 'ts': ts, 'raw': e, 'has_pd': has_pd, 'selected_pd': has_pd}
            continue
        if has_pd:
            # 新格式记录一旦出现，就以最新一条 dp 为准；旧 p 只在尚无新格式时兜底
            if ts >= cur['ts']:
                cur['v'] = v; cur['ts'] = ts; cur['raw'] = e; cur['has_pd'] = True; cur['selected_pd'] = True
        elif not cur['has_pd']:
            if v > cur['v'] or (v == cur['v'] and ts and ts < cur['ts']):
                cur['v'] = v; cur['ts'] = ts; cur['raw'] = e; cur['selected_pd'] = False
    arr = []
    for g in groups.values():
        if g['v'] <= 0 or not g.get('raw'): continue
        e = dict(g['raw'])
        e['p'] = max(0, int(g['v']))
        if g.get('selected_pd'):
            e['dp'] = int(g['v']); e['pd'] = week_start_str
        else:
            e['dp'] = None; e['pd'] = ''
        e['ts'] = int(g['ts'] or e.get('ts') or 0)
        arr.append(e)
    arr.sort(key=lambda e: (-int(e.get('p') or 0), -int(e.get('f') or 0), -int(e.get('pw') or 0),
                            int(e.get('ts') or 0), int(e.get('u', 999999999))))
    return arr[:50]

def forbes_board(records):
    """福布斯榜：按金币总资产实时排名，前 50 名；同一玩家取时间最新一条带 g 的记录（金币可增可减）。"""
    latest = {}
    for e in records:
        if e.get('g') is None: continue
        try: g = max(0, min(9999999999, int(e.get('g') or 0)))
        except: continue
        if g > GOLD_MAX: continue
        k = rec_uid_key(e); ts = int(e.get('ts') or 0)
        cur = latest.get(k)
        if cur is None or ts > cur[0] or (ts == cur[0] and g >= cur[1]):
            latest[k] = (ts, g, e)
    arr = []
    for k, (ts, g, e) in latest.items():
        if g <= 0: continue
        o = dict(e); o['g'] = g; o['ts'] = ts
        arr.append(o)
    arr.sort(key=lambda e: (-int(e.get('g') or 0), -int(e.get('f') or 0), -int(e.get('p') or 0),
                            int(e.get('ts') or 0), int(e.get('u', 999999999))))
    return arr[:50]

def load_registry():
    reg = {}
    try:
        with open(UID_FILE, encoding='utf-8') as f: reg = json.load(f)
    except Exception: reg = {}
    if not isinstance(reg, dict): reg = {}
    by = {}
    used = set()
    raw = reg.get('byCid') if isinstance(reg.get('byCid'), dict) else {}
    for k, v in raw.items():
        if not isinstance(k, str) or not k or k in TEST_CIDS: continue
        try: u = int(v)
        except Exception: continue
        if u < 0 or u > 999999999 or u in used: continue
        by[k] = u; used.add(u)
    try: nxt = int(reg.get('next') or 0)
    except Exception: nxt = 0
    if nxt < 0: nxt = 0
    # next 是小号顺序兜底指针：不能被稳定哈希 UID（>=100000）抬高
    while nxt in used: nxt += 1
    claims = {}
    rc = reg.get('legacyClaims') if isinstance(reg.get('legacyClaims'), dict) else {}
    for k, v in rc.items():
        nn = filter_name(str(k or '').strip()[:12]); vv = str(v or '')
        if nn and not is_penalty_name(nn) and CID_RE.match(vv): claims[nn] = vv
    claim_at = {}
    ra = reg.get('legacyClaimAt') if isinstance(reg.get('legacyClaimAt'), dict) else {}
    for k, v in ra.items():
        nn = filter_name(str(k or '').strip()[:12])
        if is_penalty_name(nn): continue
        try: ts = int(v)
        except Exception: continue
        if nn: claim_at[nn] = max(0, ts)
    return by, claims, claim_at, nxt

def write_json_if_changed(path, obj):
    new = json.dumps(obj, ensure_ascii=False, separators=(',', ':'))
    old = ''
    if os.path.exists(path):
        try: old = open(path, encoding='utf-8').read()
        except Exception: pass
    if old.strip() != new:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f: f.write(new + '\n')


def redeem_norm(v):
    return ''.join(str(v or '').strip().upper().split())

def merge_redeem(raw_lines, byCid):
    """把通道里的兑换事件（{v:1/2,t:'redeem'|'rclaim',code,cid,u,ts}）汇总进 data/redeem.json 的 used 名单；
    v82.33：按服务端消息时间 + 消息 ID 排序后依次占位，maxUses=1 的全服唯一码只会记录最早的一位领取者。"""
    if not os.path.exists(REDEEM_FILE): return
    try:
        with open(REDEEM_FILE, encoding='utf-8') as f: data = json.load(f)
    except Exception:
        return
    if not isinstance(data, dict): return
    raw_codes = data.get('codes') if isinstance(data.get('codes'), dict) else {}
    raw_used = data.get('used') if isinstance(data.get('used'), dict) else {}
    codes = {}
    for k, v in raw_codes.items():
        nk = redeem_norm(k)
        if nk and isinstance(v, dict): codes[nk] = v
    used = {}
    for k, v in raw_used.items():
        nk = redeem_norm(k)
        if not nk: continue
        arr = v if isinstance(v, list) else (v.get('accounts') if isinstance(v, dict) and isinstance(v.get('accounts'), list) else [])
        seen, out = set(), []
        for x in arr:
            xs = str(x or '').strip()
            if xs and xs not in seen: seen.add(xs); out.append(xs)
        used[nk] = out
    old_used_sig = {nk: list(arr) for nk, arr in used.items()}
    events = []
    for idx, line in enumerate(raw_lines):
        if not line.strip(): continue
        try: ev = json.loads(line)
        except Exception: continue
        if ev.get('event') != 'message': continue
        msg = ev.get('message')
        try: d = json.loads(msg) if isinstance(msg, str) else msg
        except Exception: continue
        if not isinstance(d, dict) or d.get('t') not in ('redeem', 'rclaim'): continue
        nk = redeem_norm(d.get('code'))
        c = codes.get(nk)
        if not c: continue
        cid = str(d.get('cid') or '').strip()
        if cid.startswith('legacy:') or not CID_RE.match(cid) or cid in TEST_CIDS: continue
        u = None
        if cid and cid in byCid:
            try: u = int(byCid[cid])
            except Exception: u = None
        if u is None and d.get('u') is not None:
            try:
                uu = int(d.get('u'))
                if 0 <= uu <= 999999999: u = uu
            except Exception: pass
        allow = c.get('uids') if isinstance(c.get('uids'), list) else []
        allow_u = []
        for x in allow:
            try: allow_u.append(int(x))
            except Exception: pass
        if allow_u and (u is None or u not in allow_u): continue
        key = ('u:%d' % u) if u is not None else ('c:' + cid)
        try: srv_time = int(ev.get('time') or 0)
        except Exception: srv_time = 0
        msg_id = str(ev.get('id') or '')
        events.append(((srv_time, msg_id, idx), nk, key))
    events.sort(key=lambda x: x[0])
    for _ord, nk, key in events:
        arr = used.setdefault(nk, [])
        if key in arr: continue
        try: mx = max(1, int(codes[nk].get('maxUses') or 1))
        except Exception: mx = 1
        if len(arr) >= mx: continue
        arr.append(key)
    out_used = {}
    for nk in codes:
        arr = used.get(nk) or []
        out_used[nk] = {'accounts': arr, 'count': len(arr)}
    changed = set(out_used) != set(old_used_sig) or any(sorted(out_used[nk]['accounts']) != sorted(old_used_sig.get(nk) or []) for nk in out_used)
    if not changed: return
    data['schema'] = 1
    data['updatedAt'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    data['codes'] = {nk: {k: v for k, v in c.items() if k != 'key'} for nk, c in codes.items()}
    data['used'] = out_used
    write_json_if_changed(REDEEM_FILE, data)
    print('redeem merged: ' + ', '.join('%s=%d' % (nk, out_used[nk]['count']) for nk in out_used))

def main():
    recs, errs, raw_lines = [], [], []
    for h in HOSTS:
        try:
            _ls = fetch(h); raw_lines += _ls; recs += parse(_ls)
        except Exception as e: errs.append('%s: %s' % (h, e))
    old_path = os.path.join(ROOT, 'data', 'leaderboard.json')
    if len(errs) == len(HOSTS):
        print('all hosts failed:', errs, file=sys.stderr)
        if os.path.exists(old_path):
            print('keep existing leaderboard.json'); return
        sys.exit(1)
    # 公共通道只保留约 12 小时：先铺上一层 GitHub 历史快照，再用通道新记录覆盖/追加，保证老玩家纪录与三榜不被清空
    snap = load_snapshot(old_path)
    merged = {}
    def _sig(x):
        return (x.get('cid') or '', x.get('n') or '', int(x.get('f') or 0), int(x.get('p') or 0), int(x.get('pw') or 0),
                int(x.get('t') or 0), 1 if x.get('w') else 0, int(x.get('d') or 0), int(x.get('k') or 0), int(x.get('ts') or 0),
                '' if x.get('dp') is None else int(x.get('dp')), x.get('pd') or '', '' if x.get('g') is None else int(x.get('g')))
    for e in snap: merged[_sig(e)] = e
    for e in recs: merged[_sig(e)] = e
    recs = list(merged.values())
    # 部分节点失败时，如果拉回的数据远少于现有榜单，视为不完整抓取，保留旧数据避免榜单/UID 回退
    if errs and os.path.exists(old_path):
        try:
            with open(old_path, encoding='utf-8') as f: _old = json.load(f)
            _old_n = len([r for r in (_old.get('records') or []) if (r.get('cid') or '') not in TEST_CIDS]) or int(_old.get('count') or 0)
            if _old_n >= 20 and len(recs) < _old_n * 0.8:
                print('partial fetch records=%d < existing=%d errs=%s; keep existing leaderboard.json' % (len(recs), _old_n, errs))
                return
        except Exception:
            pass
    # 1) 旧客户端（无 cid）的改名兼容：只允许同一 UID 内传播旧名→新名，绝不按昵称全局覆盖（同名不同玩家互不影响）
    for e in recs:
        e['n'] = filter_name(e.get('n'), e.get('cid') or e.get('u') or e.get('n'))
    legacy_u_renames = {}
    for e in sorted(recs, key=lambda x: ((x.get('ts') or 0), 1 if x.get('rename') else 0)):
        if e.get('cid'): continue
        u = e.get('u')
        if not isinstance(u, int) or u < 0: continue
        if not e.get('rename') and not e.get('replaces'): continue
        for old in e.get('replaces') or []:
            oo = filter_name(old)
            if oo and e['n'] and oo != e['n'] and not is_penalty_name(oo):
                legacy_u_renames.setdefault(u, {})[oo] = e['n']
    for e in recs:
        if e.get('cid'): continue
        u = e.get('u')
        if isinstance(u, int) and u in legacy_u_renames:
            e['n'] = norm_name(e['n'], legacy_u_renames[u])
    # 2) 旧版本没有 cid 的账号：按昵称归为 legacy:<name>，记录最早出现时间
    legacy_names = {}
    for e in recs:
        if e.get('cid'): continue
        key = 'legacy:' + e['n']
        e['_legacy'] = e['n']
        legacy_names[key] = min(legacy_names.get(key, 1 << 60), e.get('ts', 0) or 0)
    byCid, legacyClaims, legacyClaimAt, nextUid = load_registry()
    for _oc, _ou in UID_OVERRIDES.items(): byCid[_oc] = _ou
    # 3) 新版账号首次登记时可认领同名旧账号（仅一个账号可认领；只合并认领时间之前的历史记录）
    claim_recs = sorted([e for e in recs if e.get('cid') and e.get('claim')], key=lambda x: ((x.get('ts') or 0), x.get('cid') or ''))
    for e in claim_recs:
        cid = e['cid']; name = filter_name(e.get('claim') or '')
        if not name or not cid: continue
        oldkey = 'legacy:' + name
        if oldkey not in legacy_names and name not in legacyClaims: continue
        if name in legacyClaims and legacyClaims[name] != cid: continue
        if name not in legacyClaims:
            legacyClaims[name] = cid
            legacyClaimAt[name] = max(0, int(e.get('ts') or 0))
    # 4) 把已认领的 legacy uid 转移给认领账号（保持原有 0..N 编号不跳号）
    for name, cid in list(legacyClaims.items()):
        oldkey = 'legacy:' + name
        if oldkey in byCid:
            u = byCid.pop(oldkey)
            if cid not in byCid: byCid[cid] = u
    # 5) 计算每条记录的最终 cid（旧记录认领前并入认领账号；认领后旧客户端的新记录单独分桶，避免串号）
    for e in recs:
        cid = e.get('cid')
        if not cid:
            ln = e.get('_legacy') or e['n']
            if ln in legacyClaims and (e.get('ts', 0) or 0) <= legacyClaimAt.get(ln, 1 << 60):
                cid = legacyClaims[ln]
            elif ln in legacyClaims:
                cid = 'legacy-post:' + ln
            else:
                cid = 'legacy:' + ln
        e['_cid'] = cid
    # 6) 新账号 UID：优先采用新客户端按 cid 哈希生成的稳定 UID（>=100000 且未被占用），永不再改；
    #    旧客户端临时号（15/99/100/101/102… < 100000）或冲突号按最早记录顺序补小号 15、16……
    earliest = {}
    want_uid = {}
    for e in recs:
        cid = e['_cid']; ts = e.get('ts', 0) or 0
        if cid not in earliest or ts < earliest[cid]: earliest[cid] = ts
        if cid not in byCid and CID_RE.match(cid):
            try:
                u = int(e.get('u')) if e.get('u') is not None else -1
            except Exception:
                u = -1
            if LB_UID_MIN <= u <= 999999999 and cid not in want_uid: want_uid[cid] = u
    used_uids = set(byCid.values())
    for cid in sorted([c for c in earliest if c not in byCid], key=lambda c: (earliest[c], c)):
        want = want_uid.get(cid)
        if want is not None and want not in used_uids:
            byCid[cid] = want; used_uids.add(want)
        else:
            while nextUid in used_uids: nextUid += 1
            byCid[cid] = nextUid; used_uids.add(nextUid); nextUid += 1
    # 7) 每个 UID 的显示名取该账号最新一条记录的名字（改名不影响同名其它账号）
    cid_latest = {}
    for e in sorted(recs, key=lambda x: ((x.get('ts') or 0), 1 if x.get('rename') else 0, 1 if x.get('reg') else 0)):
        cid = e['_cid']; nn = filter_name(e.get('n'), cid)
        cur = cid_latest.get(cid)
        if cur is None or (e.get('ts') or 0) >= cur[0]: cid_latest[cid] = (e.get('ts') or 0, nn)
    # 8) 输出统一带 cid / u 的记录，按 UID 去重聚合，不再按昵称合并
    # 同一 UID 下多个 cid（如申诉合并）取该 UID 最新一条记录的名字作为账号显示名；
    # 但显式 rename 是玩家主动改名，优先级高于旧设备/旧版本继续上报的旧名或服务端惩罚名。
    uid_latest = {}
    for cid, (ts, nn) in cid_latest.items():
        u0 = byCid.get(cid)
        if u0 is None: continue
        cur0 = uid_latest.get(u0)
        if cur0 is None or ts >= cur0[0]: uid_latest[u0] = (ts, nn)
    uid_rename = {}
    for e in recs:
        if not e.get('rename'): continue
        cid = e.get('_cid') or e.get('cid')
        u0 = byCid.get(cid)
        if u0 is None: continue
        nn = filter_name(e.get('n'), cid)
        if not nn or is_penalty_name(nn): continue
        ts = int(e.get('ts') or 0)
        cur0 = uid_rename.get(u0)
        if cur0 is None or ts >= cur0[0]: uid_rename[u0] = (ts, nn)
    uniq, seen = [], set()
    for e in recs:
        cid = e['_cid']; u = int(byCid[cid])
        n = (uid_rename.get(u) or uid_latest.get(u) or cid_latest.get(cid, (0, e['n'])))[1] or filter_name(e['n'], cid)
        out = {'v': 3 if e.get('v') == 3 else 2, 'n': n, 'f': int(e.get('f') or 0), 'p': int(e.get('p') or 0),
               'pw': int(e.get('pw') or 0), 't': int(e.get('t') or 0), 'w': 1 if e.get('w') else 0,
               'd': int(e.get('d') or 0), 'k': int(e.get('k') or 0), 'ts': int(e.get('ts') or 0),
               'u': u, 'cid': cid}
        if e.get('g') is not None: out['g'] = int(e.get('g'))
        if e.get('dp') is not None: out['dp'] = int(e.get('dp'))
        if e.get('pd'): out['pd'] = str(e.get('pd'))
        k = (u, n, out['f'], out['p'], out['pw'], out['ts'], out.get('dp'), out.get('pd') or '', out.get('g'))
        if k in seen: continue
        seen.add(k); uniq.append(out)
    uniq.sort(key=lambda e: e.get('ts', 0))
    # v82.45：赌王榜改为每周一 00:00（北京时间）重置，统计本周一~周日的记录并展示前 50 名
    bj = timezone(timedelta(hours=8))
    now_bj = datetime.now(bj)
    week_mon = (now_bj - timedelta(days=now_bj.weekday())).date()
    week_end = week_mon + timedelta(days=6)
    week_start = datetime(week_mon.year, week_mon.month, week_mon.day, tzinfo=bj)
    week_start_ms = int(week_start.timestamp() * 1000)
    profit_board = weekly_profit_board(uniq, week_mon.strftime('%Y-%m-%d'), week_end.strftime('%Y-%m-%d'), week_start_ms)
    forbes = forbes_board(uniq)
    data = {
        'schema': 2,
        'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'topic': TOPIC,
        'ignoreTs': sorted(IGNORE_TS),
        'count': len(uniq),
        'nextUid': nextUid,
        'profitDay': week_mon.strftime('%Y-%m-%d'),
        'profitDayStart': week_start_ms,
        'profitWeek': {'start': week_mon.strftime('%Y-%m-%d'), 'end': week_end.strftime('%Y-%m-%d')},
        'uids': {k: v for k, v in sorted(byCid.items(), key=lambda kv: kv[1])},
        'boards': {'stage': board(uniq, 'f'), 'profit': profit_board, 'power': board(uniq, 'pw'), 'forbes': forbes},
        'records': uniq[-2000:],
    }
    write_json_if_changed(os.path.join(ROOT, 'data', 'leaderboard.json'), data)
    reg_out = {'version': 1, 'next': nextUid, 'byCid': {k: v for k, v in sorted(byCid.items(), key=lambda kv: kv[1])},
               'legacyClaims': legacyClaims, 'legacyClaimAt': legacyClaimAt}
    write_json_if_changed(UID_FILE, reg_out)
    try: merge_redeem(raw_lines, byCid)
    except Exception as _e: print('merge_redeem skipped:', _e)
    print('records=%d stage=%d profit=%d power=%d forbes=%d uids=%d nextUid=%d errs=%s' % (len(uniq), len(data['boards']['stage']), len(data['boards']['profit']), len(data['boards']['power']), len(forbes), len(byCid), nextUid, errs))

if __name__ == '__main__':
    main()
