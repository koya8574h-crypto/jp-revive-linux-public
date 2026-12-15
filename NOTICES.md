# 配布物、ソースコード、権利表示

## このリリースに含むもの

Copyright © 2026 JP Revive contributors.

本キットの独自プログラム、設定、テストは **GNU General Public License version 3 またはそれ以降**（SPDX: GPL-3.0-or-later）で提供します。無保証です。詳細は [LICENSE](LICENSE) を参照してください。第三者の著作物にはそれぞれの条件が適用されます。商標の使用許諾は含みません。

- [make-iso.py](make-iso.py) が入力取得と検証を行い、[scripts](scripts) がビルドを担当します。[config](config) に設定・テーマ・翻訳、[tests](tests) にテストがあります。ZIP自体に編集可能なソースが入っています。
- [この版のソース一式](https://github.com/koya8574h-crypto/jp-revive-linux-public/tree/v0.1.0-beta) は追加料金なしで取得できます。Linux上で `python3 -m unittest discover -s tests -v` を実行できます。設定の生成と実際のISOの起動は異なる試験です。
- スクリーンショットはJP Reviveの検証環境で撮影したインストール画面です。表示される第三者のソフトウェアやアイコン等の権利は各権利者に帰属します。

## 利用者の環境で取得するもの

本キットに公式ISO、既成の改変ISO、Deb、Snap、カーネル、ファームウェアは同梱しません。ベースとする [Lubuntuの公式イメージ](https://cdimage.ubuntu.com/lubuntu/releases/26.04.1/release/) とパッケージを利用者が配布元から取得し、手元で組み立てます。UbuntuやLubuntuの公式リリースとして配布するものではありません。

生成した環境では `/usr/share/doc/<パッケージ名>/copyright` と `/usr/share/common-licenses/` にライセンス情報があります。版は出力先の各 `.manifest.full` で確認できます。[Ubuntuのソースパッケージ](https://launchpad.net/ubuntu/+sources) と [Ubuntu Snapshot](https://snapshot.ubuntu.com/) は調査の出発点です。生成物を再配布する場合は、受領者への対応ソースや必要な通知を含め、各ライセンスと商標の条件を別途確認してください。キットのライセンスだけで生成されたISO全体の再配布を許可することはできません。

検証した媒体にはFirefox Snap rev 8763、Lubuntuの起動画像、linux-firmware-misc と linux-firmware-qlogic の許諾を確認できていないファイルが含まれます。これらの既成バイナリや起動画像をキットから除外しています。ビルド時に上流から取得する素材には含まれます。

## 商標と参考資料

JP Revive は独立したプロジェクトです。Linux® は米国その他の国における Linus Torvalds 氏の登録商標です。Ubuntu および Lubuntu は Canonical の商標です。Firefox は Mozilla Foundation の商標です。これらの名称は由来と機能の説明に使用しています。各社・団体による認定や推奨を意味しません。

- [Canonicalの知的財産権ポリシー](https://canonical.com/legal/intellectual-property-policy)
- [Mozillaの配布方針](https://www.mozilla.org/en-US/foundation/trademarks/distribution-policy/)
- [Linux Foundationの商標ガイド](https://www.linuxfoundation.org/legal/the-linux-mark)
- [GNU GPLv2](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html) ／ [GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html)
