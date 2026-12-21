# AroundForty RB の打鍵分析

Windows アプリ [Keyscope](desktop/README.md) に計測、保存、統合、ダッシュボードをまとめました。保存先は PC 内または任意のフォルダです。OneDrive は任意です。[ビルドと機種追加](desktop/DEVELOPMENT.md)

## 旧版のコマンドラインツールと Web ダッシュボード

通常版の AroundForty RB を USB 有線または Bluetooth LE で使うときに、Windows で打鍵を集計します。通常版を使っている場合、ファームウェアの書き換えは不要です。COM ポート、pyserial、Studio のアンロックも使いません。

## 初回の起動と移行

1. Windows 版 Python 3.10 以降と `py -3` を用意します。各 PC で同じ OneDrive フォルダを同期します。
2. 旧版の記録ウィンドウを閉じます。旧 Analytics 版のファームが残っている場合は、通常版の右側に戻した後で使ってください。すでに通常版ならそのままです。古い `captures` は残します。
3. 右側を USB または Bluetooth で Windows に接続し、[record_analytics.cmd](tools/record_analytics.cmd) を開きます。`detected` は機器の認識を示します。最初の入力を受け取ると `Recording AroundFortyRB via USB.` または `Recording AroundFortyRB via Bluetooth LE.` と表示します。ほかのアプリを使っている間も動きます。二重起動は同じ Windows セッション内で防ぎます。
4. 変更があれば既定で10秒ごとに保存します。停止するときはウィンドウで **Ctrl+C** を押してください。機器の取り外しを検知したときと Ctrl+C でも保存します。強制終了時は最後の保存以降の集計が失われることがあります。
5. 同期後、更新用の PC 1台で [build_analytics_db.cmd](tools/build_analytics_db.cmd) を開きます。`analytics.sqlite3` と `analytics-dashboard.json` を更新します。
6. [ダッシュボード](dashboard/index.html) をブラウザで開き、「JSONを開く」で `analytics-dashboard.json` を選ぶか、ドラッグ＆ドロップします。更新時は手順5と6を繰り返します。「旧版のCOMから取得」は旧ファーム専用です。

接続だけを確認するには、リポジトリのルートで次を実行します。入力の受信もファイルの作成も行いません。

```powershell
py -3 -B analytics/tools/record_recent.py check
```

この PC で認識したキーボードの数を `AroundFortyRB detected: USB=1, Bluetooth LE=1` のように表示します。ペアリング済みの機器は、入力に使っていないときも表示されることがあります。両方の経路が表示されても、実際に打鍵が届いた経路でだけ集計します。出力先を別の PC やスマートフォンに切り替えた場合、その間の打鍵はこの PC に届きません。

