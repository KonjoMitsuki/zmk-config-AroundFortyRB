# AroundForty RB の Bluetooth 更新

左右の XIAO nRF52840 を片側ずつ更新します。対象は Adafruit 互換の BLE Legacy DFU を使えるブートローダーと SoftDevice S140 7.2.0 または 7.3.0 の組み合わせです。ZIP に含まれるのは通常版の ZMK アプリケーションだけです。

## 初回は USB で導入

1. 片側を USB で接続し、リセットを約 0.5 秒以内に2回押します。表示されたドライブの `INFO_UF2.TXT` で、ブートローダーの版、`Board-ID`、`SoftDevice` を確認します。左右でそれぞれ確認してください。
2. GitHub Actions の `firmware` を展開し、接続中の側に合う `AroundForty-RB_L` または `AroundForty-RB_R` で始まる UF2 をコピーします。もう片側にも対応する UF2 を書き込みます。ローカルビルドの場合は下表のファイルを使います。
3. 再起動後、左右ともキー入力できることを確認します。ZMK Studio に保存した割り当てが優先される場合は、必要な編集内容を控えてから Studio の「Restore Stock Settings」でファームウェア内の配置に戻せます。Studio での編集内容は消去されます。

| 更新先 | 初回・復旧用 USB ファイル | Bluetooth 更新用 ZIP |
| --- | --- | --- |
| 左 | `build/firmware/aroundforty-l/zephyr/zmk.uf2` | `AroundForty-RB_L.zip` |
| 右 | `build/firmware/aroundforty-r/zephyr/zmk.uf2` | `AroundForty-RB_R.zip` |

## WSL からコマンドで更新

初回の USB 導入後、左右とも通常起動した状態でリポジトリのルートから実行します。Windows 側の Bluetooth、GitHub CLI（`gh.exe auth login` 済み）、Python 3（`py.exe` と pip）を使います。

```bash
# コミット済みの変更を push し、ビルドを待って左から順に更新
git push && ./dfu both
```

すでに push してある場合は次のいずれかを実行します。

| コマンド | 動作 |
| --- | --- |
| `./dfu` | 左右の ZIP を取得・確認。Bluetooth 接続も書き込みもしない |
| `./dfu left` | 左だけ更新。案内が出たら Settings ＋ G |
| `./dfu right` | 右だけ更新。案内が出たら Settings ＋ H |
| `./dfu both` | 左を更新し、左右の再接続を確認して Enter を押すと右の案内に進む |

1. 現在のブランチと HEAD に一致する `KonjoMitsuki/zmk-config-AroundFortyRB` の `build.yml` が成功するまで待ちます。未コミットの変更は含まれません。
2. **画面に対象キーが表示されてから**右下の Settings を 0.2 秒以上押したまま、指定された G または H を 2 秒長押しして離します。2 分以内に新たに現れた `AdaDFU` 1 台に自動で転送を開始します。転送中は電源を切らないでください。
3. 再起動後、左右で `gh` を入力できることを確認します。

初回は左右を自動判別できません。周囲で別の機器を DFU モードにせず、指定された側だけを操作してください。成功時に `build/dfu/addresses.json` に左右のアドレスを保存します。開始前から候補がある場合、複数ある場合、登録と合わない場合は転送しません。基板を交換したときは、このファイルを退避して左右を登録し直せます。

ZIP、Bleak、[nrf_dfu_py の転送ライブラリ](https://github.com/recrof/nrf_dfu_py/blob/409e4b75d55c8d75859022217dfba0db33730f16/dfu_lib.py) は初回利用時に `build/dfu/` 以下に取得します。PRN は 8、High MTU はオフです。キー操作で起動したブートローダーに直接接続します。コマンド経由の実機転送は未検証です。

## スマホから Bluetooth で更新

1. GitHub Actions の `ble-dfu` をダウンロードし、外側のアーカイブだけを展開します。更新する側の ZIP をスマホの [nRF Device Firmware Update](https://www.nordicsemi.com/Products/Development-tools/nRF-Device-Firmware-Update) で選びます。パケット受信通知（PRN）は 8 以下に設定します。
2. 左右が接続された状態で、右の Settings キー（R4C4）を 200 ms 以上押したまま、下表のキーを2秒長押しします。短くタップした場合は何も入力されません。中止するときは2秒以内に対象キーを離します。
3. キーを離し、アプリで新たに現れた DFU デバイスを選んで転送します。左右で同じデバイス名が表示される場合があります。片側の転送と再起動が終わり、左右が再接続してから次の側を更新してください。

| 更新先 | Settings / Mac-Settings で長押しする位置 |
| --- | --- |
| 左 | L2C1（通常配列の G） |
| 右 | R2C1（通常配列の H） |

左側への起動指示は右側から送ります。左右がつながらない場合や転送中断後に起動しない場合は、対象側を USB で接続し、初回と同じ手順でその側の UF2 を書き直します。DFU デバイスが表示されない場合は、実機のブートローダーが BLE DFU に対応しているか確認してください。[Adafruit nRF52 Bootloader](https://github.com/adafruit/Adafruit_nRF52_Bootloader#how-to-use)

## ローカルでの生成

リポジトリのルートで、既存のローカルビルド環境を使って実行します。ZIP は `build/firmware/ble-dfu/` に出力されます。

```bash
bash tools/build_local_firmware.sh left
bash tools/build_local_firmware.sh right
python3 -m venv build/dfu-venv
source build/dfu-venv/bin/activate
python -m pip install adafruit-nrfutil==0.5.3.post16
python tools/package_ble_dfu.py
```

生成ツールは UF2 のアドレスと機種 ID を検査し、アプリ領域のデータを [Adafruit nRF Util](https://github.com/adafruit/Adafruit_nRF52_nrfutil) でパッケージ化します。対象の SoftDevice ID は S140 7.2.0 が `0x0100`、7.3.0 が `0x0123` です。[Nordic の互換性情報](https://devzone.nordicsemi.com/f/nordic-q-a/95436/dfu-ota-with-a-new-sdk---error-sdk-version)
