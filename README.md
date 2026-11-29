# DAO Configurator V1.00

DAO SS001 IIDX Entry Model向けのWindows x64 Portableアプリとファームウェア配布ファイルです。

## ビルド

Windows 64-bit、Node.js 24.x、npm、Python 3、PowerShellが必要です。

リポジトリのルートで次を実行します。

```powershell
.\build-release.ps1
```

`release` フォルダーに次のファイルを生成します。

- `DAO-Configurator-V1.00.exe`
- `DAO_SS001_ENTRY-V1.00.hex`
- `SHA256SUMS.txt`

アプリは `app/dao-config` と `app/desktop` からビルドします。ファームウェアHEXは `firmware/entry-build-20261128/` のソースから生成し、配布フォルダーへコピーします。生成されたファイルのSHA-256は `SHA256SUMS.txt` に記録します。

生成済みの配布HEXはリポジトリに含めていません。`release/DAO_SS001_ENTRY-V1.00.hex` をビルド後に使用してください。

## ファームウェアの再生成

Entry固定版の生成スクリプトと必要な旧コードは `firmware/entry-build-20261128/` に収録しています。Python 3で次を実行します。

```powershell
cd firmware/entry-build-20261128
python build_entry_fixed_966a.py legacy/work "$env:TEMP/DAO_SS001_ENTRY-rebuilt.hex"
Get-FileHash "$env:TEMP/DAO_SS001_ENTRY-rebuilt.hex" -Algorithm SHA256
```

配布版と一致する場合のSHA-256は `95bc92dac603600b55d945ff672e2e2a4371500af92080ab29afb3371678806f` です。純正HEXと中間検証HEXを入力として使用します。`firmware/source/` は別の開発用ソース一式です。再生成の一致は実機動作の保証ではありません。
