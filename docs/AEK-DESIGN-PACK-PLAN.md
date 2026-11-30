# Kế hoạch mở rộng gói thiết kế: Function Design, Detail Design, bảng quyết định, sơ đồ robustness và sinh kiểm thử

**Trạng thái đề xuất** · 30/11/2026 · Mã AEK được đối chiếu tại `28ca24b` (M1 đã merge) · Bổ sung cho [`AEK-BASE-REFACTOR-PLAN.md`](AEK-BASE-REFACTOR-PLAN.md) · Dự án pilot: **Kiokoto**

Ba workflow dựng sẵn (`feature`, `bugfix`, `reverse-engineering`) chỉ phủ phía sửa code. Kế hoạch này mở rộng phía thiết kế theo đúng cách gói thiết kế (pilot **Kiokoto**) thực hiện Basic Design: cùng manifest, cùng engine chạy bước ở M2, cùng state `.aek/runs/<id>/`, cùng resume theo hash nội dung và cùng nguồn phê duyệt đã xác thực. Không có hệ thống song song và không tách nhánh kiến trúc.

Năm quyết định phạm vi:

1. **Function Design (機能設計) và Detail Design (詳細設計) là workflow** của gói thiết kế. Chúng nối tiếp workflow Basic Design và tiêu thụ model BD đã được duyệt.
2. **Bảng quyết định (デシジョンテーブル) và sơ đồ robustness (ロバストネス図) là loại artifact, không phải workflow.** Mỗi loại có schema model, validator và renderer riêng. Chúng được tạo bên trong bước của workflow BD/FD/DD, giống cách người làm SI Nhật lập chúng trong lúc viết tài liệu thiết kế.
3. **Thiết kế kiểm thử thuộc gói thiết kế, code kiểm thử thuộc gói engineering.** Hai bên nối với nhau qua một artifact bàn giao có hash. Ca kiểm thử được sinh máy móc từ bảng quyết định đã validate và từ các luồng use case.
4. **Cặp chữ V quyết định cấp kiểm thử.** Artifact ở BD/FD sinh ca cho kiểm thử tích hợp (結合テスト, `IT`). Artifact ở DD sinh ca cho kiểm thử đơn vị (単体テスト, `UT`). Kiểm thử tổng thể (総合テスト) chưa nằm trong phạm vi.
5. **M3 giữ nguyên phạm vi một màn hình/chức năng BD của Kiokoto.** M3 chỉ thêm bảng quyết định và sinh ca IT cho màn hình pilot của Kiokoto. FD, robustness, DD và code kiểm thử được làm từng đợt trong M4.

## 1. Căn cứ: quy trình SI Nhật và vị trí của từng artifact

### 1.1 Cơ sở nghiên cứu

Phiên lập kế hoạch có tra cứu web. Bảng dưới phân biệt điều đã thấy trong nguồn với điều lấy từ thực hành phổ biến. Mục được đánh dấu **[TH]** là thực hành đã biết nhưng chưa có nguồn đọc được trong phiên này, cần đối chiếu với nhu cầu thực tế của dự án pilot (Kiokoto) ở M0/M3.

