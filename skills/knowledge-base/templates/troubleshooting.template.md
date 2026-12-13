---
id: kb-<english-slug>
status: current
type: fact
scope: <obszar>/<temat>
last_reviewed: <YYYY-MM-DD>
# applies_to: kod, którego dotyczy rozwiązanie (włącza wykrywanie rozjazdu doc<->kod).
applies_to:
  - <glob/kodu/**>
---

<!--
Jeden rozwiązany problem = jeden plik. Struktura wg KCS (Issue · Environment · Cause ·
Resolution). Kolejność sekcji jest stała; sekcję bez treści usuń. Pisz wg STYLE.md:
stan obecny, bez historii diagnozy („najpierw myśleliśmy…", „Ważna korekta").
Błędna hipoteza ma wartość tylko jako fakt negatywny — wtedy idzie do „Przyczyna"
jako „Nie jest przyczyną: X (sprawdzone: …)".

Tytuł: objaw słowami, jakimi go zobaczy następna osoba (komunikat błędu, obserwacja),
nie nazwa rozwiązania. Nazwa pliku: kebab-case objawu.

Limit rozmiaru: ARCHITECTURE.md §3 (wpis knowledge_base). Dłuższy wpis to zwykle dwa problemy
albo dokumentacja L2 w przebraniu.
-->

# <Objaw: dokładny komunikat albo obserwacja>

## Objaw

<!-- Co widać. Dokładny tekst błędu/logu w `code`, wartości z jednostką. 1–5 punktów. -->

## Środowisko

<!-- Gdzie występuje: sprzęt, wersje, konfiguracja, warunek wyzwalający. Tabela albo lista. -->

## Przyczyna

<!-- Mechanizm, jednym-trzema punktami. Kilka niezależnych przyczyn → lista numerowana,
każda z rozpoznaniem („rozpoznasz po: …"). Nieznana przyczyna → sekcję pomiń, nie zgaduj. -->

## Rozwiązanie

<!-- Kroki do wykonania: polecenie, zmiana w pliku (ścieżka:linia), ustawienie. Numerowane. -->

## Weryfikacja

<!-- Jak potwierdzić, że działa: komenda, oczekiwany wynik, wartość. -->

## Zapobieganie

<!-- Opcjonalnie. 1–3 punkty reguły ogólnej, wykraczającej poza ten przypadek. -->

## Źródła

<!-- Pomiar na sprzęcie (data), plik kodu, commit, dokumentacja producenta (URL), dokument L2. -->
