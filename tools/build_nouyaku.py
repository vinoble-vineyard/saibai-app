"""農林水産省「農薬登録情報提供システム」から、ぶどうに使える登録農薬を集めて nouyaku.json を作る。

使い方: python3 tools/build_nouyaku.py
"""
import csv, datetime, html, http.cookiejar, io, json, pathlib, re, unicodedata, urllib.parse, urllib.request, zipfile

SITE = 'https://pesticide.maff.go.jp'
OUT = pathlib.Path(__file__).resolve().parent.parent / 'nouyaku.json'
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
opener.addheaders = [('User-Agent', 'nouyaku-list-builder/1.0')]


def get(path, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    with opener.open(SITE + path, body, timeout=120) as r:
        return r.read()


def wide(s):
    """半角カナと半角の句読点だけを全角にする(数字や記号は登録どおり)。"""
    return re.sub('[\uff61-\uff9f]+', lambda m: unicodedata.normalize('NFKC', m[0]), s).strip()


def for_grape(crop):
    """この作物名の登録を、ぶどうに使えるか。"""
    if 'ぶどう' in crop:
        if re.match('(大粒種|小粒種)?ぶどう', crop):
            return True
        return 'を除く' not in crop  # 果樹類(…ぶどう…を除く)は使えない
    if re.match('(果樹類|落葉果樹|ベリー類等の小粒果実類)', crop):
        return '(' not in crop or 'を除く' in crop or crop in ('果樹類(施設栽培)', '果樹類(休眠期散布)')
    return bool(re.search('果樹', crop)) and 'その他果樹' not in crop


def main():
    page = get('/agricultural-chemicals/various-search/').decode()
    token = re.search(r'name="_csrf" value="([^"]+)"', page)[1]
    crops = json.loads(re.search(r'cropsListJson = (\[.*?\]);?\s*\n', page)[1])
    codes = [c['cropsNameCode'] for c in crops if for_grape(wide(c['cropsName']))]
    result = get('/agricultural-chemicals/various-search', {'_csrf': token, 'cropsCodes': ','.join(codes), 'cropsNameListLabel': 'ぶどう'}).decode()
    total = int(re.search(r'／([\d,]+)件', html.unescape(result))[1].replace(',', ''))
    z = zipfile.ZipFile(io.BytesIO(get('/agricultural-chemicals/csv', {'_csrf': token})))
    rows = next(r for r in (list(csv.DictReader(io.StringIO(z.read(n).decode('cp932')))) for n in z.namelist()) if '病害虫雑草' in r[0])
    if len({r['登録番号'] for r in rows}) != total:
        raise SystemExit(f'検索結果は{total}件ですが、CSVは{len({r["登録番号"] for r in rows})}件です。')

    items, skipped = {}, set()
    for r in rows:
        r = {k: wide(v or '') for k, v in r.items()}
        if not for_grape(r['作物名称']):
            skipped.add(r['作物名称'])
            continue
        x = items.setdefault(r['登録番号'], {'no': r['登録番号'], 'name': r['農薬の名称'], 'type': r['農薬の種類'], 'kind': r['用途'], 'uses': {}})
        totals = ' / '.join(v for v in (r[f'総使用回数{n}'] for n in '１２３４５') if v)
        how = [(k, v) for k, v in [
            ('作物', r['作物名称']), ('使用目的', r['使用目的'] if r['病害虫雑草'] else ''), ('希釈倍数・使用量', r['希釈倍数使用量']),
            ('使用液量', r['散布液量']), ('使用時期', r['使用時期']), ('本剤の使用回数', r['本剤の使用回数']),
            ('有効成分を含む農薬の総使用回数', totals), ('使用方法', r['使用方法']), ('適用場所', r['適用場所']),
            ('適用地帯', r['適用地帯'].replace('未使用', '')), ('適用土壌', r['適用土壌']), ('混ぜる農薬', r['適用農薬名称']),
        ] if re.sub('[-－ー/ ]', '', v)]
        use = x['uses'].setdefault((tuple(how), '' if r['病害虫雑草'] else r['使用目的']), [])
        if r['病害虫雑草'] and r['病害虫雑草'] not in use:
            use.append(r['病害虫雑草'])
    out = sorted(items.values(), key=lambda x: (x['type'], x['name'], int(x['no'])))
    for x in out:
        x['uses'] = [{'pests': p, 'purpose': k[1], 'how': k[0]} for k, p in x['uses'].items()]
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    OUT.write_text(json.dumps({'date': today, 'items': out}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    kinds = {}
    for x in out:
        kinds[x['kind']] = kinds.get(x['kind'], 0) + 1
    print(len(out), '件', kinds)
    print('除いた作物名:', sorted(skipped))
    print('使った作物名:', sorted({v for x in out for u in x['uses'] for k, v in u['how'] if k == '作物' and not re.match('(大粒種|小粒種)?ぶどう', v)}))


if __name__ == '__main__':
    main()