| Chủ đề | Điều đã xác nhận qua nguồn | Nguồn |
| --- | --- | --- |
| Khung quy trình | 共通フレーム2013 (IPA, 03/2013, dựa trên JIS X 0160:2012) tách quy trình hệ thống và phần mềm: システム要件定義 → システム方式設計 → ソフトウェア要件定義 → ソフトウェア方式設計 → ソフトウェア詳細設計 → ... → ソフトウェア結合 → ソフトウェア適格性確認テスト → システム結合 → システム適格性確認テスト. IPA ghi rõ khung này **không quy định** cách ghép quy trình với tên công đoạn của từng công ty. | [IPA SEC 共通フレーム2013](https://www.ipa.go.jp/publish/secbooks20130304.html), [IPA PDF](https://www.ipa.go.jp/files/000062659.pdf) |
| Ghép tên công đoạn | Hướng dẫn của 特許庁 ghép ソフトウェア方式設計 với công đoạn 詳細設計 và システム適格性確認テスト với 総合テスト. Mỗi tổ chức tự định nghĩa cách ghép. | [JPO ガイドライン](https://www.jpo.go.jp/system/laws/sesaku/gyomu/document/system_kouchiku_17/all.pdf) |
| BD/DD và phê duyệt | 基本設計 ≈ 外部設計 (phần người dùng nhìn thấy: màn hình, báo cáo, liên kết), 詳細設計 ≈ 内部設計. Người đọc BD gồm cả bên đặt hàng. Bên đặt hàng review và **phê duyệt** tài liệu ngoài rồi mới chuyển sang thiết kế trong. Phạm vi BD/DD khác nhau giữa các công ty. | [issoh 外部設計](https://www.issoh.co.jp/column/details/13134/), [issoh V字](https://www.issoh.co.jp/md/column/2828) |
| Chỉ số review | IPA dùng mật độ chỉ ra lỗi (指摘密度 = số chỉ ra / quy mô) và hiệu suất chỉ ra (指摘件数 / công review) làm chỉ số chất lượng ở công đoạn thiết kế. Sai lệch giữa các tài liệu thiết kế, ví dụ thiết kế màn hình với thiết kế DB, là lỗi phổ biến mà review tay khó bắt hết. | [IPA](https://www.ipa.go.jp/files/000005143.pdf), [IPSJ](https://ipsj.ixsq.nii.ac.jp/record/102257/files/IPSJ-DP05032013.pdf) |
| Truy vết | Truy vết là khả năng tham chiếu chéo giữa đặc tả, thiết kế, hồ sơ kiểm thử và mã nguồn. Đối ứng giữa 機能方式設計書 và 詳細設計書 do người phụ trách lập và được review. | [JAXA](https://repository.exst.jaxa.jp/dspace/bitstream/a-is/20605/1/62374000.pdf), [IPSJ SE](https://ipsj.ixsq.nii.ac.jp/record/86211/files/IPSJ-SE12178022.pdf) |
| Bảng quyết định | Được chuẩn hóa là 決定表 trong JIS X 0125:1986. Bảng được lập bằng cách tách điều kiện và hành động từ đặc tả rồi liệt kê các tổ hợp. n điều kiện nhị phân cho 2^n quy tắc. Bảng dùng được cả ở công đoạn trên để sắp xếp đặc tả lẫn khi thiết kế kiểm thử. Công cụ thương mại kiểm tra quy tắc trùng và xung đột. | [SHIFT ASIA](https://shiftasia.com/ja/column/%E3%83%87%E3%82%B7%E3%82%B8%E3%83%A7%E3%83%B3%E3%83%86%E3%83%BC%E3%83%96%E3%83%AB%EF%BC%88%E6%B1%BA%E5%AE%9A%E8%A1%A8%EF%BC%89%E3%81%A8%E3%81%AF/), [gihyo 上流工程で効く](https://gihyo.jp/dev/serial/01/test_up/0005), [Red Hat DT 検証](https://docs.redhat.com/ja/documentation/red_hat_decision_manager/7.12/html/developing_decision_services_in_red_hat_decision_manager/guided-decision-tables-validation-con) |
| Sơ đồ robustness | ICONIX (Rosenberg) chuyển văn bản use case thành code qua 4 loại sơ đồ. Phân tích robustness lấp khoảng trống giữa phân tích và thiết kế. Bốn luật nối: actor ↔ boundary; boundary ↔ actor/control; entity ↔ control; control ↔ boundary/entity/control, không nối actor. | [ICONIX](https://en.wikipedia.org/wiki/ICONIX), [MagicDraw](https://docs.nomagic.com/x/VQcmC), [Oracle](https://docs.oracle.com/cd/E13214_01/wli/docs102/bestpract/requirementsappendix.html), [HMC](https://www.cs.hmc.edu/courses/2008/spring/cs121/03robustness.pdf) |
| Robustness tại Nhật | Người làm vẽ lại từng câu của use case thành sơ đồ, sửa câu chỗ không vẽ được và kiểm tra thiếu sót hay mâu thuẫn với domain model. Sơ đồ dùng ở phân tích yêu cầu và thiết kế sơ bộ. Có ý kiến cho rằng đây là kỹ thuật mang tính giáo dục và không nên đưa thẳng vào thiết kế chi tiết. Không có khảo sát về tỷ lệ áp dụng. Tài liệu gốc tiếng Nhật: 『ユースケース駆動開発実践ガイド』 (翔泳社, 2007). | [Zenn](https://zenn.dev/hk_risefield/articles/4dfe14115ec2c6), [issoh](https://www.issoh.co.jp/md/tech/4274), [@IT 2008](https://atmarkit.itmedia.co.jp/ait/articles/0811/26/news134_3.html), [@IT BBS](https://atmarkit.itmedia.co.jp/bbs/phpBB/viewtopic.php?forum=25&topic=12506) |

Các điểm **[TH]** dùng trong kế hoạch: tên bốn phần của 決定表 (条件記述部 / 条件指定部 / 動作記述部 / 動作指定部), ký hiệu `Y/N/-` và `X`, cách ghi giới hạn hoặc mở rộng, quy tắc ELSE. Ngoài ra còn: trang bìa có ô 作成 / 確認 / 承認, 改訂履歴, phiếu review (レビュー記録票 / 指摘管理表), họp phán định kết thúc công đoạn (工程完了判定), cột của bản đặc tả và bản kết quả kiểm thử (テスト仕様書 / 成績書), độ phủ C0/C1 ở UT, mật độ kiểm thử (テスト密度) và quy trình 設計変更 / 変更管理票. Cách dự án pilot gọi tên và chia các công đoạn này là giả định, cần xác minh ở M0.

### 1.2 Bảng công đoạn → artifact → vị trí trong gói

Mọi quyết định workflow và artifact ở các phần sau đều tham chiếu mã dòng `P1`–`P7` của bảng này.

| Mã | Công đoạn (V-model) | Artifact chính (成果物) | Review / phê duyệt | Cặp kiểm thử | Vị trí trong AEK |
| --- | --- | --- | --- | --- | --- |
| P1 | 要件定義 | 要件定義書, 業務フロー, 機能一覧 bản đầu, yêu cầu phi chức năng | Bên đặt hàng phê duyệt | 総合テスト / 受入 | **Ngoài phạm vi.** Là đầu vào của hồ sơ màn hình (dossier intake). |
| P2 | 基本設計 (外部設計) | 画面設計書, 画面遷移図, 帳票 / IF 設計, DB 論理設計, メッセージ一覧, 機能一覧, 結合テスト計画 | Review nội bộ, sau đó bên đặt hàng phê duyệt | 結合テスト (một phần 総合) | Workflow `design:basic-design` (M3). Bảng quyết định cấp màn hình (kiểm tra nhập, điều khiển hiển thị) được lập trong bước model của BD. |
| P3 | 機能設計 (ở nhiều công ty là một phần của 基本設計) | 機能仕様書 / 処理概要, ユースケース記述, bảng quyết định cho quy tắc nghiệp vụ, 結合テスト仕様書 | Như P2, có bên đặt hàng (nội dung là hành vi bên ngoài) | 結合テスト | Workflow `design:function-design` (M4a). Bảng quyết định và thiết kế ca `IT` là artifact của workflow này. |
| P3′ | Phân tích robustness (cuối P3, trước P4) | ロバストネス図 cho từng use case | **Chỉ review nội bộ**. Đây là artifact phân tích, thường không giao bên đặt hàng **[TH]** | Gián tiếp: các luồng use case sinh ca kịch bản `IT` | Bước tùy chọn trong `design:function-design`, gate đầu vào của DD (M4a). |
| P4 | 詳細設計 (内部設計) | 詳細設計書 (cấu trúc module/class, xử lý chi tiết, シーケンス図, DB vật lý, SQL, ngoại lệ), bảng quyết định cấp module, 単体テスト仕様書 | Review nội bộ, trưởng nhóm hoặc PM phê duyệt | 単体テスト | Workflow `design:detail-design` (M4b). |
| P5 | 製造 | Mã nguồn | Review code | — | Gói engineering (`feature`, v1). Không đổi. |
| P6 | 単体テスト / 結合テスト | Code kiểm thử, 成績書, độ phủ | Phán định kết thúc công đoạn | — | Workflow `engineering:test-from-design` (M4c) chạy qua các gate verify hiện có. |
| P7 | 総合テスト | 総合テスト仕様書 / 成績書 | Bên đặt hàng | — | **Chờ.** Cần căn cứ từ P1. |

Hệ quả thiết kế rút ra từ bảng:

- Phê duyệt của P2 và P3 gắn với **người duyệt phía đặt hàng hoặc người được dự án ủy quyền**. Phê duyệt của P3′ và P4 là phê duyệt nội bộ. Hai vai trò này được khai báo riêng trong gói (§2.4).
- Bảng quyết định có trường `level`. Bảng lập ở P2/P3 sinh ca `IT`, bảng lập ở P4 sinh ca `UT`. Đây là cách cặp chữ V đi vào dữ liệu thay vì nằm trong tài liệu hướng dẫn.
- DD không được tự thêm hành vi bên ngoài. Khi DD phát hiện thiếu sót của FD, DD sinh yêu cầu 設計変更 để quay lại workflow FD. Cách này khớp quy tắc bên ngoài được duyệt trước rồi mới thiết kế bên trong.

## 2. Phạm vi: mỗi hạng mục là gì trong hệ thống

| Hạng mục | Dạng trong AEK | Gói sở hữu | Primitive Base dùng lại (`28ca24b`) | Hợp đồng M2 dùng lại | Căn cứ |
| --- | --- | --- | --- | --- | --- |
| Function Design | Workflow `design:function-design`, model `function-design.json`, renderer FD, role `fd-designer` cùng skill đọc nguồn | Gói thiết kế | `core/io` (ghi nguyên tử, kiểm tra chứa đường dẫn), `core/schemas` (validate), `core/state` (`sha256_*`, `diff_fingerprints`, `invalidate_stale_phases` với `fingerprint_fn`), `quality/runner`, `quality/gates.aggregate_overall_status` | Manifest, cả ba loại bước, `.aek/runs/<id>/`, resume theo hash, tham chiếu artifact liên run | P3 |
| Detail Design | Workflow `design:detail-design`, model `detail-design.json`, renderer DD, role `dd-designer` | Gói thiết kế | Như trên | Như trên, thêm artifact `change-request` quay về FD | P4 |
| Bảng quyết định | **Loại artifact**: schema `decision-table`, validator, renderer (Excel/HTML/MD) và bộ sinh ca. Được gọi từ bước của BD/FD/DD | Gói thiết kế ở M3–M4. Chuyển vào thư viện dùng chung khi gói thứ hai dùng (§8, D1) | `core/schemas`, `core/io`, `quality/runner` (tool chạy như bước xác định) | Bước xác định (validate, sinh ca), bước agent (soạn bảng) | P2, P3, P4 |
| Sơ đồ robustness | **Loại artifact**: schema `robustness`, validator luật ICONIX, renderer (PlantUML/SVG, ảnh nhúng Excel) | Gói thiết kế (như trên) | Như trên | Như trên | P3′ |
| Thiết kế kiểm thử | **Loại artifact**: schema `test-design` cấp `IT`/`UT`, renderer テスト仕様書, kiểm tra truy vết | Gói thiết kế | Như trên, cộng `gates.aggregate_overall_status` cho readiness | Bước xác định và bước người duyệt | P2–P4 cặp với P6 |
| Code kiểm thử | Workflow `engineering:test-from-design`, skill `aek-test-from-design`, tool `trace-check` | Engineering (đi kèm) | `quality/runner`, `quality/gates` (cache theo `inputs_fingerprint`), `packs/engineering/gates.compute_check_fingerprint` | Workflow engineering chạy qua cùng engine M2. Đây cũng là bằng chứng của M2: hai gói dùng chung cơ chế | P6 |

### 2.1 Bố cục gói thiết kế (phác thảo, theo schema manifest chốt ở M2)

```text
design-pack/                     # đặt cùng tài liệu dự án pilot (Kiokoto), không nằm trong repo AEK
  pack.yaml                      # id: design, version, aek_compat, workflows, roles, skills, schemas, tools
  schemas/                       # design (BD, M3), decision-table, test-design, function-design,
                                 # robustness, detail-design, review-record, change-request, approval-ref
  tools/                         # dt_validate, dt_testgen, rb_validate, ref_check, trace_check, render_*
  workflows/                     # basic-design.yaml, function-design.yaml, detail-design.yaml
  roles/  skills/  templates/    # template Excel/HTML của gói; skill đọc nguồn nghiệp vụ
```

Module `dt_*`, `rb_*` và `trace_check` **không phụ thuộc vào dự án pilot (Kiokoto)**. Chúng chỉ nhận JSON và trả kết quả. Nhờ vậy, khi đưa vào thư viện dùng chung chỉ cần chuyển file, không phải viết lại.

### 2.2 Yêu cầu M2 phát sinh từ kế hoạch này

M2 cần những năng lực dưới đây để không phải vá thêm cho FD/DD sau này. Đây là hợp đồng cần thêm vào M2, chưa có ở `28ca24b`:

1. **Schema do gói khai báo.** `core/schemas.load_schema` hiện chỉ đọc `aek.assets/schemas`. Registry cần nạp schema từ thư mục gói, có namespace (`design:decision-table`) và kiểm tra chứa đường dẫn.
2. **Fingerprint theo phép chiếu.** Một input có thể khai báo `select:` (danh sách ID mục). Base băm JSON chuẩn hóa của đúng các mục đó (khóa sắp xếp, UTF-8, không khoảng trắng), không băm cả file. `invalidate_stale_phases` đã nhận `fingerprint_fn` nên phần mở rộng nằm ở bộ tính fingerprint, không đổi cơ chế.
3. **Tham chiếu artifact liên run.** Input dạng `{run, artifact, sha256, approval_ref}`. Base từ chối khi hash hoặc phê duyệt không còn khớp.
4. **Verifier phê duyệt cắm được.** Bước người duyệt gọi verifier do gói khai báo. Verifier kiểm tra danh tính người duyệt theo nguồn của dự án và bind với hash bộ artifact. `aek approve` qua TTY ở v1 không đủ cho bước này, đúng như §2 của kế hoạch refactor.

### 2.3 Ba loại bước

| Loại | Ví dụ trong kế hoạch | Ai ghi kết quả | Dừng khi |
| --- | --- | --- | --- |
| Xác định (`tool`) | validate schema, tham chiếu, bảng quyết định, robustness; sinh ca; render; truy vết; readiness | Tool của gói qua `quality/runner` | exit ≠ 0, hoặc báo cáo có `ERROR` |
| Agent (`agent`) | soạn FD, soạn bảng, vẽ robustness, soạn DD, review trước, viết thân test | Agent trong phiên Claude Code của người dùng | artifact trả về không qua schema, hoặc còn `UNKNOWN` cần quyết định |
| Người duyệt (`human`) | giải quyết `UNKNOWN`, chấp nhận ca loại trừ, phê duyệt baseline | Nguồn phê duyệt đã xác thực | chưa có quyết định hợp lệ cho đúng hash |

### 2.4 Review và phê duyệt (theo P2–P4)

- **Review nội bộ** (セルフ → ピア → リーダー, **[TH]**) được ghi bằng artifact `review-record.json` theo dạng 指摘管理表: `{id, target_ref, category, severity, finding, response, status, reviewer, closed_by}`. Agent có thể ghi chỉ ra của bước review trước. Mọi chỉ ra có `severity ≥ major` phải ở trạng thái `closed` thì readiness mới đạt. Review nội bộ là bằng chứng, **không** phải phê duyệt.
- **Phê duyệt** (承認) là bước `human`. Gói khai báo vai trò cho từng workflow: `bd_fd_approver` (phía đặt hàng hoặc người được ủy quyền, P2/P3) và `dd_approver` (nội bộ, P3′/P4). Bản ghi phê duyệt gồm `{role, approver_identity, verified_by: <verifier>, artifact_set_sha256, decided_at, decision}`. Kết quả do agent ghi, `recorded_via: non-interactive` và phiên TTY đơn thuần đều cho `NOT_RUN`. Nguồn xác thực cụ thể (commit hoặc tag có chữ ký, hoặc hệ thống phê duyệt sẵn có của dự án pilot nếu có) chốt ở M0 (§8, D7).
- **Chỉ số** 指摘密度 (số chỉ ra / số trang hoặc số mục model) và mật độ kiểm thử (số ca / số quy tắc hoặc số mục) được tính và ghi vào evidence. Bản đầu **không** dùng chỉ số làm gate (§8, D8).

## 3. Chuỗi workflow và quy tắc vô hiệu hóa

### 3.1 Chuỗi BD → FD → robustness → DD → thiết kế kiểm thử → code kiểm thử

```mermaid
flowchart LR
    BD["design:basic-design<br/>design.json (đã duyệt)"]
    FD["design:function-design<br/>function-design.json"]
    DT["decision-table/*.json"]
    RB["robustness/*.json"]
    TDI["test-design (IT)"]
    DD["design:detail-design<br/>detail-design.json"]
    TDU["test-design (UT)"]
    HO["test-handoff.json"]
    TC["engineering:test-from-design<br/>code kiểm thử + evidence"]
    CR["change-request"]
    BD --> FD
    FD --> DT
    FD --> RB
    DT --> TDI
    RB --> TDI
    FD -- "baseline FD đã duyệt" --> DD
    RB --> DD
    DD --> TDU
    TDI --> HO
    TDU --> HO
    HO --> TC
    DD -. "thiếu sót FD" .-> CR
    CR -. "mở lại" .-> FD
```

Mỗi run xử lý **một chức năng** (機能ID), giống M3 xử lý một màn hình. Run sau chỉ nhận baseline **đã duyệt** của run trước, qua tham chiếu liên run (§2.2, mục 3).

### 3.2 Workflow `design:function-design` (P3, P3′)

| # | Bước | Loại | Input khai báo | Output | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| F1 | Nhận phạm vi chức năng | tool | `bd:design.json` (tham chiếu liên run, có `approval_ref`), `function_id`, nguồn bổ sung | `fd-scope.json`: tập ID mục BD được tham chiếu (màn hình, mục, message, entity, role) | Chặn khi baseline BD chưa duyệt hoặc hash lệch. |
| F2 | Soạn model FD | agent (`fd-designer`) | `fd-scope.json`, phép chiếu BD theo `select:`, nguồn | `function-design.json`: 処理概要 theo bước, I/O ánh xạ sang mục BD, quy tắc nghiệp vụ, 入力チェック, ngoại lệ/message, ユースケース記述 (luồng chính và luồng thay thế), danh sách điểm cần bảng quyết định | Mọi mục có `FACT / INFERENCE / UNKNOWN` và `sources[]` giống `design.json`. |
| F3 | Validate FD | tool | `function-design.json` | `fd-validation.json` | Kiểm schema; tham chiếu BD phải tồn tại trong phép chiếu; điểm nào có ≥2 điều kiện tương tác thì phải có bảng hoặc lý do miễn. |
| F4 | Soạn bảng quyết định | agent | các điểm đánh dấu ở F2 | `decision-table/DT-*.json` (`level: FD`) | §4. |
| F5 | Validate bảng quyết định | tool | `DT-*.json`, `function-design.json` | `dt-validation.json` | `ERROR` → quay lại F4 trong cùng run. |
| F6 | Phân tích robustness *(bật theo cấu hình gói)* | agent | luồng use case trong FD, phép chiếu BD | `robustness/RB-*.json` | §5. Agent được sửa câu use case trong FD khi không vẽ được. Khi đó F3 chạy lại. |
| F7 | Validate robustness | tool | `RB-*.json`, FD, phép chiếu BD | `rb-validation.json` | Boundary hoặc entity **mới**, chưa có trong BD → `UNKNOWN` cần quyết định ở F8. |
| F8 | Giải quyết điểm chưa rõ | human (người phụ trách) | mọi `UNKNOWN`, đề xuất thay đổi BD | `decisions/*.json` | Nếu cần sửa BD → tạo `change-request` cho run BD. FD dừng đến khi baseline BD mới được duyệt. |
| F9 | Sinh thiết kế kiểm thử IT | tool | `DT-*` hợp lệ, luồng use case, `RB-*` | `test-design/TD-<func>-IT.json` | §4.4, §6. Ca do agent bổ sung (quan điểm kiểm thử không suy được máy móc) mang `origin: agent`, bắt buộc review. |
| F10 | Render | tool | model + template | 機能仕様書 (HTML/MD và tệp Excel sinh trực tiếp, không dùng COM/Excel desktop), sheet bảng quyết định, ảnh robustness, 結合テスト仕様書 | Tạo tệp Excel trực tiếp (không cần Excel desktop). **Print QA trên Windows/Excel desktop: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.** |
| F11 | Review | agent (review trước) + tool (nhất quán model ↔ output, truy vết) | toàn bộ output | `review-record.json`, `fd-readiness.json` | Readiness đạt khi không còn `ERROR`, `UNKNOWN` hay chỉ ra major đang mở. |
| F12 | Phê duyệt FD | human (`bd_fd_approver`, đã xác thực) | `artifact_set_sha256` của F2–F10 | `approval.json` | Phê duyệt robustness dùng `dd_approver` (nội bộ) và có thể tách thành F12b. |
| F13 | Bàn giao baseline | tool | output + phê duyệt | thư mục baseline FD + manifest hash | Dựng trong thư mục riêng, kiểm lại hash ngay trước khi công bố, như §3 của kế hoạch refactor. |

### 3.3 Workflow `design:detail-design` (P4)

| # | Bước | Loại | Input khai báo | Output | Ghi chú |
| --- | --- | --- | --- | --- | --- |
| D1 | Nhận baseline | tool | baseline FD + RB (liên run, đã duyệt), DB logic của BD (phép chiếu) | `dd-scope.json` | Chặn khi robustness được bật cho chức năng nhưng chưa duyệt. |
| D2 | Soạn model DD | agent (`dd-designer`) | `dd-scope.json`, tùy chọn tham chiếu mã hiện hành | `detail-design.json`: `modules[]`, `classes[].methods[]` (chữ ký, bước xử lý, ngoại lệ), `realizes: [control_id]`, `accesses: [entity_id → bảng vật lý]`, SQL và cách truy cập dữ liệu, `sequences[]` theo luồng use case | Mỗi control trong RB phải được hiện thực bởi ≥1 method hoặc được gộp kèm lý do. |
| D3 | Bảng quyết định cấp module | agent → tool | nhánh phức tạp trong method | `DT-*.json` (`level: DD`) + validation | Cùng validator với F5. |
| D4 | Kiểm tra nhất quán | tool | DD, FD, RB, BD | `dd-validation.json` | Mọi chức năng FD có module; mọi control có method; mọi entity có bảng vật lý; message ID có trong メッセージ一覧. **DD tự thêm boundary hoặc hành vi ngoài → `ERROR`** và sinh `change-request` cho FD. |
| D5 | Giải quyết điểm chưa rõ | human | `UNKNOWN`, `change-request` | quyết định | Yêu cầu 設計変更 đã chấp nhận làm baseline FD hết hiệu lực. DD dừng đến khi FD mới được duyệt. |
| D6 | Sinh thiết kế kiểm thử UT | tool | `DT-*` cấp DD, method và ngoại lệ | `test-design/TD-<func>-UT.json` | Mỗi method có ≥1 ca hoặc được miễn kèm lý do. Mục tiêu độ phủ C0/C1 là thuộc tính của ca, phép đo diễn ra ở P6. |
| D7 | Render | tool | model + template | 詳細設計書, シーケンス図 (khung sinh từ RB + DD), 単体テスト仕様書 | |
| D8 | Review | agent + tool | output | `review-record.json`, `dd-readiness.json` | |
| D9 | Phê duyệt DD | human (`dd_approver`, đã xác thực) | `artifact_set_sha256` | `approval.json` | |
| D10 | Bàn giao + `test-handoff.json` | tool | baseline FD/DD, TD IT/UT | baseline DD, `test-handoff.json` | §6. |

### 3.4 Quy tắc vô hiệu hóa

Mỗi bước lưu `inputs_fingerprint` theo khóa input khai báo, giống `state.json` v1. Khóa của mục mô hình dùng phép chiếu `select:` nên thay đổi ở mục BD không liên quan không làm FD chạy lại. Đây là nguyên tắc "thay đổi nhỏ thì đường chạy ngắn" của BRIEF.

| Thay đổi | Bước chạy lại | Được dùng lại | Phê duyệt |
| --- | --- | --- | --- |
| Mục BD **không** có trong `fd-scope` | Không | Tất cả | Giữ |
| Mục BD có trong `fd-scope` (vd. độ dài mục nhập) | F1 → F3 trở đi. F4/F6 chỉ chạy nếu bảng hoặc sơ đồ tham chiếu đúng mục đó | Bảng, sơ đồ không tham chiếu mục | FD mất hiệu lực, DD hạ nguồn mất hiệu lực theo |
| Hành động của một quy tắc trong `DT-x` | F5, F9 (chỉ ca của `DT-x`), F10, F11 | Bảng khác, robustness | FD mất hiệu lực. `test-handoff` mới. Test code mang ID của ca đổi bị đánh dấu `stale` |
| Thêm quy tắc mới vào `DT-x` | Như trên. ID của ca cũ **giữ nguyên**, chỉ thêm ca | — | Như trên |
| Câu use case hoặc link robustness | F7, F9 (ca kịch bản của luồng đó), F10, F11. Ở DD: D1, D4 trở đi | Bảng quyết định | FD (P3′) và DD mất hiệu lực |
| Template Excel hoặc HTML | Chỉ F10/D7 render và F11/D8 phần nhất quán, sau đó bàn giao | Mọi model, validation, thiết kế kiểm thử | Mất hiệu lực vì phê duyệt bind `artifact_set_sha256` gồm cả output render (giống §5 kế hoạch refactor). Có thể giảm nhẹ ở §8, D9 |
| Phiên bản tool `dt_testgen` | F9/D6 và hạ nguồn. Nếu ca sinh ra giống byte cũ thì dừng lan truyền | — | Không mất hiệu lực nếu output không đổi |
| `change-request` được chấp nhận | Run FD mới từ F2. DD chờ | — | Baseline FD cũ hết hiệu lực |
| File code kiểm thử | Chỉ gate verify của gói engineering | Toàn bộ phía thiết kế | Không ảnh hưởng |

Quy tắc dừng lan truyền: nếu bước chạy lại mà output có hash giống output đã ghi, các bước hạ nguồn giữ trạng thái đạt. Base chỉ so `diff_fingerprints` ở bước kế tiếp, nên không cần thêm logic mới.

## 4. Bảng quyết định (デシジョンテーブル)

### 4.1 Model

Mỗi bảng là một file JSON, nằm cạnh model thiết kế chủ (`owner_ref`). Model chủ chỉ giữ tham chiếu `dt_ref`, không nhúng bảng.

```json
{
  "schema_version": "1.0",
  "kind": "decision_table",
  "id": "DT-F012-01",
  "title": "料金区分判定",
  "level": "FD",
  "owner_ref": {"artifact": "function-design", "item_id": "F012.P03"},
  "entry_type": "mixed",
  "hit_policy": "unique",
  "conditions": [
    {"id": "C1", "label": "会員である", "type": "bool",
     "domain": {"values": ["Y", "N"]},
     "input_ref": {"artifact": "bd", "item_id": "SCR010.ITEM05"},
     "status": "FACT", "sources": [{"doc": "要件定義書 v1.2", "loc": "3.4"}]},
    {"id": "C2", "label": "年齢", "type": "range", "unit": "歳", "step": 1,
     "domain": {
       "partitions": [
         {"id": "P1", "label": "12歳以下", "min": 0, "max": 12},
         {"id": "P2", "label": "13〜64歳", "min": 13, "max": 64},
         {"id": "P3", "label": "65歳以上", "min": 65, "max": 150}],
       "invalid": [{"id": "PX", "label": "範囲外", "below": 0, "above": 150}]},
     "status": "FACT", "sources": [{"doc": "料金規程", "loc": "第2条"}]},
    {"id": "C3", "label": "区分コード", "type": "enum",
     "domain": {"values": ["01", "02", "09"]}, "status": "INFERENCE", "sources": []}
  ],
  "actions": [
    {"id": "A1", "label": "子供料金を適用", "effect_ref": {"artifact": "function-design", "item_id": "F012.R01"}},
    {"id": "A9", "label": "エラーメッセージを表示", "message_ref": "MSG-E-0031"}
  ],
  "rules": [
    {"id": "R1", "when": {"C1": "Y", "C2": "P1", "C3": "-"}, "then": ["A1"], "status": "FACT", "sources": []}
  ],
  "else_rule": null,
  "infeasible": [
    {"id": "X1", "when": {"C1": "N", "C3": "09"}, "reason": "非会員に区分09は発番されない",
     "status": "FACT", "sources": [{"doc": "コード定義書", "loc": "区分コード"}]}
  ]
}
```

Ví dụ đã rút gọn (chỉ giữ R1, các quy tắc R2… cùng dạng). Quy ước:

- `when` phải liệt kê **mọi** điều kiện. `"-"` nghĩa là không quan tâm, `null` không hợp lệ. Hiển thị theo JIS: `Y/N/-` cho điều kiện bool, giá trị hoặc nhãn phân vùng cho điều kiện mở rộng, `X` cho hành động.
- `type`: `bool | enum | range`. `range` bắt buộc có `partitions` phủ liền mạch miền hợp lệ (không hở, không chồng) và `step` để xác định biên.
- `hit_policy`: `unique` (mặc định, mỗi tổ hợp khớp đúng một quy tắc) hoặc `first` (quy tắc đầu tiên khớp thắng). `first` chỉ cho phép khi đặc tả gốc mô tả theo thứ tự ưu tiên.
- `else_rule` chỉ cho phép khi được bật rõ ràng. Mỗi tổ hợp rơi vào ELSE vẫn được liệt kê trong báo cáo validation để người review thấy.

### 4.2 Luật validate xác định

Mỗi phát hiện có `code`, `severity` (`ERROR` chặn, `WARN` ghi nhận) và tổ hợp cụ thể.

| Code | Luật | Mức |
| --- | --- | --- |
| DT-S1 | Schema, ID duy nhất, `when` đủ mọi điều kiện, giá trị thuộc miền | ERROR |
| DT-S2 | Phân vùng `range` liền mạch, không chồng; `step > 0` | ERROR |
| DT-S3 | Mỗi quy tắc có ≥1 hành động (hoặc hành động `A0: 処理なし` khai báo rõ) | ERROR |
| DT-C1 | **Đầy đủ**: mọi tổ hợp trong tích Descartes các miền (phân vùng hợp lệ cho `range`) khớp ≥1 quy tắc, nằm trong `infeasible`, hoặc rơi vào `else_rule` đã bật. Báo từng tổ hợp thiếu. Bảng giới hạn không có ELSE, `infeasible` hay quy tắc chồng nhau có thêm kiểm tra phụ Σ 2^(số `-`) = 2^n | ERROR |
| DT-C2 | **Mâu thuẫn**: hai quy tắc khớp cùng một tổ hợp với tập hành động khác nhau (`hit_policy: unique`) | ERROR |
| DT-C3 | **Dư thừa**: hai quy tắc chồng nhau với cùng hành động | WARN |
| DT-C4 | **Không thể đạt**: quy tắc mà mọi tổ hợp khớp đều đã thuộc quy tắc đứng trước (`first`), hoặc đều thuộc `infeasible` | ERROR |
| DT-C5 | Tổ hợp `infeasible` cũng khớp một quy tắc | ERROR |
| DT-C6 | Điều kiện không ảnh hưởng kết quả (mọi cặp quy tắc chỉ khác ở điều kiện đó đều cho cùng hành động). Đề xuất gộp | WARN |
| DT-C7 | Hành động không quy tắc nào dùng | WARN |
| DT-T1 | `input_ref`, `effect_ref`, `message_ref` phải tồn tại trong phép chiếu model | ERROR |
| DT-T2 | Có điều kiện, quy tắc hoặc `infeasible` đang `UNKNOWN` → bước `human` | chặn readiness |
| DT-T3 | `infeasible` thiếu `reason` hoặc `sources` | ERROR |
| DT-K1 | Số tổ hợp > ngưỡng (mặc định 128, tức 7 điều kiện nhị phân). Đề xuất tách bảng **[TH]** | WARN |

Thuật toán: liệt kê tích Descartes khi số tổ hợp ≤ ngưỡng cứng (mặc định 4096). Trên ngưỡng thì từ chối với `DT-K2 ERROR` và yêu cầu tách bảng. Không dùng solver, nên kết quả tái lập được và dễ giải thích.

### 4.3 Render

- **Excel**: lưới bốn vùng theo JIS (条件記述部 trên trái, 条件指定部 trên phải, 動作記述部 dưới trái, 動作指定部 dưới phải), hàng tiêu đề là ID quy tắc, cột cuối ghi nguồn và trạng thái. Sinh tệp Excel trực tiếp (không dùng Excel desktop/COM), đặt thành sheet trong workbook 機能仕様書 / 詳細設計書 hoặc thành khối trong sheet chức năng, theo template của gói thiết kế (§8, D2). *(Print QA trên Windows/Excel desktop: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)*
- **HTML/Markdown**: cùng lưới, có liên kết đến mục trong model chủ. `INFERENCE` và `UNKNOWN` được tô khác để người review thấy ngay.
- Renderer chỉ đọc model đã validate. Model có `ERROR` thì không render được bản bàn giao (chỉ render được bản nháp có watermark).

### 4.4 Sinh ca kiểm thử máy móc

Đầu vào là một bảng đã hết `ERROR`. Bản thân bảng là oracle: kết quả mong đợi của mọi ca được tính bằng cách **đánh giá lại bảng** với giá trị đầu vào của ca, không lấy từ agent.

| Bước | Quy tắc sinh | ID ca (ổn định) |
| --- | --- | --- |
| G1 Quy tắc | Mỗi quy tắc cho một ca đại diện. Điều kiện `-` lấy giá trị đại diện: giá trị đầu tiên của miền, hoặc phân vùng có `representative: true`. Tùy chọn `dont_care: all` mở rộng mọi tổ hợp | `TC-<DT>-<R>` / `TC-<DT>-<R>-<khóa tổ hợp>` |
| G2 Phân lớp tương đương | Với mỗi điều kiện `range` hoặc `enum` trong quy tắc, giá trị đại diện lấy ở giữa phân vùng. Mỗi phân vùng của mỗi điều kiện xuất hiện trong ≥1 ca qua G1 hoặc G2 | `TC-<DT>-<R>-E<C>.<P>` |
| G3 Giá trị biên | Mỗi cạnh phân vùng của điều kiện `range` cho hai giá trị: trên biên và ngay ngoài biên (`±step`). Các điều kiện khác giữ giá trị của quy tắc gốc (đổi một yếu tố mỗi lần). Kết quả mong đợi tính lại từ bảng, nên giá trị ngoài biên có thể rơi sang quy tắc khác (vd. tuổi 13 → R2). Tùy chọn `bva: three_value` | `TC-<DT>-B<C>.<cạnh>.<giá trị>` |
| G4 Không hợp lệ | Mỗi phân vùng `invalid` cho một ca. Hành động mong đợi là `else_rule` hoặc hành động lỗi khai báo ở `invalid_action` | `TC-<DT>-I<C>.<P>` |
| G5 Loại trừ | Tổ hợp `infeasible` không sinh ca. Chúng được ghi vào `excluded[]` cùng lý do để hiện trong テスト仕様書 | — |
| G6 Khử trùng | Hai ca cùng giá trị đầu vào được gộp làm một, `derived_from` là hợp các nguồn | Giữ ID nhỏ nhất theo thứ tự từ điển |

ID ca ghép từ ID bảng, ID quy tắc và khóa biến thể, không dùng số thứ tự. Sinh lại sau khi thêm quy tắc giữ nguyên ID cũ. Số thứ tự (`seq`) hiện trong cột "No." của テスト仕様書 chỉ dùng để hiển thị.

Một ca sinh ra gồm:

```json
{
  "id": "TC-DT-F012-01-BC2.P2min.13",
  "seq": 7,
  "level": "IT",
  "technique": ["decision_table", "boundary_value"],
  "title": "会員・13歳（P2下限）で一般料金が適用される",
  "preconditions": [{"text": "会員マスタに対象会員が登録済み", "origin": "agent"}],
  "inputs": {"C1": "Y", "C2": 13, "C3": "01"},
  "expected": {"actions": ["A2"], "messages": []},
  "derived_from": [{"artifact": "DT-F012-01", "sha256": "…", "rule": "R2", "condition": "C2", "boundary": "P2.min"}],
  "origin": "generated",
  "status": "FACT",
  "automation": {"candidate": true, "target": "api"}
}
```

- `inputs` dùng ID điều kiện. Ánh xạ sang mục màn hình hoặc tham số API đi qua `input_ref` của điều kiện, và renderer ghi tên mục BD vào cột 入力 / 操作手順.
- `preconditions` và thao tác cụ thể không suy được từ bảng. Agent bổ sung với `origin: agent`. Phần này phải được review nhưng không làm đổi `inputs` hay `expected`.
- Trạng thái của ca là trạng thái yếu nhất trong nguồn. Ca suy từ quy tắc `INFERENCE` mang `INFERENCE`.

Ca sinh ra đi vào:

- **(a) Tài liệu thiết kế kiểm thử**: renderer テスト仕様書 dùng các cột No / ID / 観点 (technique + tiêu đề) / 前提条件 / 入力・操作 / 期待結果 / 設計根拠 (`derived_from`). Cột 実施日 / 実施者 / 結果 / 不具合No để trống cho đến P6 **[TH]**.
- **(b) Code kiểm thử**: qua `test-handoff.json` (§6). Gói engineering sinh khung test có tham số theo `inputs` và `expected`, gắn tag ID ca.

## 5. Sơ đồ robustness (ロバストネス図)

### 5.1 Vị trí

Sơ đồ robustness nằm cuối P3, trước P4 (dòng P3′):

- **Input từ FD**: ユースケース記述 (luồng chính và luồng thay thế, theo bước), phép chiếu BD (màn hình, báo cáo, IF, role, entity hoặc bảng logic), bảng quyết định của chức năng.
- **Output cho DD**: control → ứng viên method hoặc class (D2 `realizes`); entity → bảng vật lý (D2 `accesses`); link theo bước → khung シーケンス図 (D7); boundary mới hoặc entity mới → `change-request` cho BD.
- **Output cho kiểm thử**: mỗi luồng use case (`course`) cho ≥1 ca kịch bản `IT` (`TC-<RB>-<course>`). Kết quả mong đợi của bước có control gắn `dt_ref` được lấy từ bảng tương ứng.

Theo nguồn ở §1.1, sơ đồ là công cụ phân tích nhằm làm sạch văn bản use case và đối chiếu domain model, và không phải đội nào cũng dùng. Vì vậy bước F6/F7 **bật theo cấu hình** cho từng chức năng hoặc nhóm chức năng (§8, D4). Khi tắt, DD nhận control và entity trực tiếp từ FD, còn D4 bỏ các kiểm tra liên quan đến RB.

### 5.2 Model

```json
{
  "schema_version": "1.0",
  "kind": "robustness",
  "id": "RB-F012-UC01",
  "use_case": {
    "ref": {"artifact": "function-design", "item_id": "F012.UC01"},
    "courses": [
      {"id": "B", "type": "basic", "steps": [{"id": "B1", "text": "窓口担当者は料金照会画面で会員番号を入力する"}]},
      {"id": "A1", "type": "alternate", "from_step": "B3", "steps": [{"id": "A1-1", "text": "会員が存在しない場合、エラーを表示する"}]}
    ]
  },
  "elements": [
    {"id": "ACT1", "kind": "actor", "name": "窓口担当者", "ref": {"artifact": "bd", "item_id": "ROLE02"}},
    {"id": "BND1", "kind": "boundary", "boundary_type": "screen", "name": "料金照会画面", "ref": {"artifact": "bd", "item_id": "SCR010"}},
    {"id": "CTL1", "kind": "control", "name": "料金区分を判定する", "dt_ref": "DT-F012-01"},
    {"id": "ENT1", "kind": "entity", "name": "会員", "ref": {"artifact": "bd", "item_id": "TBL_MEMBER"}}
  ],
  "links": [
    {"id": "L1", "from": "ACT1", "to": "BND1", "label": "会員番号を入力", "steps": ["B1"]},
    {"id": "L2", "from": "BND1", "to": "CTL1", "label": "照会要求", "steps": ["B2"]},
    {"id": "L3", "from": "CTL1", "to": "ENT1", "label": "会員を取得", "steps": ["B3", "A1-1"]}
  ]
}
```

Mỗi phần tử và link có `status` và `sources` như model BD. `boundary_type` gồm `screen | report | interface | batch_trigger`. Hệ thống ngoài là `actor` và phải đi qua boundary `interface`.

### 5.3 Luật validate

Luật chấp nhận (ICONIX, §1.1):

| Code | Luật | Mức |
| --- | --- | --- |
| RB-1 | Actor chỉ nối với boundary | ERROR |
| RB-2 | Boundary chỉ nối với actor hoặc control (không boundary ↔ boundary, không boundary ↔ entity) | ERROR |
| RB-3 | Entity chỉ nối với control | ERROR |
| RB-4 | Control nối boundary, entity hoặc control, không nối actor | ERROR |
| RB-5 | **Phủ luồng**: mọi bước của mọi luồng (kể cả luồng thay thế) có ≥1 link mang ID bước đó | ERROR |
| RB-6 | Mọi boundary có `ref` tới màn hình, báo cáo hoặc IF của BD; mọi entity có `ref` tới entity hoặc bảng của BD; mọi actor có `ref` tới role. Thiếu `ref` (phần tử mới) → `UNKNOWN`, cần quyết định ở F8 | chặn readiness |
| RB-7 | Không có phần tử mồ côi; mọi control đạt được từ một boundary | ERROR |
| RB-8 | `dt_ref` của control trỏ tới bảng đã validate của cùng chức năng | ERROR |
| RB-9 | Link chỉ tham chiếu ID bước có thật | ERROR |

Luật **cố ý nới**, có ghi lý do:

- Hướng mũi tên được lưu để render và sinh シーケンス図, nhưng luật nối kiểm tra theo **cặp loại**, không theo hướng. ICONIX coi đây là luật về quan hệ.
- Heuristic số control trên một sơ đồ (khoảng 2–5, không quá 10) chỉ là `WARN` (RB-W1). Đây là hướng dẫn ước lượng, không phải luật đúng sai.
- Quan hệ entity ↔ entity không vẽ trên sơ đồ mà thuộc domain model và DB logic của BD. Chỉ ghi `WARN` nếu agent cố vẽ.
- Không yêu cầu văn bản bước khớp từng chữ với tên link. Việc viết lại câu use case là trách nhiệm của agent ở F6, được review ở F11.
- Chuyển màn hình không vẽ thành boundary ↔ boundary. Mỗi chuyển màn hình được biểu diễn qua control (vd. `画面を遷移する`). Đây là luật nghiêm của ICONIX được giữ nguyên, vì 画面遷移図 đã có ở BD.

### 5.4 Render

Sinh văn bản PlantUML (cú pháp deployment, có sẵn biểu tượng `actor` / `boundary` / `control` / `entity`) từ model, rồi render SVG/PNG bằng PlantUML đã pin phiên bản. Ảnh PNG được nhúng vào workbook FD, còn HTML nhúng SVG. Fallback không cần Java là Mermaid flowchart với class theo loại phần tử (không có biểu tượng chuẩn), chỉ dùng cho HTML/MD (§8, D3). File `.puml` sinh ra là artifact được băm. Renderer không đọc ngược ảnh.

## 6. Thiết kế kiểm thử và code kiểm thử

### 6.1 Ranh giới

| | Thiết kế kiểm thử (gói thiết kế) | Code kiểm thử (gói engineering) |
| --- | --- | --- |
| Nội dung | Ca `IT`/`UT` có `inputs`, `expected` và `derived_from`; ca loại trừ; độ phủ quy tắc, luồng và biên | Test thực thi được trong repo ứng dụng; tag ID ca; kết quả chạy |
| Nguồn sự thật | Bảng quyết định, luồng use case, DD | `test-handoff.json` + mã ứng dụng |
| Ai sửa | Chỉ workflow thiết kế. Code kiểm thử không được sửa `expected` | Chỉ workflow engineering. Muốn đổi kỳ vọng phải mở `change-request` ở phía thiết kế |
| Gate | readiness thiết kế + phê duyệt | Gate verify hiện có (`test`, `lint`, …) + `trace-check` |

### 6.2 Artifact bàn giao `test-handoff.json`

```json
{
  "schema_version": "1.0",
  "kind": "test_handoff",
  "source": {"pack": "design", "pack_version": "…", "aek_version": "…"},
  "baseline": {"function_id": "F012", "approvals": [{"role": "bd_fd_approver", "approval_sha256": "…"}, {"role": "dd_approver", "approval_sha256": "…"}],
               "artifacts": [{"path": "test-design/TD-F012-IT.json", "sha256": "…"}, {"path": "test-design/TD-F012-UT.json", "sha256": "…"}]},
  "targets": [
    {"level": "UT", "framework": "<chốt ở M0>", "root": "src/test/…", "case_filter": {"automation.candidate": true}},
    {"level": "IT", "framework": "<chốt ở M0>", "root": "…", "case_filter": {"automation.target": ["api", "batch"]}}
  ],
  "tag_convention": "aek-case:<case_id>",
  "manual_cases": ["TC-RB-F012-UC01-A1"]
}
```

Repo ứng dụng có thể khác repo thiết kế. Gói engineering nhận file bàn giao theo đường dẫn kèm `sha256`, không đọc trực tiếp model thiết kế. Stack và framework kiểm thử của ứng dụng pilot (Kiokoto) chưa được khai báo trong repo này nên là **giả định chờ M0**.

### 6.3 Workflow `engineering:test-from-design`

| # | Bước | Loại | Output |
| --- | --- | --- | --- |
| T1 | Kiểm tra bàn giao | tool | Hash và phê duyệt còn hiệu lực. Ngược lại `NOT_READY` |
| T2 | Sinh khung test | tool | Test có tham số theo `inputs`/`expected`, mỗi test mang `aek-case:<id>`. Không ghi đè file người dùng đã sửa: dùng khối có đánh dấu như adapter v1, hoặc từ chối khi xung đột |
| T3 | Viết thân test | agent (skill `aek-test-from-design`) | Setup, fixture, gọi đối tượng kiểm thử. Không được đổi giá trị `expected` |
| T4 | Truy vết | tool `trace-check` | Báo cáo hai chiều (§6.4) |
| T5 | Chạy gate | tool (`quality/runner` + gate engineering) | evidence có `inputs_fingerprint`. Kết quả từng ca đọc từ JUnit XML khi framework xuất được |
| T6 | Review code kiểm thử | theo profile engineering | Như v1 |

### 6.4 Yêu cầu truy vết

Mọi ca sinh ra phải nối được hai chiều: ca ↔ mục thiết kế ↔ test.

- **Xuôi**: mọi quy tắc có tổ hợp hợp lệ của mọi bảng có ≥1 ca. Mọi luồng của mọi sơ đồ robustness có ≥1 ca kịch bản. Mọi method của DD có ≥1 ca `UT` hoặc được miễn kèm lý do. Mọi ca có `automation.candidate: true` có ≥1 test mang tag tương ứng, hoặc nằm trong `manual_cases`.
- **Ngược**: mọi `derived_from` trỏ tới artifact và mục còn tồn tại, với `sha256` khớp baseline hiện hành. Mọi tag `aek-case:` trong code trỏ tới ca có trong `test-handoff` hiện hành. Tag mồ côi là `ERROR`.
- **Độ mới**: khi baseline đổi, test có ID nằm trong tập ca đổi nội dung bị đánh dấu `stale`. Evidence cũ của chúng không còn được dùng để báo PASS.
- **Xuất bản**: ma trận truy vết (トレーサビリティマトリクス) dạng 機能ID → mục FD/DD → quy tắc hoặc luồng → ID ca → vị trí test → kết quả chạy gần nhất, render thành Excel/HTML.

## 7. Trình tự triển khai và tiêu chí qua mốc

### 7.1 Phân bổ theo mốc

| Mốc | Nội dung từ kế hoạch này | Phụ thuộc |
| --- | --- | --- |
| **M0** (bổ sung) | Kiểm kê và chuẩn bị cho dự án pilot (**Kiokoto**): tài liệu đặc tả/thiết kế hiện có (nếu có); tạo mới hoặc chốt bộ template (HTML/MD và mẫu tệp Excel sinh trực tiếp) của gói thiết kế; tên và cách chia công đoạn thực tế (P2/P3); người duyệt từng công đoạn và nguồn phê duyệt có xác thực; stack và framework kiểm thử của Kiokoto. Chọn một chức năng pilot nằm trên màn hình pilot của M3, có ≥1 nhánh logic. *(Môi trường Windows/Excel desktop và Print QA: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)* | — |
| **M2** | Thêm bốn hợp đồng ở §2.2: schema của gói, fingerprint theo phép chiếu, tham chiếu liên run, verifier phê duyệt | M1 |
| **M3** (giữ phạm vi một màn hình BD) | Loại artifact bảng quyết định (schema, validator DT-*, renderer, bộ sinh ca G1–G6) gọi từ bước model của BD cho các nhánh của màn hình pilot của Kiokoto. Sinh `test-design` cấp `IT` cho màn hình đó và render 結合テスト仕様書 | M2 đủ bốn hợp đồng. Màn hình pilot có nhánh. Nếu không có nhánh, phần bảng quyết định chuyển sang M4a và M3 giữ nguyên |
| **M4a** | Workflow `design:function-design` F1–F13 cho chức năng pilot Kiokoto, artifact robustness (RB-*), ca kịch bản `IT` | M3 đạt. Baseline BD đã duyệt |
| **M4b** | Workflow `design:detail-design` D1–D10, bảng quyết định cấp DD, `test-design` `UT`, khung シーケンス図, `change-request` | M4a đạt |
| **M4c** | `engineering:test-from-design` T1–T6, `trace-check`, ma trận truy vết | M4b đạt. Stack kiểm thử đã chốt ở M0 |
| **M4d** | Mở rộng sang các chức năng, màn hình còn lại theo loại hồ sơ, như M4 gốc. Đưa module `dt_*`, `rb_*`, `trace_check` vào thư viện dùng chung khi gói thứ hai cần | M4a–c đạt trên pilot |
| **Chờ** | Thiết kế 総合テスト từ 要件定義; ghi 成績書 đầy đủ (ngày, người chạy, lỗi) cho ca chạy tay; pairwise / 直交表; tự sinh シーケンス図 hoàn chỉnh; đồng bộ với Enterprise Architect hoặc công cụ UML; dùng chỉ số (指摘密度, テスト密度) làm gate | Có nhu cầu và mẫu thực tế |

### 7.2 Bằng chứng cần có trước khi chuyển mốc

| Mốc | Bằng chứng |
| --- | --- |
| M2 (phần bổ sung) | Fixture gói mẫu khai báo schema riêng và được validate. Đổi một mục không thuộc `select:` không làm bước chạy lại, đổi mục thuộc `select:` thì có. Tham chiếu liên run với hash lệch bị từ chối và báo rõ. Bước `human` từ chối kết quả agent ghi và phiên TTY đơn thuần, chấp nhận bản ghi từ verifier giả lập của fixture |
| M3 (phần bảng quyết định) | Mọi ca ở §7.3 nhóm A đạt trong CI của gói. Với màn hình pilot của Kiokoto: bảng được render trong deliverable BD (HTML/MD và tệp Excel sinh trực tiếp; Print QA trên Windows/Excel desktop được đánh dấu **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot**), 結合テスト仕様書 được tạo, chủ dự án xác nhận bảng đúng với đặc tả và ca sinh ra đúng. Nếu Kiokoto có テスト仕様書 viết tay cho cùng màn hình, lập báo cáo đối chiếu: ca viết tay mà bộ sinh không phủ và ngược lại, kèm lý do được chấp nhận |
| M4a | FD pilot đi hết F1–F13 với agent thật, có log dừng và resume ở F8. Mọi ca ở §7.3 nhóm B đạt. Phê duyệt FD đi qua nguồn xác thực. Đối chiếu với 機能仕様書 cũ do người viết (nếu có ở M0): mục, quy tắc nghiệp vụ, message và kiểm tra nhập |
| M4b | DD pilot đi hết D1–D10. Có ít nhất một `change-request` được diễn tập: DD tìm thiếu sót → FD mới → DD chạy lại phần bị ảnh hưởng, phần khác được dùng lại. Mọi ca ở §7.3 nhóm C đạt |
| M4c | Code kiểm thử cho pilot chạy qua gate verify. Ma trận truy vết đầy đủ. Mọi ca ở §7.3 nhóm D đạt. Đổi một hành động trong bảng làm đúng các test liên quan thành `stale` |
| M4d | Báo cáo đối chiếu chất lượng theo loại hồ sơ, sai khác được chủ dự án chấp nhận, diễn tập rollback phiên bản gói, như §4 của kế hoạch refactor |

### 7.3 Ca nghiệm thu tối thiểu

**A. Validate bảng quyết định và sinh ca**

| Ca | Kết quả cần quan sát |
| --- | --- |
| A1 Bảng giới hạn 3 điều kiện, đủ, có `-` | PASS. G1 sinh số ca bằng số quy tắc. `dont_care: all` sinh 8 ca, mỗi tổ hợp đúng một lần |
| A2 Thiếu một tổ hợp | `DT-C1 ERROR` nêu đúng tổ hợp thiếu. Không render bản bàn giao |
| A3 Hai quy tắc chồng, hành động khác | `DT-C2 ERROR` nêu hai ID quy tắc và tổ hợp chồng |
| A4 Hai quy tắc chồng, hành động giống | `DT-C3 WARN`. Validation vẫn đạt |
| A5 `hit_policy: first`, quy tắc bị che hoàn toàn | `DT-C4 ERROR` cho quy tắc bị che |
| A6 `infeasible` thiếu lý do hoặc trùng một quy tắc | `DT-T3` hoặc `DT-C5 ERROR`. Có lý do và nguồn → PASS, tổ hợp có trong `excluded[]`, không sinh ca |
| A7 Điều kiện `range` 0–12 / 13–64 / 65–150, `invalid` < 0 | G3 sinh 12/13, 64/65 và các biên còn lại. Ca 13 có `expected` của R2 (tính lại từ bảng). G4 sinh ca −1 với hành động lỗi |
| A8 Sinh lại sau khi thêm quy tắc | ID ca cũ không đổi, chỉ có ca mới. Đổi hành động của một quy tắc chỉ đổi các ca của quy tắc đó |
| A9 Quy tắc `UNKNOWN` | Run dừng ở bước `human`. Quyết định hợp lệ thì chạy tiếp đúng run |
| A10 Bảng 13 điều kiện nhị phân | `DT-K2 ERROR` (vượt ngưỡng cứng), đề xuất tách |

**B. Validate robustness**

| Ca | Kết quả cần quan sát |
| --- | --- |
| B1 Sơ đồ hợp lệ | PASS. Mỗi luồng sinh ca kịch bản |
| B2 Link actor → control | `RB-1` và `RB-4 ERROR` |
| B3 Link boundary → entity | `RB-2` và `RB-3 ERROR` |
| B4 Một bước của luồng thay thế không có link | `RB-5 ERROR` nêu ID bước |
| B5 Boundary không có `ref` tới BD | Chặn readiness, cần quyết định. Quyết định "thêm màn hình" tạo `change-request` cho BD và FD dừng |
| B6 12 control | `RB-W1 WARN`, validation vẫn đạt |
| B7 Control có `dt_ref` tới bảng chưa validate | `RB-8 ERROR` |

**C. Chuỗi và vô hiệu hóa**

| Ca | Kết quả cần quan sát |
| --- | --- |
| C1 Đổi mục BD ngoài `fd-scope` | Run FD không có bước nào chạy lại. Phê duyệt FD giữ hiệu lực |
| C2 Đổi mục BD trong `fd-scope` | F1→ chạy lại, bảng không tham chiếu mục được dùng lại, phê duyệt FD và DD hạ nguồn mất hiệu lực |
| C3 Đổi template Excel/HTML | Chỉ render, nhất quán và bàn giao chạy lại. Model, validation và ca được dùng lại *(kiểm tra Print QA trên Windows/Excel desktop: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot)* |
| C4 DD thêm boundary mới | `D4 ERROR` và `change-request`. DD không bàn giao được |
| C5 Phê duyệt do agent ghi hoặc từ phiên TTY | `NOT_RUN`. Bàn giao bị chặn |
| C6 Output đổi sau khi phê duyệt | Báo lỗi checksum cụ thể và `NOT_READY`, như §5 của kế hoạch refactor |

**D. Truy vết code kiểm thử**

| Ca | Kết quả cần quan sát |
| --- | --- |
| D1 Ca `candidate` không có test mang tag | `trace-check ERROR` nêu ID ca |
| D2 Test mang tag của ca đã bị xóa | `ERROR` (mồ côi) |
| D3 Baseline đổi hành động của một quy tắc | Test của các ca liên quan là `stale`. Evidence PASS cũ không được dùng lại cho chúng |
| D4 Agent sửa `expected` trong khung test | `trace-check` phát hiện giá trị lệch `test-handoff` → `ERROR` |
| D5 `test-handoff` có hash lệch hoặc phê duyệt hết hiệu lực | T1 `NOT_READY`, không sinh khung |

## 8. Quyết định cần chủ dự án chốt

> **ĐÃ CHỐT — 2026-11-30 (owner):** toàn bộ D1–D11 áp dụng theo cột **Mặc định đề xuất** của Opus (đã cập nhật ngữ cảnh pilot **Kiokoto**, không giả định môi trường Windows/Excel desktop). Không mục nào trong bảng này còn chờ duyệt. Các quyết định phía dự án pilot thuộc M0 của kế hoạch refactor (màn hình/chức năng pilot Kiokoto, bộ template của gói thiết kế, cấu trúc hồ sơ đầu vào, người có thẩm quyền nghiệm thu, nguồn phê duyệt xác thực) được chốt riêng lần lượt với owner; các hạng mục phụ thuộc Windows/Excel desktop và Print QA được đánh dấu **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot**.

| # | Quyết định | Mặc định đề xuất | Đánh đổi |
| --- | --- | --- | --- |
| D1 | Chỗ đặt bảng quyết định, robustness, truy vết | Trong gói thiết kế đến khi gói thứ hai cần, viết không phụ thuộc dự án pilot (Kiokoto) | Dễ chuyển sau này, nhưng chưa có thư viện chung cho dự án khác ngay |
| D2 | Template FD/DD và テスト仕様書 | Dùng bộ template riêng của gói thiết kế (tạo/kiểm kê ở M0 theo nhu cầu dự án pilot Kiokoto), renderer chỉ ghi vào vùng khai báo và sinh tệp Excel trực tiếp (không dùng Excel desktop/COM) | Chủ động định dạng review và không phụ thuộc Windows trong phạm vi pilot; Print QA bằng Excel desktop trên Windows được đánh dấu tạm hoãn (ngoài phạm vi pilot) |
| D3 | Công cụ render robustness | PlantUML pin phiên bản (cần Java) cho Excel/HTML, Mermaid làm fallback cho HTML/MD | Biểu tượng chuẩn ICONIX, đổi lại thêm một runtime trong môi trường pilot |
| D4 | Mức nghiêm của ICONIX | RB-1…RB-9 là `ERROR`, heuristic số control là `WARN`, bật theo từng chức năng | Bắt lỗi kiến trúc sớm, đổi lại tốn công vẽ ở chức năng đơn giản (nên cho phép tắt) |
| D5 | Ký pháp bảng quyết định | JIS 4 vùng, `Y/N/-`, `X`; `hit_policy: unique` mặc định; ELSE chỉ bật rõ ràng | Đầy đủ và kiểm được, nhưng bảng dài hơn cách viết dùng ELSE |
| D6 | Giá trị biên | Hai giá trị (trên biên và ngay ngoài biên), tùy chọn ba giá trị | Ít ca, nhưng có thể thiếu ca mà quy ước của đội yêu cầu |
| D7 | Nguồn phê duyệt có xác thực | Commit hoặc tag có chữ ký của người duyệt, bind `artifact_set_sha256`, hoặc hệ thống phê duyệt sẵn có của dự án pilot nếu M0 tìm thấy | Dùng Git có sẵn nhưng phải quản lý khóa của người duyệt |
| D8 | Chỉ số review và kiểm thử làm gate | Chỉ ghi nhận, không chặn, trong M3–M4 | Không chặn nhầm khi chưa có mốc chuẩn, nhưng chưa thay được họp phán định |
| D9 | Template đổi có làm mất phê duyệt không | Có (phê duyệt bind cả output render) | An toàn cho bàn giao, nhưng đổi định dạng thuần túy cũng phải duyệt lại |
| D10 | Phạm vi pilot | Một chức năng của Kiokoto trên màn hình pilot của M3, có ≥1 nhánh và ≥1 luồng thay thế | Tái dùng dữ liệu M3, nhưng có thể không đại diện cho chức năng batch hoặc IF |
| D11 | 機能設計 là công đoạn riêng hay phần của 基本設計 | Workflow riêng, phê duyệt theo vai trò `bd_fd_approver` (cùng người duyệt với BD) | Chia nhỏ run và vô hiệu hóa, nhưng nếu dự án pilot gộp FD vào BD thì phải cấu hình gộp deliverable |

Các mục **[TH]** ở §1.1 và các giả định về dự án pilot Kiokoto (template, stack kiểm thử, người duyệt, tài liệu FD/DD hiện có) chưa được kiểm chứng trong repo này. Kế hoạch không dựa trên hay suy diễn chi tiết nào từ harness thiết kế tham chiếu thuộc dự án khách hàng bảo mật ngoài các khái niệm chung đã nêu trong kế hoạch refactor. Mọi chi tiết thực tế của Kiokoto cần được xác nhận ở M0 trước khi bắt đầu M3.
