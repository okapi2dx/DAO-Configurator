# DAO Configurator V1.00

DAO SS001向けWindows x64 Portable ConfiguratorとEntryファームウェアのリリース用ソースです。

## ビルド

Windows 64-bitとNode.js 24.x、npm、PowerShellが必要です。

PowerShellで .\build-release.ps1 を実行してください。

実行すると、次の2ファイルを release フォルダーに作成します。

- DAO-Configurator-V1.00.exe — app フォルダーのソースからビルドしたWindows x64 Portableアプリ
- DAO_SS001_ENTRY-V1.00.hex — 固定済みENTRYファームウェア

アプリの内部バージョンは1.0.1です。配布ファイル名はV1.00に統一しています。

ENTRY HEXは firmware/DAO_SS001_ENTRY-V1.00.hex を固定入力として使用し、SHA-256を検証してから配布名でコピーします。このリポジトリには元の8051解析・監査ツールチェーンを含めていないため、純正HEXからのファームウェア再生成には別途そのツールチェーンが必要です。

ビルド後のSHA-256は release/SHA256SUMS.txt に出力します。

## GitHub Releases

配布用EXEとHEXは[GitHub Releases V1.00](https://github.com/okapi2dx/DAO-Configurator/releases/tag/V1.00)からダウンロードできます。ソースリポジトリにはビルド入力とアプリのソースを保存しています。
