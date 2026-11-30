# Kế hoạch refactor AEK Base và gói thiết kế (pilot Kiokoto)

**Trạng thái đề xuất** · 29/11/2026 (cập nhật định hướng pilot Kiokoto 30/11/2026) · Mã AEK được đối chiếu tại `0a53802`

AEK Base sẽ là nền thực thi và kiểm chứng dùng chung. Mỗi dự án chọn agent và skill từ thư viện AEK, sau đó khai báo workflow, công cụ và tiêu chí nghiệm thu riêng trong một gói có phiên bản. Gói thiết kế (thử nghiệm pilot trên **Kiokoto** — sản phẩm học tiếng Nhật của chủ dự án) sẽ thực hiện trọn luồng Basic Design từ hồ sơ đầu vào đến bộ tài liệu bàn giao, dựa trên các khái niệm rút ra từ đoạn trích dẫn của một harness thiết kế tham chiếu thuộc dự án khách hàng bảo mật (không được sử dụng hay nêu tên).

Giữ repo Python và các luồng engineering đang dùng. Bắt đầu bằng việc tách cách thực thi khỏi ba workflow dựng sẵn, rồi dùng cùng một cơ chế để chạy một workflow nạp từ bên ngoài. Mở rộng thư viện theo các vai trò và skill đã được dùng thành công ở nhiều dự án.

## 1. Giữ gì, tách gì

| Bề mặt hiện tại | Quyết định refactor | Lý do |
| --- | --- | --- |
| [`core/io.py`](../src/aek/core/io.py), [`core/glob.py`](../src/aek/core/glob.py), [`core/schemas.py`](../src/aek/core/schemas.py) | Giữ trong Base | Ghi file nguyên tử, kiểm tra đường dẫn và validate schema dùng được cho nhiều loại dự án. |
| [`core/workflows.py`](../src/aek/core/workflows.py), [`core/router.py`](../src/aek/core/router.py), [`core/profiles.py`](../src/aek/core/profiles.py) | Tách ba workflow `feature`, `bugfix`, `reverse-engineering` và chính sách tuyến `FAST/STANDARD/DEEP` thành gói engineering đi kèm. Giữ cấu trúc mô tả bước và cơ chế áp dụng chính sách ở phần chung nếu dùng được cho cả hai gói. | Danh mục workflow, tên phase và cách chấm rủi ro theo số tệp thay đổi là hành vi của luồng sửa code. |
| [`core/state.py`](../src/aek/core/state.py), [`core/context.py`](../src/aek/core/context.py) | Giữ lưu trạng thái, hash và tham chiếu tệp. Tách cách tính phạm vi Git, phân loại phase và tăng tuyến vào gói engineering. Dùng đầu vào và artifact khai báo để xác định bước nào cần chạy lại trong gói mới. | Gói thiết kế phải nhận biết thay đổi của model, template, quyết định và tệp đã render, kể cả dữ liệu nằm ngoài Git. |
| [`quality/runner.py`](../src/aek/quality/runner.py), [`quality/gates.py`](../src/aek/quality/gates.py) | Giữ subprocess runner, chuẩn bằng chứng và cách tổng hợp trạng thái. Tách điều kiện kích hoạt gate dựa trên Git và profile engineering. Gói dự án khai báo các gate cần chạy và đọc kết quả nghiệp vụ. | Exit code, timeout và chứng cứ là chung. Tính sẵn sàng của hồ sơ bàn giao do gói thiết kế xác định. |
| [`core/config.py`](../src/aek/core/config.py), [`adapters/`](../src/aek/adapters), [`assets/skills/`](../src/aek/assets/skills) | Giữ cấu hình và đồng bộ hiện có. Thêm bộ phân giải workflow, vai trò agent và skill từ gói được bật. Adapter nhận nội dung đã phân giải và đồng bộ theo định dạng của công cụ đích. | Schema hiện đã cho phép tên skill theo mẫu. Loader đọc skill trong package AEK. Workflow vẫn bị giới hạn ở ba giá trị trong schema, CLI và registry. |
| [`cli.py`](../src/aek/cli.py), [`contracts/`](../contracts), [`eval/`](../src/aek/eval) và [`tests/`](../tests) | Giữ hành vi lệnh, JSON và hồ sơ đang chạy của v0.1. Thêm đường chạy workflow dự án theo cách opt-in. Tái sử dụng cách cô lập lượt chạy và lưu bằng chứng benchmark. Tạo bộ nghiệm thu nghiệp vụ riêng cho gói thiết kế. | Người đang dùng AEK tiếp tục chạy task bình thường. Chấm patch code và nghiệm thu hồ sơ thiết kế cần bộ kiểm tra khác nhau. |

## 2. Hợp đồng giữa Base và gói dự án

