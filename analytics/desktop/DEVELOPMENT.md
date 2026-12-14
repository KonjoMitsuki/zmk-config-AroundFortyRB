# Keyscope の開発

## Windows ビルド

Windows x64 の Python 3.12〜3.14 と `py` を用意し、リポジトリのルートで実行します。

```powershell
py -3 -B -m unittest discover -s analytics/tests -v
powershell -NoProfile -ExecutionPolicy Bypass -File .\analytics\desktop\build.ps1
```

ビルドは一時フォルダの仮想環境で Qt Widgets と PyInstaller を使用します。合成データでソースとパッケージの両方を検証し、`build/Keyscope.exe` と `build/desktop-preview/` を生成します。アプリの `--self-test <出力先>` では実機の入力を受信しません。出力先は空のフォルダを使います。

## 機種を追加する

1. `analytics/tools/keyboard_profile.py` の `Profile` と `Key` を使い、機種単位で定義を作成します。定義例は `aroundforty_profile.py` です。配列、座標、左右、レイヤー、通常・Shift のスキャンコード、計測ペア、製品名、VID/PID を指定します。位置番号やレイヤー列の順序、ペアを変えるときは履歴を混ぜないように `layout_id` を変更してください。
2. `desktop/main.py` の `PROFILES` に登録します。2機種目から設定に次回起動時の機種選択が現れます。計測対象は1機種ずつです。従来の AroundForty 以外の機種では、共有先も配列IDのハッシュで分けます。
3. `windows_usb.py` が扱う複合 USB HID と BLE HID の両方で、実機名と親デバイス階層が一致することを確認します。異なる種類の接続には個別の識別処理が必要です。機種名やIDだけで他機種を許可しないでください。
4. `analytics/tests/test_desktop.py` と `desktop/smoke.py` に異なるキー数、レイヤー番号を使う例があります。旧ファームのデータ取り込みは AroundForty の旧形式専用です。

## 構成

- `service.py` が機器の監視とローカル保存、履歴の統合を別スレッドで実行します。UI には集計済みの値と状態を渡します。
- `library_store.py` は保存先ごとの SQLite DB に既存の履歴とセッションの最新リビジョンを取り込みます。送信待ちをDBで管理し、変更のあった集計ファイルだけを共有します。
- `dashboard.py` と `charts.py` が Qt Widgets と QPainter で描画します。配色、スタイル、アイコンは `appearance.py` で定義します。ブラウザ、WebView、外部サーバーは使用しません。
