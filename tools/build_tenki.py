#!/usr/bin/env python3
"""気象データ tenki/<年>.json を作る。

  python3 tools/build_tenki.py          最近92日分を取り直して足す（GitHub Actionsが毎日実行）
  python3 tools/build_tenki.py 2017     その年の1月1日から全部取り直す

- 気温・湿度・風速・雨量: 気象庁「過去の気象データ・ダウンロード」の三次・庄原の観測値。
  最高湿度だけは日別値にないので、毎正時の値24回のうちの最大とする（1回でも欠けた日は空欄）。
- UV: 近くに観測所がないので推定値。衛星観測をもとにしたNASA POWERの1時間値の日最大。
  NASAがまだ出ていない最近の日は、気象モデル（Open-Meteo）の日最大で埋め、出たら置き換える。
1日1行。値は M=三次 S=庄原 [平均気温,最高,最低, 最高湿度,平均,最低, 最大風速,平均, 雨量]、
U=[大田幸町,四拾貫町,高茂町,出どころ(N=NASA, O=Open-Meteo)]。
"""
import csv, datetime as D, io, json, pathlib, sys, time, urllib.parse, urllib.request
from collections import defaultdict

OUT = pathlib.Path(__file__).resolve().parent.parent / 'tenki'
STATIONS = {'M': 'a0674', 'S': 'a0675'}
PLACES = [(34.7465, 132.9296), (34.8037, 132.9019), (34.8537, 132.9313)]
ELEMENTS = ['201', '202', '203', '605', '606', '301', '302', '101']
JST = D.timezone(D.timedelta(hours=9))
DAY = D.timedelta(days=1)


def get(url, data=None):
    for wait in (5, 20, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data), timeout=120) as r:
                return r.read()
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def jma(period, elements, a, b):
    """気象庁のCSVを (日時の文字列, 値の列) で返す。まだ公開されていない日を含むとNone。"""
    q = {'stationNumList': json.dumps(list(STATIONS.values())), 'aggrgPeriod': period,
         'elementNumList': json.dumps([[e, ''] for e in elements]), 'interAnnualType': '1',
         'ymdList': json.dumps([str(x) for x in (a.year, b.year, a.month, b.month, a.day, b.day)]),
         'option': '{"list":["obs"],"nyear":0}', 'downloadFlag': 'true', 'rmkFlag': '1', 'disconnectFlag': '1',
         'youbiFlag': '0', 'fukenFlag': '0', 'kijiFlag': '0', 'csvFlag': '1', 'jikantaiFlag': '0', 'jikantaiList': '[]', 'ymdLiteral': '1'}
    raw = get('https://www.data.jma.go.jp/risk/obsdl/show/table', urllib.parse.urlencode(q).encode())
    time.sleep(2)
    if raw.lstrip().startswith(b'<'):
        return None
    rows = list(csv.reader(io.StringIO(raw.decode('cp932'))))
    top = next(i for i, r in enumerate(rows) if r and r[0].startswith('年月日'))
    # 見出しの最後の行は「値=空欄, 品質情報, 均質番号」。風向は、すぐ上の行に「風向」と出る
    body = next(i for i in range(top + 1, len(rows)) if rows[i] and rows[i][0][:4].isdigit())
    kinds, sub = rows[body - 1], rows[top + 1:body - 1]
    cols = [i for i in range(1, len(kinds)) if kinds[i] == '' and not any(r[i] for r in sub)]
    assert len(cols) == len(elements) * len(STATIONS), f'気象庁のCSVの列が変わった: {rows[top:body]}'
    # 品質情報 8=正常 5=準正常。それ以外（資料不足・欠測・観測なし）は使わない
    num = lambda x: int(x) if x == int(x) else x
    good = lambda r, i: num(float(r[i])) if r[i] and r[i + 1] in ('8', '5') else None
    return [(r[0], [good(r, i) for i in cols]) for r in rows[body:] if r]