```mermaid
flowchart LR
    Base["AEK Base và thư viện dùng chung"]
    Engineering["Gói engineering đi kèm"]
    DesignPack["Gói thiết kế trong repo dự án pilot (Kiokoto)"]
    Runtime["Adapter và công cụ thực thi"]
    Deliverables["Model, hồ sơ và bằng chứng thiết kế"]
    Base --> Engineering
    Base --> DesignPack
    DesignPack --> Runtime
    Runtime --> Deliverables
```

- **Gói được bật rõ ràng trong cấu hình repo.** Bản đầu nạp manifest YAML từ đường dẫn cục bộ. Manifest có schema version, định danh gói, phiên bản và yêu cầu tương thích với AEK. Kiểm tra ID trùng, tham chiếu thiếu, đường dẫn vượt thư mục gói và phiên bản bất tương thích trước khi đồng bộ hoặc chạy.
- **Workflow có các bước tuần tự với đầu vào và đầu ra khai báo.** Bản đầu cần ba loại bước: tác vụ xác định do công cụ chạy, tác vụ giao cho agent và quyết định chờ người có thẩm quyền. Bước agent có thể bàn giao qua phiên Claude Code mà người dùng đang mở. Base lưu điểm dừng, kiểm tra artifact trả về và tiếp tục đúng run.
- **Vai trò agent và skill là tài sản có thể chọn.** Định nghĩa vai trò ghi nhiệm vụ, skill tham chiếu và dạng đầu ra. Skill giữ định dạng `SKILL.md`. Gói thiết kế có thể dùng vai trò review và skill xác minh chung, rồi thêm agent thiết kế cùng skill đọc nguồn nghiệp vụ riêng. Bộ phân giải xác định danh sách trước khi adapter đưa hướng dẫn sang công cụ đích.
- **State mới theo phiên bản, có đường lui cho dữ liệu cũ.** Đề xuất thêm `aek run --workflow <gói>:<workflow> --run <id>` và đường xem trạng thái theo run. Workflow dự án ghi ở `.aek/runs/<id>/`. Luồng `aek plan --intent` / `aek verify --task` tiếp tục đọc hồ sơ v1 ở `.aek/tasks/`. Cả hai dùng lại phần lưu tệp, hash, chạy lệnh và tổng hợp kiểm tra đã tách.
- **Resume dựa trên nội dung thực tế.** Ghi phiên bản AEK và gói, hash workflow, hash đầu vào và đầu ra từng bước cùng tham chiếu bằng chứng. Chỉ dùng lại bước đạt khi các phụ thuộc liên quan còn khớp. Thay template làm chạy lại phần render và kiểm tra bàn giao. Thay nguồn hoặc quyết định có hiệu lực có thể làm model, đầu ra và review sau đó hết hiệu lực. Một run chỉ có một tiến trình ghi tại một thời điểm. Khi chạy lại sau gián đoạn, kiểm tra tệp đã dựng và manifest trước khi thử bàn giao.
- **Quyền chạy và quyền duyệt được kiểm tra riêng.** Đọc manifest và xem kế hoạch là thao tác đọc. Lệnh trong gói chỉ chạy sau khi người dùng chọn gói tin cậy. Quyết định dùng để bàn giao của gói thiết kế phải đi qua nguồn phê duyệt đã xác thực của dự án, gắn với đúng phiên bản hồ sơ. Kết quả do agent ghi hoặc một phiên TTY đơn thuần không đủ để xác thực danh tính người duyệt.

Bản đầu dùng một cấu hình nạp gói cục bộ, một adapter đã được kiểm chứng trên môi trường pilot và một quy trình thiết kế tuần tự cho dự án pilot (Kiokoto). Các role và skill bổ sung có thể phát triển từng đợt sau khi có kết quả sử dụng.

## 3. Gói thiết kế chạy độc lập (pilot Kiokoto)

Đặt mã và tài sản của gói thiết kế cùng tài liệu của dự án pilot (**Kiokoto**), giữ cấu trúc tách dự án trên hợp đồng AEK Base để có thể tái sử dụng cho dự án khác. Pin phiên bản AEK và gói thiết kế cho mỗi bản phát hành. Repo AEK dùng fixture tổng hợp để kiểm thử hợp đồng. Nghiệm thu với dữ liệu thật diễn ra trên màn hình/chức năng pilot của Kiokoto.

