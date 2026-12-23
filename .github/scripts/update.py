#!/usr/bin/env python3
# 星轮猎手 · 公开排行榜同步脚本
# 从公共消息通道拉取全量成绩 → 过滤测试脏数据 → 归并 v2/v3 → 生成 data/leaderboard.json 供 GitHub Pages / 游戏读取
import json, os, sys, time, urllib.request

TOPIC = 'xl6_lb_v2_r8m4t2q9w5x3'
HOSTS = ['https://ntfy.envs.net', 'https://ntfy.mzte.de']
IGNORE_TS = {1797950077560,1797950081665,1797950093760,1797950097432,1797950106706,1797950111802,1797950175632,1797950188559,1797950195498}
TRIAL_LEN = 3
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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
        f = max(0, min(TRIAL_LEN, int(d.get('f') or 0)))
        p = max(0, int(d.get('p') or 0))
        pw = max(0, int(d.get('pw') or 0)) if d.get('v') == 3 else 0
        out.append({'v': 3 if d.get('v') == 3 else 2, 'n': n, 'f': f, 'p': p, 'pw': pw,
                    't': max(0, min(10, int(d.get('t') or 0))), 'w': 1 if d.get('w') else 0,
                    'd': max(0, int(d.get('d') or 0)), 'k': max(0, int(d.get('k') or 0)), 'ts': ts})
    return out

def board(records, key):
    best = {}
    for e in records:
        v = e.get(key, 0)
        if v <= 0: continue
        cur = best.get(e['n'])
        if cur is None or v > cur.get(key, 0) or (v == cur.get(key, 0) and e.get('ts', 0) and e.get('ts', 0) < cur.get('ts', 0)):
            best[e['n']] = e
    arr = list(best.values())
    arr.sort(key=lambda e: (-e.get(key, 0), -e.get('f', 0), -e.get('p', 0), e.get('ts', 0)))
    return arr[:60]

def main():
    recs, errs = [], []
    for h in HOSTS:
        try: recs += parse(fetch(h))
        except Exception as e: errs.append('%s: %s' % (h, e))
    if len(errs) == len(HOSTS):
        print('all hosts failed:', errs, file=sys.stderr)
        # 保留已有数据，不以空数据覆盖
        old_path = os.path.join(ROOT, 'data', 'leaderboard.json')
        if os.path.exists(old_path):
            print('keep existing leaderboard.json'); return
        sys.exit(1)
    uniq, seen = [], set()
    for e in recs:
        k = (e['n'], e['f'], e['p'], e['pw'], e['ts'])
        if k in seen: continue
        seen.add(k); uniq.append(e)
    uniq.sort(key=lambda e: e.get('ts', 0))
    data = {
        'schema': 1,
        'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'topic': TOPIC,
        'ignoreTs': sorted(IGNORE_TS),
        'count': len(uniq),
        'boards': {'stage': board(uniq, 'f'), 'profit': board(uniq, 'p'), 'power': board(uniq, 'pw')},
        'records': uniq[-2000:],
    }
    path = os.path.join(ROOT, 'data', 'leaderboard.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = ''
    if os.path.exists(path):
        try: old = open(path, encoding='utf-8').read()
        except Exception: pass
    new = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    if old.strip() != new:
        open(path, 'w', encoding='utf-8').write(new + '\n')
    print('records=%d stage=%d profit=%d power=%d errs=%s' % (len(uniq), len(data['boards']['stage']), len(data['boards']['profit']), len(data['boards']['power']), errs))

if __name__ == '__main__':
    main()
