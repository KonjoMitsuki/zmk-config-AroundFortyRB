# Analytics版の無線切断調査

> 旧ファームの調査記録です。本文で参照する旧ソースやテストは[廃止前のコミット](https://github.com/KonjoMitsuki/zmk-config-AroundFortyRB/tree/f908866) にあります。

## 報告された症状

2026-11-14: Analytics版で、入力中にも左右とも入力できなくなる。
発生までの時間は約1分との目安で、右側の電源入れ直し・リセットで復帰する。
実機の切断理由やクラッシュログは未取得。

## 見つかった不具合と修正

`analytics/src/timing.c` のペア間隔ヒストグラムでは、
境界値 `{20, 40, 60, 80, 100}` の5要素に対し、
`bin_index()` にヒストグラムのビン数6を渡していた。
登録ペア（既定では位置0/1）を100〜249ms間隔で押すと、6番目の境界値を
範囲外から読む。読み取った値次第で戻り値が6となり、6要素の
`pair_near` / `pair_overlap` の範囲外にも書き込む。
最後のペア・CPクラスでは統計構造体の末尾も越え得る。

修正前のコードに境界値テストを追加し、AddressSanitizerで
`global-buffer-overflow`（`bin_index()` の2バイト読取り）を再現した。
この不具合は停止や集計値破損の原因になり得るが、実機の切断と
同じ原因であることはまだ確認できていない。

修正では探索する境界数をビン数−1とし、境界数＋1がビン数に
一致することをコンパイル時に検査する。0〜250msの境界前後を
CC / PP / CP両方向で検査し、CIのホスト試験にもASan / UBSanを追加した。
統計の保存形式や物理配置IDの変更は不要。

## 検証

```sh
cmake -S analytics/tests -B /tmp/aroundforty-analytics-check -G Ninja \
  -DANALYTICS_TEST_SANITIZERS=ON
cmake --build /tmp/aroundforty-analytics-check
ctest --test-dir /tmp/aroundforty-analytics-check --output-on-failure
python3 -B -m unittest discover -s analytics/tests -p test_read_poc.py -v
```

ホストC試験3件とPython試験9件は修正後に成功。
ptrace制約のある実行環境ではLeakSanitizerが動かないため、
`ASAN_OPTIONS=detect_leaks=0` を付けてC試験を実行した。
アドレス検査と未定義動作検査は有効のまま。

2026-11-15にローカルビルド環境を構築し、ファームウェアも生成した。
実機での切断再現・解消確認は未実施。

| ビルド | Flash | RAM | 結果 |
|---|---:|---:|---|
| 右 Analytics USB＋保存 | 282,096 B | 171,902 B | UF2生成成功 |
| 左 | 177,500 B | 67,952 B | UF2生成成功 |
| 右 通常版（比較用） | 271,768 B | 89,438 B | UF2生成成功 |

右の実効設定はAnalytics／USB取得／永続化が有効、自動保存600秒、
物理配置IDは `aroundforty-rb:matrix-v1`。左右ともスリープ無効を確認した。
右ELFに計数用wrapperとtiming処理が含まれることも確認した。
既存の非推奨設定や上流コード由来の警告は残るが、ビルドは成功。

構築した環境で追加検証し、上流Combo／hold-tap 25件、実際のsettings／NVSを使う
保存・復元8件、local／peripheral発生元とイベント再投入の計数probe 1件が成功。
メモリ検査付きホストC 3件とPython 9件も、同環境で成功した（合計46件）。

### ローカルビルド環境

環境はGit管理外の `build/local-zephyr/` に隔離した。
ZMKと依存モジュールは既存manifestと同じ版で、リポジトリのmanifestは変更していない。

- ZMK: `edf5c0814fd3ea202e43aad2d68fd32e882a518c`（v0.3.0）
- Zephyr: `dacab4875df72109b96cc8977547a0dc04875bcd`
- SDK: Zephyr SDK 0.16.8 / ARM GCC 12.2.0（公式SHA-256と照合済み）
- Python: 3.10.12、west: 1.5.0
- 旧nanopbが必要とする `pkg_resources` のため、隔離環境のsetuptoolsを80.9.0に固定
- 解決済み依存: `build/local-zephyr/manifest-frozen.yml`
- Python依存: `build/local-zephyr/python-requirements.txt`

現在のローカルビルドは通常版の左右のみを対象とする。引数を省略すると右側をビルドする。

```sh
bash tools/build_local_firmware.sh left
bash tools/build_local_firmware.sh right
```

各UF2は `build/firmware/aroundforty-l/zephyr/zmk.uf2`、
`build/firmware/aroundforty-r/zephyr/zmk.uf2` に生成される。
ビルドログは `build/local-zephyr/*build.log`。
書込み用のファイルと検証記録を `build/firmware/wireless-fix-20261115/` にまとめた。

## 当時の Analytics 版の書き換え後の確認手順

1. `build/firmware/wireless-fix-20261115/AroundForty-RB_R-analytics-timing-fix.uf2`
   を右側へ書き込む。この修正の反映は右側だけでよい。
   ペアリングや保存統計を消去する操作は必要ない。
2. USBを外して左右のキー・トラックボールを使い、10分以上連続入力する。
   登録ペアの位置0/1を100〜249ms程度離して押す操作も含める。
3. 自動保存が動く10分を越えて使用し、切断しないことを確認する。
   USBをつないでGET / BIGRAMS / SAVEと保存後の再起動・復元も確認する。
4. 再発する場合は、接続先OS、右のリセットからの経過時間、
   切断後にUSB入力・Analytics取得が動くかを記録する。
   通常版との比較とBLE切断理由／クラッシュログで次を切り分ける。

左右のconfでは `CONFIG_ZMK_SLEEP=n`。自動保存は600秒間隔なので、
約1分という目安だけからスリープや自動保存が原因とは判断しない。

## 2026-11-27 トラックボール操作中の切断

Windows上では右のAnalyticsがCOM10（USBのMI_03）、もう一つのUSBシリアルが
COM5（MI_00）。COM7はBluetooth SPPだった。番号はPCやUSBポートで変わり得る。
COM10で空行に対するAnalyticsのJSON応答を実測した。USBシリアルが開ける場合も
キーボードのHID出力先はUSBまたはBLEになり得る。

右のAnalytics版はHIDと2つのCDCポートを使う。使用中のZephyrの
`drivers/usb/device/usb_dc_nrfx.c` は、USBイベントのメモリプールが枯渇すると
保留イベントを破棄し、USBコントローラーを再初期化する。この経路が実機で
発生したかは未確認。Analytics版でのみイベント数を32から64へ増やし、
`DIAG` で起動後のピークと上限を読めるようにした。

右のAnalytics UF2を書き込み、`analytics/tools/watch_connection.ps1` を
Windows側のローカルフォルダーにコピーする。そのフォルダーでPowerShellを開き、
次を実行して普段のスクロール・マウス操作を行う。WSL共有上のスクリプトは
署名を要求される場合がある。実行ポリシーの指定は子プロセスにだけ適用される。

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\watch_connection.ps1 -Port COM10 | Tee-Object -FilePath "$env:TEMP\aroundforty-connection.jsonl"
```

切れたらリセット前に、右の文字キー・左の文字キー・ボールの反応と発生時刻を控える。
監視はCtrl+Cで終了する。ポートを別のアプリが開いている間も `unavailable`
になるので、アクセス拒否の行と、応答タイムアウト・ポート消失の行を区別する。

- `output` は実際に選択されたHID出力先。`layer_mask` は有効レイヤーのビットマスク。
- `usb_events_peak` は起動後の最大同時使用数。32を超えれば旧容量を超える負荷を観測したことになる。64に達しても、確保に失敗したことまでは示さない。
- `split_disconnects` が増えた場合は右と左のBLEリンクが切れている。`last_split_reason` は直近のHCI理由コードを10進で示す。
- `uptime_ms` が小さく戻れば右側の再起動。ポートが戻ったときに値が進み続けていれば、その間も右側が動作していたことが分かる。
- 旧版は `without DIAG` と表示される。その場合もシリアル応答の有無は記録できる。

## 2026-11-29 23:54 の切断

Windows の Kernel-PnP / Device Management（イベント1010）に、23:54:10、
23:54:31–32、23:54:44–45 の3回、AroundFortyRB の Bluetooth HID の
キーボード・マウス・コンシューマー制御がバスから消えた記録がある。
USB 本体、USB HID、COM5、COM10 の最終認識時刻は 23:54:37。
利用者は復旧時に電源を入れ直し、USB を挿しても入力が反応しなかった。
電源操作と挿抜の正確な時刻は不明。23:57 に COM10 は応答したが、
実機は DIAG 未対応で、発生時の出力先と BLE 切断理由は取得できなかった。

11月30日の右 Analytics 診断版は、PC などホスト側との BLE 切断回数
（`host_disconnects`）、直近の HCI 理由（`last_host_reason`）、
発生した起動後のミリ秒（`last_host_disconnect_ms`）も返す。
`usb_hid_ready` は問い合わせ時にファームが USB HID を使用可能と判定しているかを示す。
無線で再発した場合は、右の電源を維持したまま USB をつなぎ、
上の監視コマンドで取得する。切断記録は RAM にあり、右の再起動で消える。
USB を挿すと出力先は変わり得るため、後から取得した `output` は取得時点の値として読む。

## 2026-12-01 01:04 の切断

01:04:16 に Windows の Kernel-PnP / Device Management（イベント1010）が
AroundFortyRB の Bluetooth HID 3個を同時に取り外した。利用者は右の電源を
入れたまま USB を接続し、右側の LED が青く点灯し続けると報告した。
別のPC側USBポートに差し替えた直後も、Windows に右のUSB本体やCOMポートは
現れず、DIAG は取得できなかった。水色の場合は通常 AML マウスレイヤーを
示し、ボール操作が止まると約2秒で解除される設定。LEDの色とWindowsの
記録だけではファーム停止箇所やBLE切断理由を確定できない。
USB を接続したまま右の電源スイッチを操作しても、LED点灯とUSB未認識が
続いた。USB を抜いてから右の電源を入れ直すと、LED表示とBluetooth入力が
復帰したと利用者から報告があり、再接続後の COM5 と COM10 も Windows 上で
確認した。完全な電源断で復帰するが、停止中のファーム診断は取得できなかった。