| Bước của gói thiết kế | Hành vi trong luồng Basic Design |
| --- | --- |
| Nhận hồ sơ màn hình | Chốt đầu vào, phiên bản và thứ bậc thẩm quyền. Luật về nguồn mục tiêu, tài liệu dùng chung và mã hiện hành do gói thiết kế quản lý. |
| Tạo model và giải quyết điểm chưa rõ | Agent soạn `design.json` theo schema nghiệp vụ. Mỗi mục cần giữ định danh, trạng thái `FACT / INFERENCE / UNKNOWN` và tham chiếu nguồn theo hợp đồng đã chốt. Dừng để người phụ trách xử lý điểm cần quyết định. |
| Validate và render | Dùng model đã kiểm chứng để tạo tài liệu HTML, Markdown và tệp Excel (sinh tệp trực tiếp từ renderer, không dùng Excel desktop hay COM). Dùng bộ renderer và template do gói thiết kế xây dựng cho dự án pilot. **Print QA và kiểm tra bản in bằng Excel desktop trên Windows: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.** |
| Review và kiểm tra bàn giao | So sánh model và output, xác minh hash manifest, kiểm tra tài nguyên dùng chung và đặc tả tương tác (kiểm tra Print QA trên Windows/Excel desktop được đánh dấu **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot**). Gói thiết kế sinh trạng thái readiness và lưu căn cứ phê duyệt. `READY_FOR_TEAM_REVIEW` là mốc chuyển cho người review theo quy trình dự án. |
| Bàn giao | Kiểm tra lại output và phê duyệt còn hiệu lực ngay trước bàn giao. Chặn khi gate bắt buộc bị thiếu, lỗi hoặc hết hiệu lực. Dựng trong thư mục làm việc riêng, chỉ đưa bộ hoàn chỉnh ra nơi sử dụng khi điều kiện bàn giao đạt. |

**Định nghĩa chạy độc lập.** Bản cài sạch gồm AEK, gói thiết kế, adapter agent, Python và các tài sản được khai báo của dự án pilot (không yêu cầu môi trường Windows hay Excel desktop trong phạm vi pilot; bước Print QA trên Windows được tạm hoãn ngoài phạm vi pilot). Một người dùng có thể chọn một màn hình/chức năng của Kiokoto, xử lý yêu cầu bổ sung, tiếp tục run và nhận bộ hồ sơ thiết kế hoàn chỉnh bằng entry point của gói.

## 4. Trình tự triển khai và tiêu chí qua mốc

| Mốc | Thay đổi | Bằng chứng cần có trước khi chuyển mốc |
| --- | --- | --- |
| **M0 · Chốt hiện trạng** | Ghi kết quả CI nền AEK và mẫu config, task state, evidence v1. Trong dự án pilot (Kiokoto), chốt một màn hình/chức năng pilot, cấu trúc schema, renderer, bộ template tự xây dựng của gói, validator và trạng thái hồ sơ. Các hạng mục phụ thuộc Windows/Excel desktop (phiên bản Excel desktop, thiết lập in chuẩn, Print QA) được ghi nhận là **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot**. | Có commit/tag AEK đối chiếu, fixture v1, đặc tả phạm vi gói thiết kế cùng bộ đầu vào và đầu ra mẫu cho màn hình pilot Kiokoto. Ghi rõ phần tham chiếu từ các đoạn trích của harness thiết kế tham chiếu (dự án bảo mật, không sử dụng mã hay dữ liệu) và phần tự thiết kế cho gói. |
| **M1 · Tách lõi, giữ tương thích** | Bọc ba workflow hiện tại thành gói engineering đi kèm. Tách I/O state và runner khỏi routing Git và các gate theo tuyến. Giữ `plan`, `verify`, `status`, `sync` và cách đọc state/evidence v1. | Bộ test hiện có đạt trên ma trận CI. Có kiểm thử mở lại task cũ, giữ dạng JSON và exit code, đồng bộ adapter không ghi đè tệp người dùng, và xác minh luồng FAST vẫn nhẹ. |
| **M2 · Nạp và chạy gói ngoài** | Thêm manifest và registry. Chạy fixture của một gói ngoài theo hợp đồng bước, artifact và resume. Dùng adapter hiện có để đưa đúng skill đã chọn vào phiên agent. | Gói ngoài chạy và tiếp tục sau khi giả lập dừng. Trường hợp thiếu skill, thiếu quyết định hoặc artifact hỏng có kết quả rõ. Gói engineering và gói mẫu đều đi qua cùng cơ chế phân giải và primitives thực thi. |
| **M3 · Chạy một màn hình/chức năng pilot Kiokoto** | Viết workflow Basic Design của gói thiết kế cho dự án pilot Kiokoto. Tích hợp model, validator, renderer (HTML/Markdown và sinh tệp Excel trực tiếp, không dùng COM/Excel desktop), review và bàn giao bằng các công cụ của gói. Chạy end-to-end với agent thật trên một màn hình/chức năng của Kiokoto. *(Print QA trên Windows/Excel desktop: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)* | Bản cài sạch tạo được đủ deliverable theo mẫu của gói cho màn hình pilot Kiokoto. Có log các bước dừng, resume và review. Chủ dự án xác nhận nội dung thiết kế của màn hình, các ca lỗi tối thiểu trong phạm vi pilot bên dưới đạt. |
| **M4 · Chuyển từng phạm vi** | Mở rộng ca kiểm thử đến các loại hồ sơ (FD/DD, bảng quyết định, robustness, thiết kế kiểm thử) và các màn hình/chức năng tiếp theo của Kiokoto. Chạy kiểm chứng có cách ly đầu ra và cố định quy trình phát hành từng phạm vi. | Có báo cáo đối chiếu chất lượng theo từng loại hồ sơ, danh sách sai khác được chủ dự án chấp nhận, bằng chứng diễn tập rollback phiên bản gói và xác nhận nghiệm thu. |

