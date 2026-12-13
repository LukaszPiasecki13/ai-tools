#!/usr/bin/env python3
"""Testy walidatora bazy wiedzy.

Bez zależności zewnętrznych - `python3 -m unittest discover -s <katalog>` albo
`python3 test_kb_validate.py`. Pokrywają reguły, które łatwo "naprawić" w złą
stronę, przede wszystkim zgodność kotwic z zachowaniem GitHuba.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import kb_validate as kb  # noqa: E402

FRONT_MATTER = """---
id: {id}
status: {status}
type: fact
scope: test
last_reviewed: {last_reviewed}
---
"""


def doc(doc_id: str, status: str = "current", last_reviewed: str = "2026-06-01") -> str:
    return FRONT_MATTER.format(id=doc_id, status=status, last_reviewed=last_reviewed)


class TestSlugify(unittest.TestCase):
    """Kotwice muszą odpowiadać temu, co generuje GitHub i generatory spisów treści."""

    def test_nie_zwija_kolejnych_myslnikow(self) -> None:
        # Regresja: usunięty dwukropek i em-dash zostawiają dwie spacje -> dwa myślniki.
        self.assertEqual(
            kb.slugify("Część 3: Analiza Techniczna — Architektura"),
            "część-3-analiza-techniczna--architektura",
        )
        self.assertEqual(kb.slugify("4.1. Model biznesowy — przychody"), "41-model-biznesowy--przychody")

    def test_zachowuje_tresc_kodu_inline(self) -> None:
        self.assertEqual(kb.slugify("5.3. Wiring — `dependencies.py`"), "53-wiring--dependenciespy")
        self.assertEqual(kb.slugify("4.1. `core`"), "41-core")

    def test_polskie_znaki_zostaja(self) -> None:
        self.assertEqual(kb.slugify("Zależności cykliczne"), "zależności-cykliczne")

    def test_emoji_nie_zostawia_koncowego_myslnika(self) -> None:
        self.assertEqual(kb.slugify("1. Stan wyjściowy (Etapy 1–4) ✅"), "1-stan-wyjściowy-etapy-14")


class TestFrontMatter(unittest.TestCase):
    def test_lista_blokowa_i_inline(self) -> None:
        meta, _ = kb.parse_front_matter("---\na:\n  - x\n  - y\nb: [p, q]\nc: null\n---\ntreść\n")
        assert meta is not None
        self.assertEqual(meta["a"], ["x", "y"])
        self.assertEqual(meta["b"], ["p", "q"])
        self.assertIsNone(meta["c"])

    def test_wartosc_z_dwukropkiem_i_cudzyslowem(self) -> None:
        meta, body = kb.parse_front_matter('---\ntitle: "Moduł: telemetria"\n---\n# Nagłówek\n')
        assert meta is not None
        self.assertEqual(meta["title"], "Moduł: telemetria")
        self.assertTrue(body.startswith("# Nagłówek"))

    def test_brak_front_matter(self) -> None:
        meta, body = kb.parse_front_matter("# Bez metadanych\n")
        self.assertIsNone(meta)
        self.assertEqual(body, "# Bez metadanych\n")


class TestAddMonths(unittest.TestCase):
    def test_przechodzi_przez_koniec_roku(self) -> None:
        self.assertEqual(kb.add_months(date(2026, 11, 15), 6), date(2027, 5, 15))

    def test_przycina_koniec_miesiaca(self) -> None:
        # 31 stycznia + 1 mies. -> luty nie ma 31 dni.
        self.assertEqual(kb.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))


class TestGlob(unittest.TestCase):
    def test_gwiazdka_gwiazdka_lapie_pliki(self) -> None:
        # `src/**` w stylu gita oznacza pliki, nie tylko katalogi.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src" / "mod").mkdir(parents=True)
            (root / "src" / "mod" / "a.py").write_text("x", encoding="utf-8")
            self.assertEqual(len(kb.expand_glob(root, "src/**")), 1)
            self.assertEqual(len(kb.expand_glob(root, "src/**/*.py")), 1)


class TestRegulyNaRepo(unittest.TestCase):
    """Testy end-to-end na tymczasowym repozytorium."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs").mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, capture_output=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_validator(self) -> list[kb.Diagnostic]:
        _, diags = kb.run(self.root, ["docs"], "docs/00_KNOWLEDGE-MAP.md", date(2026, 6, 1))
        return diags

    def codes(self) -> list[str]:
        return [d.code for d in self.run_validator()]

    def test_exclude_pomija_plik_bez_front_matter(self) -> None:
        (self.root / "docs" / "notes.md").write_text("# luzna notatka\n", encoding="utf-8")
        self.assertIn("E001", self.codes())
        _, diags = kb.run(
            self.root, ["docs"], "docs/00_KNOWLEDGE-MAP.md", date(2026, 6, 1), exclude=("docs/notes.md",)
        )
        self.assertEqual([d.code for d in diags], [])

    def test_poprawny_dokument_bez_uwag(self) -> None:
        (self.root / "docs" / "a.md").write_text(doc("a") + "# A\n", encoding="utf-8")
        self.assertEqual(self.codes(), [])

    def test_brak_front_matter(self) -> None:
        (self.root / "docs" / "a.md").write_text("# A\n", encoding="utf-8")
        self.assertIn("E001", self.codes())

    def test_brak_wymaganego_pola(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            "---\nid: a\nstatus: current\ntype: fact\nlast_reviewed: 2026-06-01\n---\n# A\n", encoding="utf-8"
        )
        self.assertIn("E002", self.codes())

    def test_martwy_link_i_zywa_kotwica(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a") + "# A\n## Sekcja B\n[żywa](#sekcja-b) [martwa](./brak.md)\n", encoding="utf-8"
        )
        codes = self.codes()
        self.assertIn("E005", codes)
        self.assertNotIn("E006", codes)

    def test_link_w_bloku_kodu_ignorowany(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a") + "# A\n```md\n[przykład](./nie-istnieje.md)\n```\n", encoding="utf-8"
        )
        self.assertNotIn("E005", self.codes())

    def test_duplikat_id(self) -> None:
        (self.root / "docs" / "a.md").write_text(doc("x") + "# A\n", encoding="utf-8")
        (self.root / "docs" / "b.md").write_text(doc("x") + "# B\n", encoding="utf-8")
        self.assertIn("E004", self.codes())

    def test_nieznany_status(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a").replace("status: current", "status: archived") + "# A\n", encoding="utf-8"
        )
        self.assertIn("E003", self.codes())

    def test_draft_pomija_przeterminowanie(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a", status="draft", last_reviewed="2020-01-01") + "# A\n", encoding="utf-8"
        )
        self.assertNotIn("W101", self.codes())

    def test_przeterminowanie_to_ostrzezenie(self) -> None:
        (self.root / "docs" / "a.md").write_text(doc("a", last_reviewed="2020-01-01") + "# A\n", encoding="utf-8")
        codes = self.codes()
        self.assertIn("W101", codes)
        self.assertFalse([c for c in codes if c.startswith("E")])

    def test_twardy_limit_rozmiaru(self) -> None:
        (self.root / "docs" / "a.md").write_text(doc("a") + "# A\n" + "x\n" * 900, encoding="utf-8")
        self.assertIn("E008", self.codes())

    def test_wpis_kb_ze_szkieletem_bez_uwag(self) -> None:
        kb_dir = self.root / "docs" / "knowledge_base"
        kb_dir.mkdir()
        (kb_dir / "a.md").write_text(
            doc("kb-a") + "# Objaw\n## Objaw\nx\n## Przyczyna\nx\n## Rozwiązanie\nx\n## Źródła\nx\n",
            encoding="utf-8",
        )
        self.assertNotIn("W106", self.codes())

    def test_wpis_kb_bez_wymaganej_sekcji(self) -> None:
        kb_dir = self.root / "docs" / "knowledge_base"
        kb_dir.mkdir()
        (kb_dir / "a.md").write_text(doc("kb-a") + "# A\n## Objaw\nx\n## Rozwiązanie\nx\n", encoding="utf-8")
        diags = [d for d in self.run_validator() if d.code == "W106"]
        self.assertEqual(len(diags), 1)
        self.assertIn("Źródła", diags[0].message)

    def test_wpis_kb_zla_kolejnosc_sekcji(self) -> None:
        kb_dir = self.root / "docs" / "knowledge_base"
        kb_dir.mkdir()
        (kb_dir / "a.md").write_text(
            doc("kb-a") + "# A\n## Rozwiązanie\nx\n## Objaw\nx\n## Źródła\nx\n", encoding="utf-8"
        )
        self.assertIn("W106", self.codes())

    def test_readme_kb_poza_szkieletem(self) -> None:
        kb_dir = self.root / "docs" / "knowledge_base"
        kb_dir.mkdir()
        (kb_dir / "README.md").write_text(doc("kb-readme") + "# Baza\n", encoding="utf-8")
        self.assertNotIn("W106", self.codes())

    def test_zwrot_o_historii_to_ostrzezenie(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a") + "# A\nPo poprawce moduł działa. Ważna korekta: adres.\n", encoding="utf-8"
        )
        diags = [d for d in self.run_validator() if d.code == "W107"]
        self.assertEqual(len(diags), 1)
        self.assertFalse(diags[0].is_error)

    def test_zwykle_wczesniej_nie_jest_historia(self) -> None:
        (self.root / "docs" / "a.md").write_text(
            doc("a") + "# A\nUruchom generator wcześniej niż testy.\n", encoding="utf-8"
        )
        self.assertNotIn("W107", self.codes())

    def test_historia_w_adr_dozwolona(self) -> None:
        adr_dir = self.root / "docs" / "adr"
        adr_dir.mkdir()
        (adr_dir / "0001-a.md").write_text(
            doc("adr-0001", status="Accepted").replace("type: fact", "type: decision")
            + "# A\nPierwotnie rozważano inny wariant.\n",
            encoding="utf-8",
        )
        self.assertNotIn("W107", self.codes())

    def adr(self, body: str, name: str = "0001-a.md", folder: str = "adr") -> None:
        adr_dir = self.root / "docs" / folder
        adr_dir.mkdir(exist_ok=True)
        meta = doc("adr-0001", status="Accepted").replace("type: fact", "type: decision")
        (adr_dir / name).write_text(meta + body, encoding="utf-8")

    def test_rekord_ze_szkieletem_bez_uwag(self) -> None:
        self.adr("# Decyzja X\n## Kontekst\nx\n## Decyzja\nx\n## Rozpatrywane alternatywy\nx\n## Konsekwencje\nx\n")
        codes = self.codes()
        self.assertNotIn("W108", codes)
        self.assertNotIn("W109", codes)

    def test_rekord_bez_alternatyw(self) -> None:
        self.adr("# Decyzja X\n## Kontekst\nx\n## Decyzja\nx\n## Konsekwencje\nx\n")
        diags = [d for d in self.run_validator() if d.code == "W108"]
        self.assertEqual(len(diags), 1)
        self.assertIn("Rozpatrywane alternatywy", diags[0].message)

    def test_rekord_z_sekcja_status(self) -> None:
        self.adr("# X\n## Status\nAccepted\n## Kontekst\nx\n## Decyzja\nx\n"
                 "## Rozpatrywane alternatywy\nx\n## Konsekwencje\nx\n")
        self.assertIn("W108", self.codes())

    def test_bdr_tez_jest_rekordem(self) -> None:
        self.adr("# X\n## Decyzja\nx\n", folder="bdr")
        self.assertIn("W108", self.codes())

    def test_rozwlekly_rekord_to_ostrzezenie(self) -> None:
        long_line = "Długie zdanie o szczegółach wykonawczych. " * 200
        self.adr("# X\n## Kontekst\n" + long_line + "\n## Decyzja\nx\n## Rozpatrywane alternatywy\nx\n"
                 "## Konsekwencje\nx\n")
        diags = [d for d in self.run_validator() if d.code == "W109"]
        self.assertEqual(len(diags), 1)
        self.assertFalse(diags[0].is_error)

    def test_zwykly_dokument_nie_jest_rekordem(self) -> None:
        (self.root / "docs" / "a.md").write_text(doc("a") + "# A\n", encoding="utf-8")
        codes = self.codes()
        self.assertNotIn("W108", codes)
        self.assertNotIn("W109", codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
