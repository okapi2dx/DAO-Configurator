# DAO Configurator V1.00

DAO SS001 IIDX Entry Model向けのWindows x64 Portableアプリとファームウェア配布ファイルです。

## ビルド

Windows 64-bit、Node.js 24.x、npm、PowerShellが必要です。

リポジトリのルートで次を実行します。

```powershell
.\build-release.ps1
```

`release` フォルダーに次のファイルを生成します。

- `DAO-Configurator-V1.00.exe`
- `DAO_SS001_ENTRY-V1.00.hex`
- `SHA256SUMS.txt`

アプリは `app/dao-config` と `app/desktop` からビルドします。ファームウェアHEXは `firmware/DAO_SS001_ENTRY-V1.00.hex` を固定入力としてSHA-256を検証し、配布フォルダーへコピーします。