Khi triển khai, cập nhật `STATE.md` cùng commit của mỗi mốc. Dùng cơ chế review và ma trận CI cho đúng commit theo [quy định của repo](ORCHESTRATION.md).

## 5. Ca nghiệm thu tối thiểu và phương án quay lại

| Ca kiểm thử | Kết quả cần quan sát |
| --- | --- |
| Cùng một bộ đầu vào đã chốt | Đối chiếu định danh, dữ liệu, căn cứ, quyền nguồn và quyết định giữa kết quả chuẩn hóa của pilot và output từ gói thiết kế. Đối chiếu nội dung HTML/Markdown và cấu trúc sheet, giá trị, công thức của tệp Excel sinh trực tiếp. Ghi rõ các trường metadata có thể khác. *(So sánh định dạng hiển thị và bản in trên Windows/Excel desktop chuẩn: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)* |
| Model hoặc quyết định chưa đủ căn cứ | Run dừng tại bước tương ứng. Bổ sung quyết định hợp lệ tiếp tục được đúng run. Quyết định hết hiệu lực hoặc đổi phiên bản đầu vào làm bằng chứng phê duyệt cũ mất hiệu lực. |
| Thay template hoặc tài nguyên dùng chung | Các bước phụ thuộc chạy lại. Kết quả các bước khác được dùng lại nếu hash đầu vào và đầu ra còn khớp. |
| Kiểm tra chất lượng đạt nhưng tệp bàn giao đổi sau khi lập manifest | Gói mới báo lỗi checksum cụ thể và `NOT_READY`. Kiểm tra tương tự khi đặc tả tương tác hoặc tài nguyên dùng chung đã thay đổi. *(Biến thể kèm Print QA trên Windows/Excel desktop: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)* |
| Thao tác render lỗi, phụ thuộc render vắng mặt hoặc run bị ngắt | Không xuất bản hồ sơ dở. Bằng chứng chỉ rõ bước lỗi hoặc chưa thực hiện. Chạy tiếp có kiểm tra đầu ra và tránh bàn giao trùng. *(Kịch bản kiểm tra khi thiếu Excel desktop trên Windows: tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot.)* |
| Hai gói dự án dùng chung Base | Cài cùng phiên bản AEK để chạy gói thiết kế (pilot Kiokoto) và một gói dự án nhỏ độc lập. Mỗi gói có workflow, role, skill và artifact riêng. |

Chạy bản mới với thư mục đầu ra tách biệt trong thời gian đối chiếu. Trước khi nâng cấp phiên bản gói thiết kế, lưu phiên bản gói trước, cấu hình, trạng thái ngoài Git, artifact và quyết định mới. Diễn tập quay lại phiên bản gói trước trên bản sao. Nếu phát hiện lỗi nghiệp vụ hoặc readiness sau khi nâng cấp, tạm dừng xuất từ phiên bản mới, quay về phiên bản được chấp nhận và đối soát các quyết định phát sinh trước khi nhập lại.

**Quyết định cần chốt ở M0.** Chốt màn hình/chức năng pilot của Kiokoto, cấu trúc tài liệu và bộ template của gói thiết kế, công cụ agent, người có thẩm quyền nghiệm thu và nguồn phê duyệt đã xác thực. Các mục phụ thuộc môi trường Windows (phiên bản Excel desktop, thiết lập in chuẩn, Print QA) được ghi nhận là **tạm hoãn — cần môi trường Windows, ngoài phạm vi pilot**.

Các khái niệm về cấu trúc model, render và kiểm tra bàn giao trong kế hoạch này được lấy cảm hứng từ các đoạn trích dẫn của một harness thiết kế tham chiếu thuộc một dự án khách hàng bảo mật (không được sử dụng mã, dữ liệu, môi trường hay nêu tên). Toàn bộ mã, template, dữ liệu mẫu và nghiệm thu của gói thiết kế được xây dựng độc lập cho dự án pilot Kiokoto.
