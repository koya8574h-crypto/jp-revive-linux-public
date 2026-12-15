# JP Revive v0.1.0 Beta のダウンロード

## [ビルドキットをダウンロード（ZIP）](https://github.com/koya8574h-crypto/jp-revive-linux-public/releases/download/v0.1.0-beta/jp-revive-0.1.0-beta-kit.zip)

[SHA-256 一覧](https://github.com/koya8574h-crypto/jp-revive-linux-public/releases/download/v0.1.0-beta/SHA256SUMS) ｜ [リリースページ](https://github.com/koya8574h-crypto/jp-revive-linux-public/releases/tag/v0.1.0-beta) ｜ [導入手順](INSTALL.md)

**これはISOを作るためのソース一式です。** ZIPをUSBに書き込んでも起動しません。ビルド用の Ubuntu 環境で公式の入力をダウンロードし、手元にJP ReviveのISOを生成します。完成ISOそのものは配布していません。[配布対象と理由](NOTICES.md)

### ダウンロードを確認する

上のZIPと SHA256SUMS を同じディレクトリに保存します。自動生成された「Source code」のZIPは別のファイルです。

Ubuntu では、そのディレクトリで次を実行します。

```bash
sha256sum -c SHA256SUMS
unzip jp-revive-0.1.0-beta-kit.zip
cd jp-revive-0.1.0-beta
```

Windows でZIPだけ先に確認する場合は、PowerShellで以下を実行し、表示されたハッシュを SHA256SUMS と比較します。大文字と小文字は区別しません。

```powershell
Get-FileHash .\jp-revive-0.1.0-beta-kit.zip -Algorithm SHA256
```

一致を確認したら [ISOの作成とインストール](INSTALL.md) に進んでください。ISOを作る際には約3.93 GBのベースイメージと追加のパッケージを取得します。テストに使用した候補ISOは4,259,250,176バイトです。手元の生成物は出力先の SHA256SUMS で確認してください。

### どこまで確認したか

このキットのビルド本体と同じソースでISOを作り、通常・最小・OEMの導入を試しました。テスト用ISOの生成には検証済みキャッシュを使用しました。新しい取得ツールは署名・ハッシュ照合と不正な入力の拒否を確認しています。新規環境での自動取得から最終ISO生成までの一括試験は未実施です。

[既知の問題と検証結果](README.md#既知の問題) ｜ [不具合を報告する](https://github.com/koya8574h-crypto/jp-revive-linux-public/issues/new)
