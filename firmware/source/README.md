# SS001 Firmware Source

SS001ファームウェアの開発ソース一式を個別ファイルで収録しています。

- ソースディレクトリ `DAO-SS001-Firmware-Source/`
- ファイル数 94
- 合計サイズ 818,559 bytes
- SHA-256一覧 `SHA256SUMS.txt`（本ディレクトリからの相対パス）

8051 Cモジュール、Pythonのビルド・パッチ・監査ツール、テスト、日本語の設計資料、純正入力 `stock/SS001_v1.23.hex` を含みます。

## 検証

`SHA256SUMS.txt` の各ハッシュで個別ファイルを検証できます。ソースディレクトリ内の `SOURCE_MANIFEST_SHA256.txt` も同梱しています。

## 実機検証状況

現時点の検証はオフライン環境のみです。USB、EEPROM、ターンテーブル、ハードウェア割込み、実機への書込み・読戻しは未検証です。候補プロファイルは `flash_ready=false`、`hardwareBringupApproved=false`、`productQualified=false` です。
