# DAO Configurator V1.00

DAO SS001 IIDX Entry Model向けのWindows x64 Portableアプリとファームウェア配布ファイルです。

## 対応基板

DAOコントローラーの **SS001 V0.4 基板**に対応しています。お使いの基板が対象かどうかは、写真のように基板上に印字された `SS001 V0.4` を確認してください。入力やLEDの設定を変更するには、SS001用の対応ファームウェアが必要です。

![基板上に SS001 V0.4 と印字されたDAOコントローラーの基板](docs/images/dao-ss001-v04.jpg)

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

## ファームウェア

V1.00の配布HEXはREV9675です。入力設定、LED設定の基板保存とHID-Light出力に対応します。ファームウェアは上記のビルド手順で生成します。実機での全機能検証は完了していません。