def observed(a, b):
    """日付 -> {'M': [9項目], 'S': [9項目]}"""
    daily = jma('1', ELEMENTS, a, b)
    while daily is None and b - a > DAY and D.datetime.now(JST).date() - b < 5 * DAY:
        b -= DAY  # 前日の値がまだ出ていない
        daily = jma('1', ELEMENTS, a, b)
    if daily is None:
        raise SystemExit(f'気象庁の日別値を取得できない: {a}～{b}')
    hours = jma('9', ['605'], a, b)
    if hours is None:
        raise SystemExit(f'気象庁の時別値を取得できない: {a}～{b}')
    hum = defaultdict(list)
    for t, v in hours:  # 気象庁の1日は1時～24時（翌0時）
        d = D.datetime.strptime(t, '%Y/%m/%d %H:%M:%S') - D.timedelta(hours=1)
        hum[d.date()].append(v)
    out = {}
    for t, v in daily:
        d = D.datetime.strptime(t, '%Y/%m/%d').date()
        out[d] = {}
        for i, s in enumerate(STATIONS):
            mean, hi, lo, rh, rhlo, w, wmax, rain = v[i * 8:i * 8 + 8]
            h = [x[i] for x in hum[d]]
            rhhi = max(h) if len(h) == 24 and None not in h else None
            out[d][s] = [mean, hi, lo, rhhi, rh, rhlo, wmax, w, rain]
    return out


def uv_model(b):
    if D.datetime.now(JST).date() - b > 92 * DAY:
        return {}
    lat, lng = (','.join(str(p[i]) for p in PLACES) for i in (0, 1))
    r = json.loads(get(f'https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lng}&daily=uv_index_max&timezone=Asia%2FTokyo&past_days=92&forecast_days=1'))
    out = {}
    for i, t in enumerate(r[0]['daily']['time']):
        v = [x['daily']['uv_index_max'][i] for x in r]
        if None not in v:
            out[D.date.fromisoformat(t)] = [round(x, 1) for x in v] + ['O']
    return out


def uv_nasa(a, b):
    """NASAは約100km四方の値なので、3地区とも同じ"""
    q = {'parameters': 'ALLSKY_SFC_UV_INDEX', 'community': 'AG', 'latitude': 34.8, 'longitude': 132.92,
         'start': f'{a - 40 * DAY:%Y%m%d}', 'end': f'{b:%Y%m%d}', 'format': 'JSON', 'time-standard': 'UTC'}
    r = json.loads(get('https://power.larc.nasa.gov/api/temporal/hourly/point?' + urllib.parse.urlencode(q)))
    days = defaultdict(list)
    for t, v in r['properties']['parameter']['ALLSKY_SFC_UV_INDEX'].items():
        days[(D.datetime.strptime(t, '%Y%m%d%H') + D.timedelta(hours=9)).date()].append(v)
    return {d: [round(max(v), 1)] * 3 + ['N'] for d, v in days.items() if len(v) == 24 and min(v) >= 0}


def uv(a, b):
    """片方が混雑などで取れなくても、実測値の更新は止めない。92日分を毎回見るので、次の回で埋まる"""
    out = {}
    for name, f in (('Open-Meteo', lambda: uv_model(b)), ('NASA POWER', lambda: uv_nasa(a, b))):
        try:
            out.update(f())
        except (OSError, ValueError, KeyError) as e:
            print(f'{name}のUVを取得できなかった: {e}', file=sys.stderr)
    return out


def save(days):
    OUT.mkdir(exist_ok=True)
    for year in sorted({d.year for d in days}):
        f = OUT / f'{year}.json'
        old = json.loads(f.read_text('utf8')) if f.exists() else {}
        for d, new in days.items():
            if d.year != year or (d.isoformat() not in old and 'M' not in new):
                continue
            row = old.setdefault(d.isoformat(), {})
            for k, v in new.items():
                was = row.get(k)
                if k == 'U':
                    if not (was and was[3] == 'N' and v[3] == 'O'):
                        row[k] = v
                else:  # 前に取れていた値を空欄で消さない
                    row[k] = [n if n is not None or not was else o for n, o in zip(v, was or v)]
        if not old:
            continue
        lines = [f'"{d}":' + json.dumps(old[d], ensure_ascii=False, separators=(',', ':')) for d in sorted(old)]
        f.write_text('{\n' + ',\n'.join(lines) + '\n}\n', 'utf8')


end = D.datetime.now(JST).date() - DAY
start = D.date(int(sys.argv[1]), 1, 1) if len(sys.argv) > 1 else end - 91 * DAY
while start <= end:
    stop = min(end, D.date(start.year, 12, 31))
    days = {d: dict(v) for d, v in observed(start, stop).items()}
    for d, v in uv(start, stop).items():
        if d in days:
            days[d]['U'] = v
        elif start - 40 * DAY <= d < start:  # 前にOpen-Meteoで埋めた日をNASAの値に置き換える
            days[d] = {'U': v}
    save(days)
    print(start, stop, len(days), flush=True)
    start = stop + DAY
