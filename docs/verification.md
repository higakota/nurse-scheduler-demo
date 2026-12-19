# テストと確認方法

## 現在確認していること

公開サンプルでは、Windows / Python 3.13で569件の自動テストが通っています。実在する職員・勤務表はテストに使わず、一時DBと仮名を使います。

| 分類 | 例 | テスト |
|---|---|---|
| Excel取込 | 対象月、日付、赤字、縦書き、確認前に保存しない | [test_doctor_import.py](../tests/test_doctor_import.py)、[test_doctor_colors.py](../tests/test_doctor_colors.py) |
| 勤務条件 | 希望休・有給、週上限、前月との連勤 | [test_scheduler.py](../tests/test_scheduler.py)、[test_weekly_work.py](../tests/test_weekly_work.py) |
| 応援 | 承諾済みの時間帯を維持、職種別の不足 | [test_help_commitments.py](../tests/test_help_commitments.py)、[test_help_role_preference.py](../tests/test_help_role_preference.py) |
| 表の状態 | 古い表への遷移・上書き防止、確認中は不変 | [test_roster_navigation.py](../tests/test_roster_navigation.py) |
| 入力 | 医師予定から始める入口と順序、会議の一括保存、競合時に部分保存しない | [test_meeting_attendance.py](../tests/test_meeting_attendance.py)、[test_workflow_guidance.py](../tests/test_workflow_guidance.py) |
| 運用 | バックアップ、版の切り替えと復帰 | [test_operations.py](../tests/test_operations.py) |
| Windows配布 | 新規導入・更新・復帰でDBを保持、破損ファイルの拒否、一時的なファイルロックへの再試行 | [test_desktop_distribution.py](../tests/test_desktop_distribution.py) |
| 公開体験版 | 別ブラウザのデータとバックアップを分離、本人のみ初期化 | [test_web_demo.py](../tests/test_web_demo.py) |
| サンプル | 架空DB初期化、Excel解析、作成結果、画面表示 | [test_portfolio_demo.py](../tests/test_portfolio_demo.py) |

件数は現時点の実行結果であり、過去の各コミットで569件通ったという意味ではありません。機能追加・修正に合わせてテストも追加しています。

## 再実行

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

絞って確認する例：

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_roster_navigation.py
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_portfolio_demo.py
```

## 手動確認すること

- 作成・応援登録・変更確認・編集を往復して、同じ表を確認できるか。
- 希望休・有給を半日単位で変更し、保存前後の差分を確認できるか。
- 印刷プレビューで日付・職員名・希望欄が切れないか。
- 架空データを使ってバックアップを保存・復元できるか。

## Windows配布の手動確認

実用側の配布ファイルを、同じWindows PCの別フォルダへ導入し、仮名スタッフの登録・更新・前の版への復帰を確認しました。PythonとGitをPATHから外した起動、Excelの読取候補表示、バックアップ画面、Windowsショートカット作成も確認しています。実データと配布バイナリは公開していません。使用者の別PCでの初回導入は未確認です。

この確認は、公開サンプルの自動テストや、使用者の実機での確認とは別のものです。[配布処理と手順](windows-install.md)

## 確認の限界

探索時間内の最適解を保証しない。認証・公開サーバーの権限管理は未実装。実運用では利用者による人数・希望・勤務条件の最終確認が必要。

業務時間の削減率、利用者数、導入効果などの数値は測定していないため掲載していません。テストの件数と業務上の効果は別の確認項目です。

## 自動実行

GitHub ActionsのWindows / Python 3.13・3.14で、依存関係のインストール、pip check、全テスト、初回サンプル初期化とホーム表示を実行する。[成功した実行記録](https://github.com/higakota/nurse-scheduler-demo/actions/runs/39758385684)と[最新の実行一覧](https://github.com/higakota/nurse-scheduler-demo/actions/workflows/tests.yml)を公開している。


## Smart App Controlへの対応（2026-11-15）

実用側での起動ブロックを調査し、公式Pythonと純粋PythonのアプリをPC内で動かす配布方式を追加した。
公開版はWindows / Python 3.13で569件、実用側は通常版の公式Python 3.14.10と同梱依存で541件のテストに合格している。
Python関連39ファイルの署名確認、Tcl/Tkを使わない管理画面、旧版DBの上書き防止を含む。
実用側の架空データでは、ブラウザで初回設定・移行・勤務表更新・保存・Excel読取・PDF印刷・再起動を確認した。
使用者のWindows 11 PCでSmart App Controlを有効にしたまま動くかは未確認である。
[調査と検証範囲](smart-app-control.md)／[配布のテスト](../tests/test_python_distribution.py)／[管理画面のテスト](../tests/test_python_manager.py)

## 2026-12-20の追加確認

大ベテランの優先配置、お昼の会、全日休みとの重複警告、旧DB・旧バックアップとの互換性を追加し、公開サンプルで569件の自動テストが通りました。
実用側でも557件の自動テストを実行しました。配布ZIPを展開した別環境では、架空データで初回設定、旧データの移行、スタッフ設定、昼会表示、勤務表作成・保存、印刷、バックアップ、再起動後の保持をブラウザから確認しています。
使用者のWindows 11 PCでの今回の更新とSmart App Controlの判定は未確認です。開発PCの確認と区別しています。
