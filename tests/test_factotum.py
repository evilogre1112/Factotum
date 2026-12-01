from pathlib import Path
import sys
import tempfile
import unittest

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from factotum import Factotum


class TestFactotum(unittest.TestCase):
    def setUp(self) -> None:
        self.base_docs = [
            (
                "xử phạt vi phạm hành chính về an toàn giao thông đường bộ. "
                "quy định xử phạt vi phạm hành chính và xử lý vi phạm pháp luật. "
                "bộ tư pháp hướng dẫn thực hiện pháp luật và xử lý vi phạm hành chính. "
                "an toàn giao thông đường bộ là trách nhiệm của toàn xã hội."
            )
            * 3
        ]
        self.model = Factotum().fit(self.base_docs)

    def test_unaccented_and_acronym(self) -> None:
        self.assertEqual(self.model.restore("xu phat vi pham hanh chinh"), "xử phạt vi phạm hành chính")
        self.assertEqual(self.model.restore("xpvphc"), "xử phạt vi phạm hành chính")
        self.assertEqual(self.model.restore("atgt"), "an toàn giao thông")
        self.assertEqual(
            self.model.restore("xpvphc atgt", allow_missing=False),
            "xử phạt vi phạm hành chính an toàn giao thông",
        )

    def test_missing_word(self) -> None:
        self.assertEqual(self.model.restore("an toan thong"), "an toàn giao thông")

    def test_telex_and_spell_correction(self) -> None:
        self.assertEqual(self.model.restore("phaps luaatj"), "pháp luật")
        self.assertEqual(self.model.restore("pháppp luật"), "pháp luật")
        self.assertEqual(self.model.restore("sữ lý"), "xử lý")
        self.assertEqual(self.model.restore("sử lý"), "xử lý")

    def test_save_and_load_standalone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            model_file = Path(tmp) / "test.ftm"
            self.model.save(model_file)
            loaded = Factotum.load(model_file)
            self.assertEqual(loaded.stats(), self.model.stats())
            self.assertEqual(loaded.restore("xpvphc"), "xử phạt vi phạm hành chính")

    def test_incremental_update_without_rebuild(self) -> None:
        old_phrases = self.model.stats()["phrases"]
        new_medical_docs = [
            (
                "khám chữa bệnh bảo hiểm y tế tại bệnh viện đa khoa trung ương. "
                "hồ sơ bệnh án điện tử và khám chữa bệnh bảo hiểm y tế."
            )
            * 3
        ]
        info = self.model.update(new_medical_docs)
        self.assertGreater(info["added"], 0)
        self.assertGreater(self.model.stats()["phrases"], old_phrases)

        # Dữ liệu mới hoạt động ngay lập tức
        self.assertEqual(self.model.restore("kham chua benh bhyt"), "khám chữa bệnh bảo hiểm y tế")
        self.assertEqual(self.model.restore("hsba dien tu"), "hồ sơ bệnh án điện tử")
        # Dữ liệu cũ vẫn nguyên vẹn
        self.assertEqual(self.model.restore("xpvphc"), "xử phạt vi phạm hành chính")

    def test_domain_agnostic_adaptation_and_acronym_isolation(self) -> None:
        """Factotum không phụ thuộc miền luật: cùng một ký hiệu viết tắt tự đổi nghĩa theo ngữ liệu mới."""
        finance_model = Factotum().fit(
            [
                (
                    "báo cáo tài chính kiểm toán độc lập cuối năm. "
                    "hóa đơn giá trị gia tăng và báo cáo tài chính hợp nhất. "
                    "kiểm toán độc lập xác nhận báo cáo tài chính và hóa đơn giá trị gia tăng."
                )
                * 3
            ]
        )
        tech_model = Factotum().fit(
            [
                (
                    "hệ thống kỹ thuật phần mềm quản lý cơ sở dữ liệu. "
                    "bảo mật an toàn thông tin và kỹ thuật phần mềm hiện đại. "
                    "quản lý cơ sở dữ liệu đảm bảo an toàn thông tin trong hệ thống kỹ thuật phần mềm."
                )
                * 3
            ]
        )

        # Cùng mã viết tắt / cụm thuộc từng miền tự thích nghi mà không cần hardcode
        self.assertEqual(finance_model.restore("bctc"), "báo cáo tài chính")
        self.assertEqual(finance_model.restore("hdgtgt"), "hóa đơn giá trị gia tăng")
        self.assertEqual(finance_model.restore("bao cao chinh"), "báo cáo tài chính")
        self.assertEqual(finance_model.restore("kt doc lap"), "kiểm toán độc lập")

        self.assertEqual(tech_model.restore("csdl"), "cơ sở dữ liệu")
        self.assertEqual(tech_model.restore("attt"), "an toàn thông tin")
        self.assertEqual(tech_model.restore("co so lieu"), "cơ sở dữ liệu")
        self.assertEqual(tech_model.restore("kt phan mem"), "kỹ thuật phần mềm")

        # Chống va chạm: từ đơn hợp lệ không bị bung nhầm thành cụm viết tắt ở bất kỳ miền nào
        self.assertEqual(finance_model.restore("bao cao tai chinh"), "báo cáo tài chính")
        self.assertEqual(tech_model.restore("he thong ky thuat phan mem"), "hệ thống kỹ thuật phần mềm")

    def test_dangling_end_words_filter_and_fallback(self) -> None:
        """Loại bỏ dự đoán kết thúc bằng từ cụt lủn trong file tùy chỉnh; nếu không còn phương án hợp lệ thì trả về câu gốc kèm is_fallback=True."""
        from factotum.core.extension import load_dangling_end_words

        dangling = load_dangling_end_words(force_reload=True)
        if not dangling:
            self.skipTest("File dangling_end_words.txt đang trống.")
        sample_word = "cho" if "cho" in dangling else next(iter(dangling))
        q = f"bộ tư pháp {sample_word}"
        matches_fb = self.model.predict(q, top_k=3)
        self.assertEqual(len(matches_fb), 1)
        self.assertEqual(matches_fb[0].phrase, q)
        self.assertTrue(matches_fb[0].is_fallback)
        self.assertEqual(matches_fb[0].confidence, 0.0)

        # Khi dự đoán hợp lệ, is_fallback phải là False
        matches_ok = self.model.predict("btp", top_k=3)
        self.assertFalse(matches_ok[0].is_fallback)
        self.assertEqual(matches_ok[0].phrase, "bộ tư pháp")

    def test_post_review_deep_pass(self) -> None:
        """Tầng hậu kiểm review cả Top-5 và rà lại Top-1 mà không làm hỏng kết quả chuẩn."""
        deep_matches = self.model.predict("xu phat vi pham hanh chinh", top_k=5)
        self.assertTrue(deep_matches)
        self.assertEqual(deep_matches[0].phrase, "xử phạt vi phạm hành chính")
        self.assertEqual(
            self.model.restore("an toan giao thong"),
            "an toàn giao thông",
        )

    def test_reviewer_zero_markov_neighbor_spell_repair(self) -> None:
        """Khi Worker cho chuỗi 0% Markov (đứt cạnh), Reviewer dò hàng xóm đồ thị để sửa lỗi chính tả."""
        from factotum.engine.models import EditSpan, QueryMatch
        from factotum.engine.reviewer import review_matches

        model = Factotum().fit(
            [
                (
                    "hoạt động kinh doanh và đăng ký kinh doanh theo quy định. "
                    "công đoàn cơ sở và đoàn kiểm tra liên ngành."
                )
                * 4
            ]
        )
        dead_match = QueryMatch(
            phrase="kinh đoàn",
            freq=0,
            missing_count=0,
            superstring_diff=-1,
            source_phrase="",
            missing_words=[],
            markov_prob=1e-12,
            edits=[
                EditSpan(orig="kinh", start=0, end=1, kind="unaccented"),
                EditSpan(orig="doan", start=1, end=2, kind="unaccented"),
            ],
        )
        reviewed = review_matches(model.engine, [dead_match], "kinh doan", top_k=3)
        self.assertTrue(reviewed)
        self.assertEqual(reviewed[0].phrase, "kinh doanh")
        self.assertGreater(reviewed[0].markov_prob, dead_match.markov_prob)
        self.assertEqual(model.restore("kinh doan"), "kinh doanh")
        self.assertEqual(model.restore("kinh doang"), "kinh doanh")

    def test_bidirectional_beam_spell_multi_typos(self) -> None:
        """Beam Search 2 chiều từ neo sửa được 2 từ lỗi liền kề dù neo ở đầu, giữa, cuối hay không có neo."""
        model = Factotum().fit(
            [
                (
                    "đăng ký hộ kinh doanh và hoạt động hộ kinh doanh theo quy định pháp luật. "
                    "hộ kinh doanh chịu trách nhiệm về nghĩa vụ thuế."
                )
                * 4
            ]
        )
        for q in ("hộ kilh doan", "ho kilh doanh", "ho kinh doan", "ho kilh doan", "hộ kihw doan", "ho kihw doan"):
            self.assertEqual(model.restore(q), "hộ kinh doanh", f"Failed on {q!r}")
        self.assertEqual(model.restore("kihw doan"), "kinh doanh")

    def test_long_sentence_spell_and_multi_missing_gaps(self) -> None:
        """Sửa lỗi chính tả trên câu dài và chèn nhiều vị trí thiếu từ."""
        model = Factotum().fit(
            [
                (
                    "thủ tục đăng ký hộ kinh doanh tại ủy ban nhân dân cấp huyện. "
                    "hoạt động hộ kinh doanh theo quy định của pháp luật. "
                    "người sử dụng lao động có trách nhiệm đóng bảo hiểm xã hội. "
                    "người sử dụng lao động và giấy phép lái xe của công dân. "
                    "giấy phép lái xe theo quy định hiện hành."
                )
                * 4
            ]
        )
        self.assertEqual(
            model.restore("thủ tục đăng ký hộ kilh doan tại ủy ban nhân dân"),
            "thủ tục đăng ký hộ kinh doanh tại ủy ban nhân dân",
        )
        self.assertEqual(
            model.restore("người sử dụng động và giấy phép xe"),
            "người sử dụng lao động và giấy phép lái xe",
        )
        self.assertGreaterEqual(model.engine.strong_kb_freq, 1)
        self.assertLessEqual(model.engine.medium_kb_freq, model.engine.strong_kb_freq)

    def test_long_sentence_real_word_typo_local_kb_window(self) -> None:
        """Sửa lỗi chính tả từ hợp lệ (vd 'nang' -> 'nạn') trong câu dài nhờ cửa sổ KB cục bộ 3-4 từ."""
        model = Factotum().fit(
            [
                (
                    "lái xe ô tô gây tai nạn giao thông bị xử phạt nghiêm. "
                    "người lái xe gây tai nạn giao thông phải bồi thường. "
                    "phòng chống tai nạn giao thông đường bộ. "
                    "năng lực hành vi dân sự của công dân."
                )
                * 4
            ]
        )
        self.assertEqual(model.restore("gay tai nang giao thong"), "gây tai nạn giao thông")
        self.assertEqual(
            model.restore("lái xe oto gay tai nang giao thông"),
            "lái xe oto gây tai nạn giao thông",
        )

    def test_long_flat_unaccented_sentence_chunk_boundaries(self) -> None:
        """Câu dài không dấu câu không bị rơi đoạn, lặp từ neo hay chèn từ thiếu phá vỡ cụm KB."""
        model = Factotum().fit(
            [
                (
                    "trong quan hệ dân sự các bên bình đẳng không được phân biệt đối xử. "
                    "trong quản lý hành chính nhà nước phải tuân thủ pháp luật. "
                    "thỏa thuận không vi phạm điều cấm của luật không trái đạo đức xã hội. "
                    "có hiệu lực thực hiện đối với các bên và phải được chủ thể khác tôn trọng."
                )
                * 4
            ]
        )
        out = model.restore(
            "trong quan he dan su cac ben binh dang thoa thuan khong vi pham dieu cam cua luat "
            "khong trai dao duc xa hoi co hieu luc thuc hien doi voi cac ben va phai duoc chu the khac ton trong"
        )
        self.assertIn("trong quan hệ dân sự các bên bình đẳng", out)
        self.assertIn("có hiệu lực thực hiện đối với các bên và phải được chủ thể khác tôn trọng", out)

    def test_broken_two_sided_shorthand_distortion_repair(self) -> None:
        """Khôi phục viết tắt nội bộ (vd 'ko' -> 'không') khi đứt cả 2 cạnh dựa trên độ biến dạng < 100% và xác suất 2 đầu > 0."""
        model = Factotum().fit(
            [
                (
                    "vụ án dân sự không tính vào thời hiệu khởi kiện. "
                    "người có quyền khởi kiện không thể khởi kiện được. "
                    "kéo dài thời gian giải quyết vụ án dân sự."
                )
                * 8
            ]
        )
        self.assertEqual(model.restore("vu an dan su ko tinh vao"), "vụ án dân sự không tính vào")
        self.assertEqual(model.restore("khoi kien ko the khoi kien"), "khởi kiện không thể khởi kiện")

    def test_two_letter_shorthand_prefers_higher_total_log_prob_over_length_bias(self) -> None:
        """Không tách viết tắt 2 chữ cái ('dc' -> 'được chào') chỉ vì thiên lệch chia độ dài khi 1 từ ('được') đã có tổng logP cao hơn."""
        model = Factotum().fit(
            [
                (
                    "khởi kiện được trong phạm vi thời hiệu khởi kiện. "
                    "người khởi kiện được trong phạm vi thời hiệu quy định. "
                    "hồ sơ được chào bán công khai trong phạm vi quy định."
                )
                * 8
            ]
        )
        self.assertEqual(
            model.restore("khoi kien dc trong pham vi thoi hieu"),
            "khởi kiện được trong phạm vi thời hiệu",
        )


    def test_cross_doc_learning_and_easy_first_decoding(self) -> None:
        """Học tích luỹ cụm xuất hiện 1 lần/văn bản qua nhiều văn bản và giải mã Easy-First hai đầu."""
        docs = [
            "nhà thầu có hành vi vi phạm quy định tại điều 16 của luật đấu thầu dẫn đến hủy thầu.",
            "chủ đầu tư xử lý nhà thầu có hành vi vi phạm quy định tại điều 16 của luật đấu thầu hoặc vi phạm pháp luật về đấu thầu.",
            "trường hợp hoặc vi phạm pháp luật về đấu thầu dẫn đến hủy thầu phải bồi thường thiệt hại.",
            "quyết định phê duyệt kế hoạch lựa chọn nhà thầu theo luật đấu thầu.",
        ]
        model = Factotum().fit(docs)
        out = model.restore(
            "nha thau co hanh vi vi pham qd tai dieu 16 cua luat dau thau hoac vi pham pl ve dau thau dan den huy thau"
        )
        self.assertEqual(
            out,
            "nhà thầu có hành vi vi phạm quy định tại điều 16 của luật đấu thầu hoặc vi phạm pháp luật về đấu thầu dẫn đến hủy thầu",
        )

    def test_incremental_mdis_freq_and_edge_accumulation(self) -> None:
        """Cập nhật tăng dần phải đồng bộ `dim_freq` trong MDIS và cộng dồn trọng số cạnh khớp MakeTree."""
        engine = Factotum().engine
        engine.add_phrases({"a b c": 2})
        # Khởi tạo MDIS trước rồi mới tăng tần suất cụm cũ
        f1, diff1, src1 = engine.lookup_real_phrase_score(["b", "c"])
        self.assertEqual((f1, diff1, src1), (2, 1, "a b c"))

        engine.add_phrases({"a b c": 5})
        self.assertEqual(engine.dict_freq["a b c"], 7)
        f2, diff2, src2 = engine.lookup_real_phrase_score(["b", "c"])
        self.assertEqual((f2, diff2, src2), (7, 1, "a b c"))

        # Hai cụm khác nhau cùng đóng góp cạnh a -> b (10 và 8) phải tích lũy thành 18 khớp MakeTree
        engine2 = Factotum().engine
        engine2.add_phrases({"a b c": 10, "a b d": 8})
        self.assertEqual(engine2.fwd_graph["a"]["b"], 18)
        self.assertEqual(engine2.rev_graph["b"]["a"], 18)

    def test_punctuation_aware_clause_querying(self) -> None:
        """Truy vấn bám sát dấu câu {, . ; : ? !} tách mệnh đề độc lập, giữ nguyên số thập phân/ngày tháng."""
        docs = [
            (
                "sửa đổi, bổ sung khoản 3 điều 15. "
                "trường hợp vi phạm quy định tại điểm b khoản 1, điểm c khoản 2 thì bị xử phạt hành chính! "
                "mức phạt nồng độ cồn 0.4 mg ngày 01.11.2024 như thế nào? "
            )
            * 5
        ]
        model = Factotum().fit(docs)

        # Nhiều mệnh đề với , . ! ?
        out = model.restore(
            "sua doi, bo sung khoan 3 dieu 15. truong hop vi pham quy dinh tai diem b khoan 1, diem c khoan 2 thi bi xu phat hanh chinh!"
        )
        self.assertEqual(
            out,
            "sửa đổi, bổ sung khoản 3 điều 15. trường hợp vi phạm quy định tại điểm b khoản 1, điểm c khoản 2 thì bị xử phạt hành chính!",
        )

        # Số thập phân 0.4 và ngày 01.11.2024 KHÔNG bị tách nhầm, giữ nguyên dấu ? cuối câu
        out_q = model.restore("muc phat nong do con 0.4 mg ngay 01.11.2024 nhu the nao?")
        self.assertEqual(out_q, "mức phạt nồng độ cồn 0.4 mg ngày 01.11.2024 như thế nào?")

        # Danh mục chữ cái đơn trước dấu chấm (vd: "b. bổ sung") không bị đoán thành từ khác
        out_bullet = model.restore("b. bo sung khoan 3 dieu 15.")
        self.assertEqual(out_bullet, "b. bổ sung khoản 3 điều 15.")

        # Dấu ngoặc kép, ngoặc đơn, ngoặc vuông, dấu ba chấm, gạch ngang và kết hợp lồng nhau
        self.assertEqual(
            model.restore('"sua doi, bo sung" (khoan 3 dieu 15)...'),
            '"sửa đổi, bổ sung" (khoản 3 điều 15)...',
        )
        self.assertEqual(
            model.restore('“truong hop vi pham” [quy dinh tai diem b khoan 1] - bi xu phat hanh chinh..'),
            '“trường hợp vi phạm” [quy định tại điểm b khoản 1] - bị xử phạt hành chính..',
        )
        self.assertEqual(
            model.restore('("khoan 3 dieu 15")'),
            '("khoản 3 điều 15")',
        )
        self.assertEqual(
            model.restore("(a) bo sung khoan 3 dieu 15 (muc phat 0.4 mg)"),
            "(a) bổ sung khoản 3 điều 15 (mức phạt 0.4 mg)",
        )

    def test_missing_word_guard_preserves_intact_compounds(self) -> None:
        """Không chèn từ thiếu phá vỡ từ ghép đã hoàn chỉnh ở hai bên (vd: bảo vệ -> bảo vệ sinh, nội quy -> nội quy định)."""
        docs = [
            (
                "nhằm bảo vệ lao động nữ và bảo vệ quyền lợi hợp pháp. "
                "công tác an toàn vệ sinh lao động nữ trong doanh nghiệp. "
                "theo nội quy của người sử dụng lao động và nội quy lao động. "
                "quy định của người sử dụng lao động phải công khai. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        self.assertEqual(model.restore("nham bao ve lao dong nu"), "nhằm bảo vệ lao động nữ")
        self.assertEqual(
            model.restore("theo noi quy cua nguoi su dung lao dong"),
            "theo nội quy của người sử dụng lao động",
        )

    def test_easy_first_rejects_headless_chopped_islands_and_bag_of_words_3gram(self) -> None:
        """Easy-First không khóa cụm cụt đầu ('báo về việc' từ 'thông báo về việc') hay ghép sai cụm rời ('tình trạng' + 'thai sản')."""
        docs = [
            (
                "thông báo về việc tuyển dụng. thông báo về việc nghỉ hưu. thông báo kịp thời. "
                "bảo vệ quyền lợi. và bảo vệ tài sản. tìm kiếm việc làm. giải quyết việc làm. "
                "duy trì ổn định. và duy trì hoạt động. hưởng lương theo ngạch. hưởng lương cơ bản. "
                "phù hợp quy định. phù hợp thực tế. tình trạng hôn nhân. tình trạng sức khỏe. "
                "chế độ thai sản. nghỉ thai sản. trạng thái hoạt động. trạng thái bình thường. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        self.assertEqual(model.restore("tinh trang thai san"), "tình trạng thai sản")
        self.assertEqual(model.restore("duy tri, bao ve viec lam"), "duy trì, bảo vệ việc làm")
        self.assertEqual(model.restore("va huong luong phu hop"), "và hưởng lương phù hợp")

    def test_easy_first_boundary_compound_and_2gram_preservation(self) -> None:
        """Không nhảy cóc qua cụm cụt trong _match_certain_kb_span và không khóa đảo làm đứt từ ghép biên hai đầu."""
        docs = [
            (
                "trên cơ sở đó thực hiện. trên cơ sở thỏa thuận. trên có ghi rõ. "
                "số thuế phải nộp. số thuế thu nhập. không trên cơ sở thuê mướn. "
                "thuê mướn bằng hợp đồng lao động. người mượn bằng cấp. "
                "trao đổi với người lao động và tổ chức đại diện. "
                "trao đổi trực tiếp. đối với người lao động làm việc. "
            )
            * 6
        ]
        model = Factotum().fit(docs)
        self.assertEqual(
            model.restore("khong tren co so thue muon bang hop dong lao dong"),
            "không trên cơ sở thuê mướn bằng hợp đồng lao động",
        )
        self.assertEqual(
            model.restore("b) trao doi voi nguoi lao dong va to chuc dai dien"),
            "b) trao đổi với người lao động và tổ chức đại diện",
        )

        model_path = Path(__file__).resolve().parent.parent / "output" / "factotum_law.ftm"
        if model_path.is_file():
            law_model = Factotum.load(model_path)
            self.assertIn(
                "không trên cơ sở thuê mướn bằng hợp đồng lao động",
                law_model.restore("khong tren co so thue muon bang hop dong lao dong"),
            )
            self.assertEqual(
                law_model.restore("b) trao doi voi nguoi lao dong va to chuc dai dien"),
                "b) trao đổi với người lao động và tổ chức đại diện",
            )
            self.assertEqual(law_model.restore("tinh trang thai san"), "tình trạng thai sản")
            self.assertEqual(law_model.restore("xuat phat tu yeu cau"), "xuất phát từ yêu cầu")
            self.assertEqual(law_model.restore("xac lap qua doi thoai"), "xác lập qua đối thoại")
            self.assertEqual(law_model.restore("de bi ton thuong"), "dễ bị tổn thương")
            self.assertEqual(
                law_model.restore("va cac hanh vi duy tri, bao ve viec lam cho nguoi lao dong"),
                "và các hành vi duy trì, bảo vệ việc làm cho người lao động",
            )
            self.assertEqual(
                law_model.restore("b) huong luong phu hop voi trinh do, ky nang nghe"),
                "b) hưởng lương phù hợp với trình độ, kỹ năng nghề",
            )


if __name__ == "__main__":
    unittest.main()
