---
name: adr
description: "Pisanie i zmiana rekordu decyzji: ADR (techniczna) i BDR (biznesowa). Jedno źródło zasad: kiedy decyzja zasługuje na rekord, gdzie leży, numer, front-matter, szkielet sekcji z limitami zwięzłości, co nie wchodzi do rekordu, zastępowanie i sprostowania. Use whenever an agent writes, drafts, edits, shortens, supersedes or reviews an ADR or BDR, when the user says 'zapisz decyzję', 'nowy ADR', 'napisz BDR', 'architecture decision record', 'decyzja biznesowa', or when a design discussion produces a hard-to-reverse choice worth recording."
---

<!-- GENERATED FILE - DO NOT EDIT.
     Source: skills/adr/SKILL.md
     Regenerate: python scripts/sync_copilot.py -->

# ADR / BDR — rekord decyzji

Decyzja do zapisania (gdy podana): $ARGUMENTS

Rekord decyzji odpowiada na jedno pytanie: **co wybraliśmy, zamiast czego i jaką cenę za to płacimy.**
Nie jest specyfikacją ani dziennikiem dyskusji. Agent czyta go w całości przy każdej pracy w danym
obszarze, więc każde zdanie, które nie wiąże, kosztuje.

## 1. Czy to w ogóle rekord decyzji

Piszesz, gdy spełnione są **trzy warunki naraz**:

1. **Trudne do odwrócenia:** zmiana zdania kosztuje realnie (model danych, granica modułów, protokół, dostawca).
2. **Nieoczywiste:** czytelnik za rok zapyta „dlaczego tak?”.
3. **Był realny wybór:** istniała alternatywa odrzucona z konkretnego powodu.

Bez któregoś z warunków: komentarz w kodzie albo dokument modułu (L2). Wybór lokalny, łatwy do
cofnięcia albo wynikający z istniejącej reguły nie dostaje rekordu.

| Rodzaj | Kiedy | Domyślne miejsce | Prefiks |
|---|---|---|---|
| ADR | technika: architektura, dane, bezpieczeństwo, protokoły, narzędzia | `docs/technical/adr/NNNN-slug.md` | `ADR-NNNN` |
| BDR | biznes: zakres produktu, model przychodowy, to, co dostaje klient | `docs/business/bdr/NNNN-slug.md` | `BDR-NNNN` |

Istniejący układ repo wygrywa: przed zapisem zrób glob `docs/**/adr/` i `docs/**/bdr/`. Numeracja jest
osobna w każdym katalogu, 4 cyfry, nigdy nie używasz numeru ponownie. W tekście zawsze z prefiksem
(`ADR-0027`, nie „0027”). Slug w języku dokumentacji repo.

## 2. Front-matter

```yaml
---
id: adr-0027-domain-layer      # bdr-NNNN-... dla BDR; slug po angielsku, stały
status: Proposed               # agent pisze zawsze Proposed; Accepted ustawia człowiek
last_reviewed: YYYY-MM-DD
type: decision
scope: backend/domain
---
```

Nie ma sekcji `## Status` w treści ani statusów `Deprecated`/`Superseded`.

## 3. Szkielet i limity

Szablon: `${CLAUDE_SKILL_DIR}/../knowledge-base/templates/adr.template.md`. Sekcje w tej kolejności,
nagłówki dosłownie jak niżej (walidator sprawdza je jako `W108`).

| Element | Zawiera | Limit |
|---|---|---|
| `# Tytuł` | decyzja jako zdanie oznajmujące („Telemetria trafia do tabeli partycjonowanej po miesiącu”) | 1 zdanie |
| streszczenie | co postanowiono i dlaczego, linki do powiązanych rekordów | 1–2 zdania |
| `## Kontekst` | fakty i ograniczenia, które wymusiły decyzję: liczba z jednostką, źródło (kod, pomiar, regulacja) | ≤ 5 punktów |
| `## Decyzja` | zdanie rozstrzygające + tylko to, co wiąże: granice, zakazy, limity i kody błędów będące kontraktem, kolejność wdrożenia | ≤ 7 punktów, każdy ≤ 2 zdania |
| `## Rozpatrywane alternatywy` | każda: `**Wariant** — odrzucone: konkretny powód` (albo `odłożone: warunek powrotu`) | ≥ 1, każda 1 linia |
| `## Konsekwencje` | w obie strony: co ułatwia, co utrudnia, zaakceptowane ryzyka, co zamyka | ≤ 6 punktów |
| `## Notatki` | opcjonalnie: `Powiązane:`, `Zastępuje ADR-NNNN`, `Zastąpiony przez ADR-NNNN`, `Sprostowano …` | ≤ 5 linii |

