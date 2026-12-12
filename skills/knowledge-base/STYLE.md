# Styl: suche fakty, stały szkielet

Jak pisać treść dokumentu, który czyta agent. [ARCHITECTURE.md](./ARCHITECTURE.md) mówi, *gdzie*
coś leży; ten plik mówi, *jak* to zapisać. Każde zdanie kosztuje tokeny przy każdym odczycie,
więc zdanie, które nie zmienia decyzji czytelnika, jest do usunięcia.

Podstawa: [Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
(najmniejszy zbiór tokenów o wysokim sygnale), [Diátaxis — reference](https://diataxis.fr/reference/)
(opis neutralny, uporządkowany jak produkt), [KCS v6](https://library.serviceinnovation.org/KCS/KCS_v6/KCS_v6_Practices_Guide/030/030/020/010)
(artykuł problemu: objaw, środowisko, przyczyna, rozwiązanie), [MADR](https://adr.github.io/madr/)
(alternatywy i uzasadnienie mieszkają w rekordzie decyzji — podstawa S3).

## 1. Zasady pisania

| # | Zasada | Zamiast | Pisz |
|---|---|---|---|
| S1 | **Stan obecny, czas teraźniejszy.** Historia zmian żyje w gicie. | „Wcześniej X, po poprawce Y", „Ważna korekta", „pierwotna rada była błędna" | „Y." |
| S2 | **Bez narracji.** Bez wstępu, motywacji, podsumowania, morału. | „Urządzenie pracuje bez nadzoru, więc musi samo…" | tabela mechanizmów |
| S3 | **„Dlaczego" mieszka w ADR.** Dokument L2 mówi, *co jest*, i linkuje ADR jednym odsyłaczem. | akapit uzasadnienia | „Decyzja: ADR-0021." |
| S4 | **Forma: tabela > lista > zdanie.** Jeden fakt na punkt. | akapit z pięcioma faktami | pięć wierszy |
| S5 | **Konkret.** Ścieżka z linią, symbol, wartość z jednostką, komenda. | „kilka sekund", „zwykle" | „15 s (`platformio.ini:19`)" |
| S6 | **Jeden fakt, jedno miejsce.** Gdzie indziej link `plik.md#kotwica`. | kopia tabeli z innego dokumentu | link |
| S7 | **Niepewność jawnie.** | fakt bez źródła | `> **[HIPOTEZA]** … Podstawa: …` |
| S8 | **Kod tylko gdy niezbędny.** Fragment ≤ 10 linii; kod z repo linkujesz, nie kopiujesz. | 40 linii `main.cpp` | link do `main.cpp#L191` |
| S9 | **Stały szkielet wg typu** (§2). Kolejność sekcji stała; sekcja bez treści znika, nie zostaje pusta. | układ wymyślony per dokument | szkielet typu |

Wyjątki od S1: **ADR** (zapis decyzji z chwili jej podjęcia; zmiana tylko nowym ADR-em),
**L3** (plan opisuje zamiar, nie stan)
i **L4** (datowany dowód, append-only). S2–S9 obowiązują wszystkie warstwy.

Walidator zgłasza wąski zestaw takich zwrotów jako `W107`, a brak sekcji szkieletu wpisu KB jako `W106`
(ostrzeżenia, nie blokada). Wskaźniki tekstu do usunięcia w przeglądzie: *wcześniej, pierwotnie,
dawniej, poprzednia wersja, po poprawce, okazało się, warto pamiętać, należy zauważyć, jak
wspomniano, w tym dokumencie opisujemy, podsumowując*.

## 2. Typy dokumentów i ich szkielety

| Typ | Odpowiada na | Gdzie | Szablon |
|---|---|---|---|
| Moduł / komponent (L2) | Jak zbudowany jest ten fragment systemu? | `docs/technical/<obszar>/` | [`module`](./templates/module.template.md) |
| Procedura (L2) | Jak wykonać tę czynność? | `docs/technical/<obszar>/` | [`procedure`](./templates/procedure.template.md) |
| Problem rozwiązany (KB) | Dlaczego to się tak zachowuje i jak to naprawić? | `docs/knowledge_base/<obszar>/` | [`troubleshooting`](./templates/troubleshooting.template.md) |
| Decyzja (ADR/BDR) | Dlaczego wybraliśmy X? | wg skilla `adr` | [`adr`](./templates/adr.template.md) + skill `adr` |
| Słownik | Jak to nazywamy? | `CONTEXT.md` | [`CONTEXT`](./templates/CONTEXT.template.md) |
| Punkt wejścia | Gdzie to jest? | `docs/00_KNOWLEDGE-MAP.md` | [`KNOWLEDGE-MAP`](./templates/KNOWLEDGE-MAP.template.md) |
| Inne (referencja sprzętowa, kontrakt, badanie, plan) | — | wg warstwy | [`generic`](./templates/generic.template.md) |

Szkielety w skrócie (pełna instrukcja w szablonie):

```text
module:          Zakres · Struktura · Interfejs · Zachowanie i niezmienniki · Konfiguracja · Testy · Ograniczenia · Powiązania
procedure:       Kiedy · Wymagania · Kroki · Weryfikacja · Typowe błędy
troubleshooting: Objaw · Środowisko · Przyczyna · Rozwiązanie · Weryfikacja · Zapobieganie · Źródła
```

Istniejący dokument z numerowanymi nagłówkami (`## 3. Interfejs`), których kotwice linkują
inne dokumenty: przenumerowanie albo zmiana kolejności tylko w commicie, który naprawia
wszystkie linki ([ARCHITECTURE.md](./ARCHITECTURE.md) §3); bez tego zostaw kolejność i numery,
a brakujące sekcje szkieletu dopisz na końcu. Limity rozmiaru: [ARCHITECTURE.md](./ARCHITECTURE.md) §3.

## 3. Test przed zapisaniem

- [ ] Każde zdanie opisuje stan obecny; żadnego „wcześniej/pierwotnie/po poprawce".
- [ ] Usunięcie dowolnego akapitu zmieniłoby decyzję czytelnika. Jeśli nie, akapit znika.
- [ ] Uzasadnienie wyboru jest linkiem do ADR, nie akapitem.
- [ ] Sekcje w kolejności szkieletu typu; brak pustych sekcji.
- [ ] Każda wartość ma jednostkę, każde twierdzenie o kodzie ma ścieżkę.
- [ ] `last_reviewed` podbite tylko, jeśli treść sprawdzono wobec kodu/sprzętu (nie za samą redakcję).
