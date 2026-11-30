from pathlib import Path
import sys
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from factotum import Factotum
from factotum.engine.vo_lattice import decode_vo_lattice

MODEL_PATH = ROOT_DIR / "output" / "factotum_law.ftm"


class TestVOLatticeSynthetic(unittest.TestCase):
    """Kiểm thử các bất biến toán học cốt lõi của Semi-Markov Phrase Lattice DP (không phụ thuộc file .ftm)."""

    def test_vo_lattice_beats_greedy_local_island_cap_co_so(self) -> None:
        """Không khóa tham lam 'cấp có' (từ 'cấp có thẩm quyền') làm hỏng 'cấp cơ sở để điều tra' -> 'cấp có số'."""
        docs = [
            (
                "cấp có thẩm quyền quyết định. cấp có thẩm quyền phê duyệt. "
                "cấp có thẩm quyền xem xét. cơ quan cấp có thẩm quyền. "
                "đoàn điều tra tai nạn lao động cấp cơ sở để điều tra. "
                "đoàn điều tra cấp cơ sở. cơ sở để điều tra tai nạn. "
                "có số lượng lớn. có số điện thoại. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        out = model.restore("doan dieu tra tai nan lao dong cap co so de dieu tra")
        self.assertEqual(out, "đoàn điều tra tai nạn lao động cấp cơ sở để điều tra")

    def test_vo_lattice_filters_majority_chopped_headless_phrase(self) -> None:
        """Loại bỏ mảnh cụt đầu bị hút >50% ('báo về việc' từ 'thông báo về việc'), giữ đúng 'bảo vệ việc làm'."""
        docs = [
            (
                "thông báo về việc tuyển dụng nhân sự. thông báo về việc nghỉ việc. "
                "thông báo về việc chấm dứt hợp đồng. thông báo kịp thời. "
                "duy trì hoạt động sản xuất. bảo vệ quyền lợi hợp pháp. "
                "bảo vệ người lao động. việc làm cho người lao động. "
                "theo quy định của pháp luật. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        out = model.restore("duy tri, bao ve viec lam cho nguoi lao dong theo quy dinh cua phap luat")
        self.assertEqual(out, "duy trì, bảo vệ việc làm cho người lao động theo quy định của pháp luật")

    def test_vo_lattice_discounts_headless_left_bound_doan_dieu_tra(self) -> None:
        """Âm tiết lệ thuộc trái ('đoạn' <- 'giai đoạn') bị chiết khấu khi đứng cụt đầu, ưu tiên 'đoàn điều tra'."""
        docs = [
            (
                "giai đoạn điều tra vụ án. giai đoạn điều tra bổ sung. giai đoạn điều tra kéo dài. "
                "thành lập đoàn thanh tra. thành lập đoàn kiểm tra. thành lập đoàn công tác. "
                "điều tra tai nạn lao động. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        res = decode_vo_lattice(model.engine, "thanh lap doan dieu tra tai nan lao dong".split(), top_k=1)
        self.assertTrue(res)
        self.assertEqual(res[0].phrase, "thành lập đoàn điều tra tai nạn lao động")

    def test_vo_lattice_preserves_exact_skeleton_single_letter_labels(self) -> None:
        """Bảo toàn nguyên khung ký hiệu 1 chữ cái ('b', 'c', 'd', 'i', 'v'), không tự bung thành từ dài hơn."""
        docs = [
            (
                "phụ lục ban hành kèm theo nghị định này. văn bản quy phạm pháp luật. "
                "việc thực hiện quy định tại điểm a, điểm b, điểm c, điểm d khoản 1. "
                "chỉ đạo thực hiện. bắt buộc áp dụng. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        res_v = decode_vo_lattice(model.engine, "phu luc v ban hanh kem theo".split(), top_k=1)
        self.assertEqual(res_v[0].phrase, "phụ lục v ban hành kèm theo")
        res_c = decode_vo_lattice(model.engine, "diem c".split(), top_k=1)
        self.assertEqual(res_c[0].phrase, "điểm c")

    def test_vo_lattice_avoids_dangling_end_fallback(self) -> None:
        """Ưu tiên kết thúc hợp lệ ('đó') thay vì rơi vào từ cụt lủn ('do') gây fallback giữ nguyên không dấu."""
        docs = [
            (
                "văn bản sửa đổi, bổ sung hoặc thay thế đó được áp dụng. "
                "thay thế do cơ quan có thẩm quyền ban hành. "
                "bổ sung hoặc thay thế văn bản cũ. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        res = decode_vo_lattice(model.engine, "bo sung hoac thay the do".split(), top_k=1, avoid_dangling_end=True)
        self.assertEqual(res[0].phrase, "bổ sung hoặc thay thế đó")

    def test_missing_word_guard_no_false_insertions_or_duplicate_syllables(self) -> None:
        """Không chèn từ thừa phá vỡ cụm hoàn chỉnh ('cơ sở [hữu]', 'bảo vệ [sinh]', 'nội quy [định]') hay lặp âm tiết cuối."""
        docs = [
            (
                "tổ chức đại diện người lao động tại cơ sở bao gồm công đoàn cơ sở. "
                "quyền sở hữu tài sản hợp pháp. sở hữu trí tuệ. "
                "nhằm bảo vệ lao động nữ và trẻ em. an toàn vệ sinh lao động nữ. "
                "theo nội quy của người sử dụng lao động. quy định của người sử dụng lao động. "
                "tổ chức đại diện người lao động hoạt động độc lập. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        self.assertEqual(
            model.restore("to chuc dai dien nguoi lao dong tai co so bao gom"),
            "tổ chức đại diện người lao động tại cơ sở bao gồm",
        )
        self.assertEqual(
            model.restore("to chuc dai dien nguoi lao dong;"),
            "tổ chức đại diện người lao động;",
        )
        self.assertEqual(model.restore("nham bao ve lao dong nu"), "nhằm bảo vệ lao động nữ")
        self.assertEqual(
            model.restore("theo noi quy cua nguoi su dung lao dong"),
            "theo nội quy của người sử dụng lao động",
        )


@unittest.skipUnless(MODEL_PATH.is_file(), f"Thiếu mô hình {MODEL_PATH}")
class TestVOLatticeLawModelRegression(unittest.TestCase):
    """Khóa hồi quy toàn bộ các ví dụ thực tế người dùng đã phản ánh trên Bộ luật Lao động 2019 và Nghị định 143/2024."""

    model: Factotum

    @classmethod
    def setUpClass(cls) -> None:
        cls.model = Factotum.load(MODEL_PATH)

    def test_labor_code_user_reported_clauses(self) -> None:
        """Khóa toàn bộ các mệnh đề Bộ luật Lao động 2019 đã từng bị lỗi khóa đảo hoặc chèn thừa."""
        cases = {
            "khong tren co so thue muon bang hop dong lao dong": "không trên cơ sở thuê mướn bằng hợp đồng lao động",
            "tinh trang thai san": "tình trạng thai sản",
            "hoac tren co so tinh trang nhiem hiv": "hoặc trên cơ sở tình trạng nhiễm hiv",
            "duy tri, bao ve viec lam cho nguoi lao dong theo quy dinh cua phap luat": (
                "duy trì, bảo vệ việc làm cho người lao động theo quy định của pháp luật"
            ),
            "b) huong luong phu hop voi trinh do, ky nang nghe": "b) hưởng lương phù hợp với trình độ, kỹ năng nghề",
            "b) trao doi voi nguoi lao dong va to chuc dai dien": "b) trao đổi với người lao động và tổ chức đại diện",
            "xuat phat tu yeu cau": "xuất phát từ yêu cầu",
            "xac lap qua doi thoai": "xác lập qua đối thoại",
            "da dang hoa cac hinh thuc ket noi cung, cau lao dong": (
                "đa dạng hóa các hình thức kết nối cung, cầu lao động"
            ),
            "to chuc dai dien nguoi lao dong tai co so bao gom": "tổ chức đại diện người lao động tại cơ sở bao gồm",
            "to chuc dai dien nguoi lao dong;": "tổ chức đại diện người lao động;",
            "nham bao ve lao dong nu": "nhằm bảo vệ lao động nữ",
            "theo noi quy cua nguoi su dung lao dong": "theo nội quy của người sử dụng lao động",
        }
        failures: list[str] = []
        for query, expected in cases.items():
            got = self.model.restore(query)
            if got != expected:
                failures.append(f"{query!r}:\n  got     ={got!r}\n  expected={expected!r}")
        self.assertEqual(failures, [], "Lệch case Bộ luật Lao động:\n" + "\n".join(failures))

    def test_decree_143_unseen_user_reported_clauses(self) -> None:
        """Khóa các mệnh đề thực tế từ Nghị định sửa đổi 143/2024 (văn bản chưa từng học)."""
        cases = {
            "uy ban nhan dan cap xa noi xay ra tai nan thanh lap doan dieu tra tai nan lao dong cap co so de dieu tra": (
                "ủy ban nhân dân cấp xã nơi xảy ra tai nạn thành lập đoàn điều tra tai nạn lao động cấp cơ sở để điều tra"
            ),
            "uy ban nhan dan cap xa phai thanh lap doan dieu tra tai nan lao dong cap co so theo mau so 02": (
                "ủy ban nhân dân cấp xã phải thành lập đoàn điều tra tai nạn lao động cấp cơ sở theo mẫu số 02"
            ),
            "bo sung hoac thay the do.": "bổ sung hoặc thay thế đó.",
        }
        failures: list[str] = []
        for query, expected in cases.items():
            got = self.model.restore(query)
            if got != expected:
                failures.append(f"{query!r}:\n  got     ={got!r}\n  expected={expected!r}")
        self.assertEqual(failures, [], "Lệch case Nghị định 143/2024:\n" + "\n".join(failures))

    def test_vo_lattice_direct_invariants_on_law_model(self) -> None:
        """Kiểm tra trực tiếp `decode_vo_lattice` trên mô hình pháp luật thật với ký hiệu 1 chữ cái và câu không chèn thừa."""
        e = self.model.engine
        self.assertEqual(
            decode_vo_lattice(e, "phu luc v ban hanh kem theo".split(), top_k=1)[0].phrase,
            "phụ lục v ban hành kèm theo",
        )
        self.assertEqual(
            decode_vo_lattice(e, "thay the tu co so du lieu ho tich dien tu".split(), top_k=1)[0].phrase,
            "thay thế từ cơ sở dữ liệu hộ tịch điện tử",
        )
        self.assertEqual(
            decode_vo_lattice(e, "diem c".split(), top_k=1)[0].phrase,
            "điểm c",
        )


if __name__ == "__main__":
    unittest.main()
