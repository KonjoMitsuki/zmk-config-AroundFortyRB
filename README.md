# zmk-config-AroundFortyRB

Around Forty RBのファームウェアです。

[Bluetoothでのファームウェア更新（BLE DFU）](docs/ble-dfu.md) に初回のUSB導入手順と左右の操作をまとめています。
導入後は WSL から `git push && ./dfu both` でビルドを待って左右を順に更新できます。ZIP の取得と確認だけなら `./dfu` を使います。

---

## mainブランチで実装済み

🟢Zmkfirmware v0.3に対応。（tsunoshuu様、PR感謝します）

🟢PMW3610のドライバを「badjeff/zmk-pmw3610-driver」に変更

🟢ZMK Studioに対応

🟢全角半角の切り替えマクロ：全角半角のトグルが一つのキーで可能

🟢2種類のScroll Layer：上下左右のスクロールができるレイヤーと、縦限定スクロールができるレイヤーがあります

🟡Prospector Scannerの対応はいったん見送っています　/ ※Bluetooth接続が不安定になるため

以下、ご利用ガイドです。

https://note.com/razily/n/n0b3c5ff58d92

---

## 以下はmainブランチには未実装の開発版（dev-main）のみの機能です

🟢Slow Curor layer：カーソル速度を一時的に遅くて精密操作をしやすくします

---

# keymap

全15レイヤーの現行配置は [keymap.md](keymap.md) にあります。CLIP STUDIO PAINT用の操作は [CLIP_STUDIO.md](CLIP_STUDIO.md) を参照してください。
設定の本体は [config/AroundForty-RB.keymap](config/AroundForty-RB.keymap) です。
WindowsはJIS、macOSはUS配列を前提としています。

座標は `L/R`（左手/右手）＋上からの段＋`C`＋中央からの縦列番号です。
3・4段目の中央寄りの親指キーは `C0`、その隣は `C1`。1・2段目は `C1` から始まります。空白の縦列は飛ばします。例: `L1C1(T)`、`L4C1(SPACE)`、`R4C1(ENTER)`。
キー名付きの物理図は [keymap-physical-template.md](keymap-physical-template.md) を参照してください。

| 操作 | Windows | macOS |
| --- | --- | --- |
| R4C1をタップ／長押し | Enter／Num（7） | Enter／Mac-Num（8） |
| R4C4を1回タップ | AML自動OFF（クリスタを維持） | AML自動OFF（クリスタを維持） |
| R4C4を2回タップ | AML自動ON/OFF | AML自動ON/OFF |
| R4C4を長押し | Settings（11） | Mac-Settings（14） |
| L3C0をタップ／長押し | PRINTSCREEN／CLIP_STUDIO（10）をON/OFF | 入力切替（タップ・長押しの区別なし） |
| Settingsを保持してL1C3 | CLIP_STUDIO（10）をON/OFF | CLIP_STUDIO（10）をON/OFF |
| Settingsを保持してL1C5 | AML自動ON/OFF | AML自動ON/OFF |
| Settingsを保持してL1C4を1回／2回タップ | AML自動OFF／切替（クリスタを維持） | AML自動OFF／切替（クリスタを維持） |
| R3C0をタップ／長押し | @／通常配列と大西配列を切替 | [ |

R3C0は見た目の3行目右中央のキーです。座標は `keymap.md` 冒頭の表を参照してください。
Settingsを保持してL3C0を押すとWin、L4C0を押すとMacへ切り替わります。

大西配列（Onishi-JIS、レイヤー2）はホスト側のJIS設定で使います。
`@` キーを約300ms長押しして切り替えます。`Space` を長押ししながら
同じキーを押すと `/` が入力できます。長押し機能は通常配列と同じ物理位置です。
大西配列では `E` 長押しでCtrl、`A` または `Enter` 長押しで数字、
`H` 長押しで縦スクロール、`B` 長押しで手動AMLが使えます。
左上2キーの同時押しでEscを入力します。通常配列では `Q + W`、大西配列では `Q + L` です。

大西配列を追加したことで、旧レイヤー2以降の番号は1つ繰り下がりました。
以前のファームウェアでZMK Studioに保存した割り当てがある場合は、内容を控えてから
Studioの「Restore Stock Settings」で新しい配列を読み込み、必要な割り当てを設定し直してください。

AML中のR1C4（スクロール上）とR3C4（中クリック）は、押してもAMLを解除しません。
AMLは最後のトラックボール入力から2000msで解除され、その他の解除対象キーでも解除されます。
起動時はAML自動OFFです。AML-On（13）を有効にしたときだけ、トラックボール入力でAMLが自動発動します。
AML-On中も数字レイヤーと縦スクロールレイヤーでのスクロールは使えます。

左のLEDはクリスタONで紫です。右は大西配列中に黄色が優先され、通常配列では
AML自動ONの待機中に緑、マウスレイヤー動作中に水色です。設定と左右両方への書き込み手順は
[左右の状態LED](docs/status-led.md)を参照してください。

配置表の再生成:

```bash
python3 tools/zmk_keymap_physical.py --src config/AroundForty-RB.keymap --out keymap.md --map tools/around_forty_rb_mapping.json
```

## Keyboard Analytics

Windows アプリ [Keyscope](analytics/desktop/README.md) で USB・Bluetooth LE の打鍵計測、記録、履歴の統合、ダッシュボード表示まで行えます。保存先はこの PC または任意のフォルダです。[ビルドと機種追加](analytics/desktop/DEVELOPMENT.md) · [旧版ツール](analytics/README.md)

旧ファームウェア版の資料

- [要件・仕様書](Data/docs/zmk-keyboard-analytics-spec-v0.3.md)
- [レビュー結果・PoC検証記録](Data/docs/zmk-keyboard-analytics-poc.md)
