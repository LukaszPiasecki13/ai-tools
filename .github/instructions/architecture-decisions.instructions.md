---
name: architecture-decisions
description: Niezmienniki rekordów decyzji (ADR techniczne, BDR biznesowe). Ładowane przy pracy w docs/**/adr/ i docs/**/bdr/. Szkielet, limity zwięzłości i procedura żyją w skillu adr.
applyTo: docs/**/adr/**/*.md,docs/**/bdr/**/*.md,**/adr-*.md
---

<!-- GENERATED FILE - DO NOT EDIT.
     Source: rules/architecture-decisions.md
     Regenerate: python scripts/sync_copilot.py -->

# Rekordy decyzji (ADR / BDR)

**Przed napisaniem, zmianą albo skróceniem ADR lub BDR wywołaj skill `adr`.** Tam są kryteria
„czy to rekord”, szkielet sekcji z limitami, to, co nie wchodzi do rekordu, i procedura.

Niezmienniki, które obowiązują zawsze:

1. **Miejsce i numer.** Techniczne: `docs/technical/adr/NNNN-slug.md` (`ADR-NNNN`), biznesowe:
   `docs/business/bdr/NNNN-slug.md` (`BDR-NNNN`). Istniejący układ repo wygrywa. Numeracja osobna
   per katalog, 4 cyfry, nigdy ponownie. W tekście zawsze z prefiksem.
2. **Status w front-matterze** (`status: Proposed | Accepted`, `type: decision`). Agent pisze `Proposed`;
   `Accepted` ustawia człowiek. Brak sekcji `## Status`, brak statusów `Deprecated`/`Superseded`.
3. **Sekcje wymagane:** `## Kontekst`, `## Decyzja`, `## Rozpatrywane alternatywy`, `## Konsekwencje`;
   `## Notatki` opcjonalna.
4. **Zwięźle.** Rekord zapisuje wybór, alternatywy i cenę; szczegóły wykonawcze (stałe, nazwy funkcji,
   sekwencje, tabele pól) żyją w dokumencie modułu i są linkowane. Cel ≤ 60 linii i ≤ 4 KB.
5. **Nie odwracasz decyzji edycją.** Nowy rekord z `Zastępuje ADR-NNNN`, w starym `Zastąpiony przez
   ADR-NNNN` w `## Notatki`. Sprostowanie faktu bez zmiany decyzji: popraw i dopisz
   `Sprostowano YYYY-MM-DD: …` w `## Notatki`.