**Całość: cel ≤ 60 linii i ≤ 4 KB.** Walidator ostrzega powyżej 6000 B (`W109`) i 80 linii (`W104`);
150 linii to błąd. Rekord, który nie mieści się w limicie, to zwykle dwie decyzje albo specyfikacja
w przebraniu.

## 4. Co nie wchodzi do rekordu

| Treść | Gdzie | W rekordzie |
|---|---|---|
| Stałe, timeouty, nazwy funkcji i plików, układ katalogów, sekwencje kroków, tabele pól i endpointów | dokument modułu (L2) | link `plik.md#sekcja` |
| Etapy wdrożenia, zadania, terminy | plan (L3) | nic albo link |
| Analiza rynku, pomiary, porównania dostawców | dowody (L4) | wniosek + link |
| Przebieg dyskusji, kto co proponował, wcześniejsze wersje rekordu | nigdzie (historia jest w gicie) | nic |
| Treść innego rekordu | tamten rekord | link `ADR-NNNN` |

Wyjątek: wartość, która **jest** decyzją (limit kontraktu współdzielony przez dwa systemy, kod błędu, który
zna druga strona), zostaje w `Decyzja`.

## 5. Styl

- Punkty, nie akapity. Jeden fakt na punkt. Bez wstępów („W tym ADR opisujemy…”) i podsumowań.
- Konkret: liczba z jednostką, nazwa systemu, kod błędu. Bez „zwykle”, „może”, „w przyszłości warto”.
- Nie wymyślasz kontekstu: każdy fakt pochodzi z kodu, rozmowy albo od użytkownika. Brakuje faktu — zapytaj.

## 6. Zmiana istniejącego rekordu

| Sytuacja | Postępowanie |
|---|---|
| Decyzja się zmienia (także częściowo) | nowy rekord; w nowym `Zastępuje ADR-NNNN` (albo „zmienia część ADR-NNNN: …”), w starym w `Notatki` `Zastąpiony przez ADR-NNNN`; status starego zostaje |
| Fakt w rekordzie jest nieprawdziwy wobec kodu, decyzja bez zmian | popraw zdanie; w `Notatki`: `Sprostowano YYYY-MM-DD: <co>` |
| Skrócenie, usunięcie powtórzeń lub szczegółów wykonawczych | dozwolone bez zmiany sensu; szczegół przenieś do L2 przed usunięciem; żadna decyzja, alternatywa ani konsekwencja nie znika |
| Status | tylko człowiek przełącza `Proposed` → `Accepted` |

Rekordu nigdy nie edytujesz tak, by odwrócić zapisaną w nim decyzję.

## 7. Procedura

1. Sprawdź trzy warunki (§1). Któregoś brak — powiedz to i nie pisz rekordu.
2. Ustal katalog i następny numer (§1). Grep istniejących rekordów po temacie: zastępujesz albo zmieniasz któryś?
3. Skopiuj szablon, wypełnij front-matter (§2) i sekcje w limitach (§3).
4. Szczegóły wykonawcze zapisz w dokumencie L2 modułu i zlinkuj (§4). Nowe pojęcie → `CONTEXT.md`.
5. Dopisz rekord do mapy wiedzy (`docs/00_KNOWLEDGE-MAP.md`), jeśli repo ją ma.
6. Uruchom walidator bazy wiedzy (`kb_validate.py`, skill `knowledge-base`), jeśli repo go używa.

## 8. Test przed zapisaniem

- [ ] Tytuł to decyzja, nie temat. Streszczenie mówi co i dlaczego.
- [ ] Każdy punkt `Decyzja` wiąże; usunięcie któregoś zmieniłoby to, co wolno zrobić.
- [ ] Każda alternatywa ma konkretny powód odrzucenia.
- [ ] Konsekwencje zawierają koszt, nie tylko zalety.
- [ ] Zero stałych wykonawczych, które nie są kontraktem; zero historii dyskusji.
- [ ] `status: Proposed`, brak sekcji `## Status`, ≤ 60 linii / 4 KB.
