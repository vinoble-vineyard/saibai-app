# 栽培管理アプリ

葡萄栽培を管理するブラウザアプリです。タブは「圃場登録」（航空写真から圃場を登録）、「農薬検索」（ぶどうに登録のある農薬の一覧）、「気象情報」（大田幸町・四拾貫町・高茂町の日ごとの気象）、「防除歴」（日付・畑・使った農薬の記録）、「農薬原価」（農薬の仕入れ値と、防除にかかった原価）です。

- `index.html` と、農薬データの `nouyaku.json`、気象データの `tenki/` で動きます。登録や料金、APIキーは不要です。
- 圃場、防除歴、農薬の仕入れのデータは使う人のブラウザに保存します。ログインすると、本人だけが読み書きできるFirestoreの `users/{uid}` にも保存し、端末どうしで合わせます。`index.html` にあるFirebaseの接続先（apiKeyなど）は公開してよい情報で、制限はFirestoreのルールで行います。バックアップファイルをこのリポジトリに入れないでください。
- 地図は[地理院タイル](https://maps.gsi.go.jp/development/ichiran.html)、住所の検索は国土地理院の地名検索を使います。検索した言葉は国土地理院のサーバーに送られます。
- 農薬データは[農林水産省 農薬登録情報提供システム](https://pesticide.maff.go.jp/)の検索結果を加工したものです。`.github/workflows/nouyaku.yml` が毎日 `python3 tools/build_nouyaku.py` を実行して更新します。前回なかった農薬には見つけた日を残し、画面で1年間NEWと表示します。FRAC・IRACコードと治療効果は `tools/rac.py` に出典と一緒にまとめています。
- 気象の実測値は[気象庁「過去の気象データ・ダウンロード」](https://www.data.jma.go.jp/risk/obsdl/index.php)の三次・庄原観測所の値を加工したものです。UVは[NASA POWER](https://power.larc.nasa.gov/)と[Open-Meteo](https://open-meteo.com/)の推定値、予報と地区の推定値はOpen-Meteo（CC BY 4.0、無料枠は非営利の利用に限る）です。予報の1時間ごとの表示では、過ぎた時間に気象庁アメダスの速報値を画面から直接読んで出します。`.github/workflows/tenki.yml` が毎日 `python3 tools/build_tenki.py` を実行して更新します。
