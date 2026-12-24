#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""星轮猎手 · 补偿兑换码生成器

用法：
  python3 tools/redeem_gen.py add --title "全服补偿" --gold 30000 --chips 20000 --shards 3 --talis 2 --max-uses 100000
  python3 tools/redeem_gen.py add --title "UID14 专项补偿" --gold 80000 --chips 80000 --shards 10 --talis 5 --uids 14 --max-uses 1
  python3 tools/redeem_gen.py add --title "老玩家补偿" --gold 30000 --chips 20000 --talis 2 --uids 2,3,7,12,15,16
  python3 tools/redeem_gen.py list

说明：
  - 带 --uids 时按每个 UID 各生成 1 个专属码（只有该 UID 的账号可领，maxUses 固定 1）。
  - 不带 --uids 时生成 --count 个通用码，每个账号每码限领 1 次，总领取次数受 --max-uses 限制。
  - 生成后提交并推送 github-leaderboard 仓库，游戏端 1 分钟内即可读取新码。
"""
import argparse, json, os, secrets, string, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, 'data', 'redeem.json')
ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'   # 去掉易混淆的 I O 0 1


def norm(v):
    return ''.join(str(v or '').strip().upper().split())


def load():
    if not os.path.exists(FILE):
        return {'schema': 1, 'updatedAt': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'codes': {}, 'used': {}}
    with open(FILE, encoding='utf-8') as f:
        d = json.load(f)
    if not isinstance(d, dict):
        d = {'schema': 1, 'codes': {}, 'used': {}}
    d.setdefault('schema', 1)
    d.setdefault('codes', {})
    d.setdefault('used', {})
    return d


def save(d):
    d['updatedAt'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(FILE, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write('\n')


def new_code(existing):
    while True:
        c = 'XL6-' + ''.join(secrets.choice(ALPHABET) for _ in range(4)) + '-' + ''.join(secrets.choice(ALPHABET) for _ in range(4))
        if c not in existing:
            return c


def cmd_add(a):
    d = load()
    codes = d['codes']
    existing = {norm(k) for k in codes}
    now = int(time.time() * 1000)
    expires = now + int(a.expires_days * 86400000) if a.expires_days else 0
    made = []
    if a.uids:
        uids = [int(x) for x in str(a.uids).replace('，', ',').split(',') if str(x).strip()]
        for uid in uids:
            code = new_code(existing)
            existing.add(code)
            codes[code] = {
                'title': a.title or ('UID%d 补偿' % uid), 'note': a.note or '',
                'gold': int(a.gold), 'chips': int(a.chips), 'shards': int(a.shards), 'talis': int(a.talis),
                'uids': [uid], 'maxUses': 1, 'expiresAt': expires, 'createdAt': now,
            }
            made.append((code, [uid]))
    else:
        for _ in range(max(1, int(a.count))):
            code = new_code(existing)
            existing.add(code)
            codes[code] = {
                'title': a.title or '补偿兑换码', 'note': a.note or '',
                'gold': int(a.gold), 'chips': int(a.chips), 'shards': int(a.shards), 'talis': int(a.talis),
                'uids': [], 'maxUses': max(1, int(a.max_uses)), 'expiresAt': expires, 'createdAt': now,
            }
            made.append((code, []))
    d['codes'] = codes
    save(d)
    print('已生成 %d 个兑换码：' % len(made))
    for code, uids in made:
        print('  %s  %s  | 金币 %d · 筹码 %d · 碎片 %d · 精制命牌 %d%s' % (
            code, ('UID ' + ','.join(map(str, uids))) if uids else ('通用码 maxUses=%d' % a.max_uses),
            int(a.gold), int(a.chips), int(a.shards), int(a.talis), (' · 有效期至 %s' % time.strftime('%Y-%m-%d', time.localtime(expires / 1000))) if expires else ''))


def cmd_list(_a):
    d = load()
    used = d.get('used') or {}
    print('共 %d 个兑换码：' % len(d.get('codes') or {}))
    for k, c in (d.get('codes') or {}).items():
        u = used.get(k) or {}
        arr = u.get('accounts') if isinstance(u, dict) else u
        cnt = len(arr or [])
        print('  %s | %s | UID %s | 已领 %d/%s | 金币%d 筹码%d 碎片%d 命牌%d%s' % (
            k, c.get('title', ''), ','.join(map(str, c.get('uids') or [])) or '不限', cnt, c.get('maxUses', 1),
            int(c.get('gold') or 0), int(c.get('chips') or 0), int(c.get('shards') or 0), int(c.get('talis') or 0),
            ' | 已停用' if c.get('disabled') else ''))


def main():
    ap = argparse.ArgumentParser(description='星轮猎手补偿兑换码生成器')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('add', help='生成兑换码')
    p.add_argument('--title', default='')
    p.add_argument('--note', default='')
    p.add_argument('--gold', type=int, default=0)
    p.add_argument('--chips', type=int, default=0)
    p.add_argument('--shards', type=int, default=0)
    p.add_argument('--talis', type=int, default=0)
    p.add_argument('--uids', default='', help='给这些 UID 各生成 1 个专属码，逗号分隔')
    p.add_argument('--count', type=int, default=1, help='通用码数量')
    p.add_argument('--max-uses', type=int, default=100000, help='通用码总领取次数上限')
    p.add_argument('--expires-days', type=float, default=0, help='有效天数，0=永久')
    p.set_defaults(func=cmd_add)
    pl = sub.add_parser('list', help='查看兑换码与领取统计')
    pl.set_defaults(func=cmd_list)
    a = ap.parse_args()
    a.func(a)


if __name__ == '__main__':
    main()