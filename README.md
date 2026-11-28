# DAO Configurator V1.00

DAO SS001向けWindows x64 Portable ConfiguratorとEntryファームウェアのリリース用ソースです。

## ビルド

Windows 64-bitとNode.js 24.x、npm、PowerShellが必要です。

PowerShellで .\build-release.ps1 を実行してください。

実行すると、次の2ファイルを release フォルダーに作成します。

- DAO-Configurator-V1.00.exe — app フォルダーのソースからビルドしたWindows x64 Portableアプリ
- DAO_SS001_ENTRY-V1.00.hex — 固定済みENTRYファームウェア

アプリの内部バージョンは1.0.1です。配布ファイル名はV1.00に統一しています。

ENTRY HEXは firmware/DAO_SS001_ENTRY-V1.00.hex を固定入力として使用し、SHA-256を検証してから配布名でコピーします。SS001 v1.23純正HEXを基準にした8051 Cソース、Pythonのビルド・監査ツール、テスト、日本語設計資料は firmware/source/DAO-SS001-Firmware-Source/ に個別ファイルで収録しています。このソース一式はオフライン開発用で、V1.00 ENTRY HEXを生成するビルド入力ではありません。実機検証とデバイスへの書込み・読戻しは未完了です。

app/beef-tool/avrdude/ は既存のBEEF BOARD用ファームウェア書き込み画面が使用し、Portableアプリに同梱します。SS001のENTRY HEXの生成・書き込みには使用しません。SS001の更新は専用のDAOupdate.exeで行います。

ビルド後のSHA-256は release/SHA256SUMS.txt に出力します。

## GitHub Releases

配布用EXEとHEXは[GitHub Releases V1.00](https://github.com/okapi2dx/DAO-Configurator/releases/tag/V1.00)からダウンロードできます。ソースリポジトリにはビルド入力とアプリのソースを保存しています。
