# zmk-config-AroundFortyRB

Around Forty RBのファームウェアです。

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

全14レイヤーの現行配置は [keymap.md](keymap.md) にあります。CLIP STUDIO PAINT用の操作は [CLIP_STUDIO.md](CLIP_STUDIO.md) を参照してください。
設定の本体は [config/AroundForty-RB.keymap](config/AroundForty-RB.keymap) です。
WindowsはJIS、macOSはUS配列を前提としています。

座標は `L/R`（左手/右手）＋上からの段＋`C`＋中央からの縦列番号です。
3・4段目の中央寄りの親指キーは `C0`、その隣は `C1`。1・2段目は `C1` から始まります。空白の縦列は飛ばします。例: `L1C1(T)`、`L4C1(SPACE)`、`R4C1(ENTER)`。
キー名付きの物理図は [keymap-physical-template.md](keymap-physical-template.md) を参照してください。

| 操作 | Windows | macOS |
| --- | --- | --- |
| R4C1をタップ／長押し | Enter／Num（6） | Enter／Mac-Num（7） |
| R4C4を1回タップ | AML自動OFF（クリスタを維持） | AML自動OFF（クリスタを維持） |
| R4C4を2回タップ | AML自動ON/OFF | AML自動ON/OFF |
| R4C4を長押し | Settings（10） | Mac-Settings（13） |
| L3C0をタップ／長押し | PRINTSCREEN／CLIP_STUDIO（9）をON/OFF | 入力切替（タップ・長押しの区別なし） |
| Settingsを保持してL1C3 | CLIP_STUDIO（9）をON/OFF | CLIP_STUDIO（9）をON/OFF |
| Settingsを保持してL1C5 | AML自動ON/OFF | AML自動ON/OFF |
| Settingsを保持してL1C4を1回／2回タップ | AML自動OFF／切替（クリスタを維持） | AML自動OFF／切替（クリスタを維持） |
| R3C0をタップ | @ | [ |

R3C0は見た目の3行目右中央のキーです。座標は `keymap.md` 冒頭の表を参照してください。
Settingsを保持してL3C0を押すとWin、L4C0を押すとMacへ切り替わります。

AML中のR1C4（スクロール上）とR3C4（中クリック）は、押してもAMLを解除しません。
AMLは最後のトラックボール入力から2000msで解除され、その他の解除対象キーでも解除されます。
起動時はAML自動OFFです。AML-On（12）を有効にしたときだけ、トラックボール入力でAMLが自動発動します。
AML-On中も数字レイヤーと縦スクロールレイヤーでのスクロールは使えます。

左のLEDはクリスタONで紫、右はAML自動ONで緑、マウスレイヤー動作中は水色です。
両方ONなら左右で同時に表示します。設定と左右両方への書き込み手順は
[左右の状態LED](docs/status-led.md)を参照してください。

配置表の再生成:

```bash
python3 tools/zmk_keymap_physical.py --src config/AroundForty-RB.keymap --out keymap.md --map tools/around_forty_rb_mapping.json
```

## Keyboard Analytics

通常版の AroundForty RB を USB 有線または Bluetooth LE で使うときに、Windows で打鍵統計を記録します。[起動・移行手順](analytics/README.md)に沿って、OneDrive の過去データと一緒に[ダッシュボード](analytics/dashboard/index.html)で確認できます。位置・左右・レイヤーは Win-Base（JIS）の出力から推定します。

旧ファームウェア版の資料

- [要件・仕様書](Data/docs/zmk-keyboard-analytics-spec-v0.3.md)
- [レビュー結果・PoC検証記録](Data/docs/zmk-keyboard-analytics-poc.md)