Windows の [Raw Input](https://learn.microsoft.com/en-us/windows/win32/inputdev/about-raw-input) で入力元を判別します。USB は VID/PID（`1D50:615E`）と USB 親インターフェースの製品名を照合します。Bluetooth は同じ VID/PID の HID サービスと、対応するペアリング機器の名前 `AroundFortyRB` を照合します。名前を変更した場合など、識別できない機器は対象外です。Bluetooth アドレスは保存しません。左右間の無線通信や Studio 接続にはアクセスしません。

### 自動起動を使う場合

旧版を自動起動に登録していた PC でも、次のコマンドを一度実行して登録を更新します。リポジトリの変更だけでは、PC にコピー済みの旧プログラムは更新されません。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\analytics\tools\install_analytics_startup.ps1
```

次のサインインから記録ウィンドウが開きます。保存間隔は `-Interval 30` などで指定できます。`-LogConnection` を付けると、接続・切断・保存エラーをローカルの `%LOCALAPPDATA%\AroundFortyAnalytics\connection.jsonl` に残します。自動起動を解除するには `shell:startup` の `AroundForty Analytics.lnk` を削除し、起動中の記録は Ctrl+C で停止します。

### OneDrive と過去データ

既定の保存先は `OneDrive\AroundFortyAnalytics` です。複数の OneDrive がある場合は、両方の cmd に `--directory "共有フォルダのフルパス"`、自動起動の登録には `-Directory "共有フォルダのフルパス"` を指定します。同期構成は[構成図](architecture.html)を参照してください。

各 PC は入力元が切り替わるたびに新しい区間を開始し、`captures/usb-<ID>.json` または `captures/ble-<ID>.json` の累計を更新します。USB と Bluetooth の切り替えをまたぐ遷移や押下間隔は計上しません。保存に失敗した場合はメモリに保持し、次の保存時に再試行します。DB は毎回すべてのファイルから再構築します。同期されたコピーのうち同じ ID の新しい累計を一度だけ反映します。前回公開分が欠けていたり、カウンターが減っていたりすると更新を止めます。同期状態を確認し、再実行してください。

旧版の履歴は引き続き SQLite の `presses` に、新しい累計は `windows_sessions` に入ります。旧版の履歴と新しい累計は、ダッシュボードの打鍵分布・遷移・レイヤー別件数に合算します。旧版の履歴には押下時間がないため、長期履歴のタイミングは Windows 分だけです。「計測品質と保存状態」で USB と Bluetooth の打鍵数を確認できます。USB のみ対応していた Windows 版の DB も読み込めます。DB からの JSON 再出力には `py -3 analytics/tools/record_recent.py export` が使えます。

## 計測できる内容

| 指標 | Windows での扱い |
|---|---|
| 42位置の打鍵数・左右・レイヤー | このブランチの Win-Base（JIS）を優先し、出力から L0、L3、L5、L7 の割り当てを推定 |
| 押下時間・同一キー間隔・直前の押下からの間隔 | Windows の受信時刻を使用。旧版と同じ8区間。Bluetooth の通信遅延も含む |
| 指定ペアの押下間隔・重なり | 旧版の既定ペア Q と W（位置0、1）。250 ms 未満を6区間で集計 |
| 有向のキー遷移 | 接続中の連続した押下を集計。未割り当ての押下や区間の境界をまたぐ遷移は除外 |
| 直近の打鍵 | 最新の接続で位置を推定できた直近50打鍵のキー別件数。過去の旧版データは従来どおり順序も表示 |
| 計測品質 | 左右の解放数、リピート、対応する押下がない解放、位置不明、時刻の除外数 |

**推定の限界**　通常の HID レポートは ZMK が処理した後の出力です。レイヤー切替だけの長押し、マウス操作、コンボの元のキー、左右間の通信状態は見えません。同じ出力に複数の候補がある場合や、マクロ・修飾キーを含む場合は、位置や回数が実際と異なることがあります。例えば Shift は位置34として数え、Esc や Tab は位置不明として除外します。Studio の変更や大西配列への切替は自動追従しません。ダッシュボードの表示ラベルを変更しても推定方法は変わりません。

大西配列の追加でレイヤー番号が1つ繰り下がりました。現在の推計は L0、L3、L5、L7 を使います。旧版の COM 履歴に残る更新前のレイヤー番号は現在の番号と重なるため、レイヤー別の旧履歴は目安として表示されます。新しい記録では大西配列が L2、Win-Fnc が L3、Win-Common が L5、Num が L7 です。

**記録内容**　新しいファイルに入力文字列、個々のスキャンコード、打鍵順、アプリ名は保存しません。遷移などの統計から入力の傾向を推測できるため、保存先の共有範囲に注意してください。旧版の履歴には個別の打鍵順が含まれます。

## テスト

```sh
python -B -m unittest discover -s analytics/tests -v
```

実機での確認には空のフォルダを用意して `record_analytics.cmd --directory "フォルダのフルパス"` で記録を開始します。Q と W を離して順に押し、W を長押ししてもリピートで件数が増えないことを確認します。USB と Bluetooth を切り替えて接続別の件数が増えること、別のキーボードの打鍵が加算されないことを、同じフォルダを指定した DB 更新とダッシュボードで確認できます。

---

## 旧ファームウェアの記録

旧 Analytics 専用ファームウェアは廃止しました。[当時のソースと検証手順](https://github.com/KonjoMitsuki/zmk-config-AroundFortyRB/tree/f908866/analytics) は Git の履歴から参照できます。Keyscope では通常版のファームウェアを使います。旧形式の記録を読み込むための Python ツールは引き続き利用できます。

## ブラウザで打鍵データを分析する

[dashboard/index.html](dashboard/index.html) をブラウザで開きます。読み込んだデータはブラウザ内で処理します。「サンプルを見る」で、手元にデータがなくても画面を試せます。

USBで直接取得するには、Analytics対応ファームウェアを使っているキーボードをPCにつなぎ、デスクトップ版のChromeまたはEdgeで「旧版のCOMから取得」を押します。初回はStudioとは別のAnalytics用COMポートを選んでください。打鍵集計・キー遷移・直近の打鍵が画面に表示されます。同じページを開いている間は「旧版のCOMから再取得」で同じポートを使えます。「取得結果を保存」を押すと、3種類のデータを1つのJSONにまとめて保存できます。

保存したデータは「JSONを開く」から選ぶか、画面にドロップして読み込みます。取得ツールが個別に出力したJSONも開けます。

打鍵集計（PoC v1〜v3）では、42キーの打鍵分布、ランキング、計測品質を確認できます。v3では、キーごとの押下時間や押下間隔、ファームウェアで指定したペアの分布も表示します。キー遷移と直近の打鍵には、それぞれ別のJSONが必要です。Windowsで3種類を取得する例です。ポート番号は実機に合わせてください。

```powershell
py analytics/tools/read_poc.py --port COM7 --out snapshot.json
py analytics/tools/read_poc.py --port COM7 --bigrams --out bigrams.json
py analytics/tools/read_poc.py --port COM7 --recent --out recent.json
```

3種類を同時に開けます。同じ種類のファイルを開き直すと、前のファイルを置き換えます。種類ごとに取得時点が異なるので、各画面の件数は同じ期間の集計とは限りません。配列IDのない42キーのファイルは、AroundForty RBの物理配列として表示します。Win Base／Mac Baseの切り替えは表示ラベルに適用されます。集計値は物理位置に対応します。

キーマップの変更を表示ラベルに反映するときは、リポジトリのルートで `python3 analytics/tools/generate_dashboard_keymap.py` を実行してください。

### 遷移の流量図とレイヤー別ヒートマップ

キー遷移の流量図では、回数が多いほど線が太くなります。矢印は押下順を示し、同じキーへの遷移は輪で表します。上位12組を表示し、遷移元を選ぶとそのキーから始まる組に絞れます。

旧版の右側用の Analytics ファームウェアは、押下を受け付けた時点のレイヤー ID を記録します。その時点で有効なレイヤーのうち、そのキーに透過以外の割り当てがある最上位のレイヤーを採用します。長押し判定や Combo の処理で、そのあとに使われるレイヤーや出力が変わる場合があります。

更新後に「旧版のCOMから取得」を押すと、直近の押下のレイヤー別ヒートマップを確認できます。長期履歴は、DBを更新して `analytics-dashboard.json` を開き直してください。更新前の記録はレイヤー不明として取り込み、全体の打鍵数には含めます。

## 旧ファームウェアで記録したデータの意味と限界

PoCが数えるのは**生成元から到達したdownイベント**です。受信前に失われた打鍵、上流キュー溢れ、チャタリング、動的マッピング変更は追跡しません。切断時の合成解放も解放イベント数に含みます。カウンタを物理打鍵の完全な実測値と表示しないでください。

時刻をIDとして重複排除しないため、異なる押下が同じmsに到達しても両方を数えます。Comboが捕捉したイベントの再投入では生成関数を呼ばないため、押下数を増やしません。

押下時間と間隔は、Centralがイベントを受け取った時刻から計算します。Peripheral側のキーはBLE通知を受けた時刻であり、物理スイッチが接触した時刻ではありません。時刻が逆行した場合は、その1件を`timing_discards`に数えてヒストグラムへ加えません。ヒストグラムは16bitで飽和し、上限に達すると`histogram_saturated`が立ちます。有向2連も16bitで65535に達すると`saturated`が立ちます。長期運用で飽和した場合にカウントを半減するなどの対策は未実装です。

直近の押下順はRAMのリングバッファだけにあり、再起動で消えます。連番は押下ごとに増えるため、同じmsの押下でも順序を復元できます。生のイベント列をフラッシュへ永続保存する処理はありません。

集計値は、保存を有効にしない限り再起動で消えます。保存版でも、最後の正常保存以降の入力は電源断で失われ得ます。`zmk_analytics_poc_copy()` はファームウェア内部の診断用APIで、ホスト認可を提供するAPIではありません。`CONFIG_ZMK_ANALYTICS_POC_REPORT` による終了時出力は、BLE／USB無効のnative試験専用です。USB開発モードの `CONFIG_ZMK_ANALYTICS_USB_POC` は別機能であり、専用CDCを使い、StudioのUARTを共有しません。ユーザーの希望により、この明示的に有効化する開発モードに限ってアンロックを省略しています。MVPの認可要件を満たしたという意味ではありません。
