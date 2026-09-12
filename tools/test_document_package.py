import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from tools.document_package import DocumentPackage


class DocumentPackageTests(unittest.TestCase):
    def test_registered_issuer_metadata_applies_to_every_document_modality(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            registry_path = root / "corpus_registry.v1.json"
            root.mkdir(parents=True)
            registry_path.write_text(
                '{"schema_version":1,"issuers":[{"entity_id":"SZSE-000001",'
                '"name":"平安银行","ticker":"000001.SZ","aliases":[],'
                '"role":"research_target"}]}',
                encoding="utf-8",
            )
            workbook_path = root / "06_price_data" / "平安银行_估值数据.xlsx"
            workbook_path.parent.mkdir(parents=True)
            workbook = Workbook()
            workbook.active.append(["期间", "PE"])
            workbook.active.append([2025, 6.5])
            workbook.save(workbook_path)
            package_path = Path(tmp) / "document-package.json"

            package = DocumentPackage.from_directory(
                root,
                include_directories=("06_price_data",),
            )
            package.save(package_path)

            self.assertEqual(package.documents[0].issuer, "平安银行")
            self.assertEqual(package.elements[0].issuer, "平安银行")

            registry_path.write_text(
                registry_path.read_text(encoding="utf-8").replace("平安银行", "平安银行股份"),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "公司注册表已变化"):
                DocumentPackage.load(package_path, root)

    def test_directory_becomes_a_source_located_multimodal_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            workbook_path = root / "06_price_data" / "云南锗业_锗价格.xlsx"
            workbook_path.parent.mkdir(parents=True)
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "年度价格"
            sheet.append(["期间", "锗价格（元/千克）"])
            sheet.append([2024, 1725.0])
            sheet.append([2025, 1850.5])
            workbook.save(workbook_path)

            package = DocumentPackage.from_directory(
                root,
                include_directories=("06_price_data",),
            )

        self.assertEqual(package.schema_version, 1)
        self.assertEqual(len(package.documents), 1)
        self.assertEqual(package.documents[0].source_path, "06_price_data/云南锗业_锗价格.xlsx")
        self.assertEqual(package.documents[0].status, "indexed")
        self.assertEqual(len(package.documents[0].document_sha256), 64)
        self.assertEqual(len(package.elements), 1)
        table = package.elements[0]
        self.assertEqual(table.kind, "table")
        self.assertEqual(table.sheet, "年度价格")
        self.assertEqual(table.cell_range, "A1:B3")
        self.assertEqual(table.locator, "工作表：年度价格；单元格：A1:B3")
        self.assertIn("2025 | 1850.5", table.text)

    def test_package_round_trip_preserves_evidence_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            source = root / "07_policy" / "锗出口政策.md"
            source.parent.mkdir(parents=True)
            source.write_text("# 出口许可\n\n锗相关物项实施出口许可管理。\n", encoding="utf-8")
            package_path = Path(tmp) / "document-package.json"

            built = DocumentPackage.from_directory(
                root,
                include_directories=("07_policy",),
            )
            built.save(package_path)
            loaded = DocumentPackage.load(package_path, root)

        self.assertEqual(loaded.corpus_fingerprint, built.corpus_fingerprint)
        self.assertEqual(loaded.elements[0].element_id, built.elements[0].element_id)
        self.assertEqual(loaded.elements[0].locator, "章节：出口许可")
        self.assertEqual(loaded.elements[0].kind, "text")

    def test_verified_ocr_sidecar_indexes_an_image_and_participates_in_staleness_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            image_path = root / "09_images" / "锗价趋势.png"
            image_path.parent.mkdir(parents=True)
            image_path.write_bytes(b"not-a-real-png-needed-for-sidecar-contract")
            sidecar = image_path.with_suffix(".png.ocr.txt")
            sidecar.write_text("锗价（元/千克） 2024 2025 上升", encoding="utf-8")
            package_path = Path(tmp) / "document-package.json"

            package = DocumentPackage.from_directory(
                root,
                include_directories=("09_images",),
            )
            package.save(package_path)

            self.assertEqual(len(package.documents), 1)
            self.assertEqual(package.documents[0].status, "indexed")
            self.assertEqual(package.documents[0].parser, "verified-ocr-sidecar-v1")
            self.assertEqual(package.documents[0].auxiliary_path, "09_images/锗价趋势.png.ocr.txt")
            self.assertEqual(package.elements[0].kind, "image")
            self.assertIn("锗价", package.elements[0].text)

            sidecar.write_text("文字识别结果已变化", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "文档包已过期"):
                DocumentPackage.load(package_path, root)


if __name__ == "__main__":
    unittest.main()
