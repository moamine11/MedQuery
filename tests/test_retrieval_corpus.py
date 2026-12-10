import unittest

from retrieval.corpus import load_research_corpus


class _Column:
    def __init__(self, name):
        self.name = name


class _Cursor:
    description = [
        _Column("chunk_id"),
        _Column("source_metadata"),
        _Column("language_tag"),
        _Column("jurisdiction_codes"),
        _Column("specialties"),
        _Column("issuer_name"),
    ]

    def fetchall(self):
        return [
            (1, {"document_type": "clinical_guideline", "authority": "WHO"}, "fr", ["DZ"], ["Cardiology"], "WHO")
        ]


class _Connection:
    def execute(self, _sql):
        return _Cursor()


class CorpusLoaderTests(unittest.TestCase):
    def test_requires_explicit_research_only(self):
        with self.assertRaises(PermissionError):
            load_research_corpus(_Connection())

    def test_flattens_common_metadata_and_preserves_source_metadata(self):
        rows = load_research_corpus(_Connection(), allow_research_only=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["document_type"], "clinical_guideline")
        self.assertEqual(rows[0]["authority"], "WHO")
        self.assertEqual(rows[0]["document_language"], "fr")
        self.assertEqual(rows[0]["jurisdiction"], ["DZ"])
        self.assertEqual(rows[0]["specialty"], ["Cardiology"])
        self.assertEqual(rows[0]["source_metadata"]["authority"], "WHO")


if __name__ == "__main__":
    unittest.main()
