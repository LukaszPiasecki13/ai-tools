---
id: <obszar>-<english-slug>
status: current
type: fact
scope: <obszar>/<moduł>
last_reviewed: <YYYY-MM-DD>
applies_to:
  - <glob/kodu/modułu/**>
---

<!--
Opis zbudowanego modułu / komponentu / podsystemu (L2). Stan obecny, weryfikowalny wobec
kodu. Pisz wg STYLE.md: tabele i listy, każde twierdzenie z linkiem do kodu, „dlaczego"
tylko jako link do ADR. Kolejność sekcji stała; sekcję bez treści usuń.
Numeracja nagłówków (`## 1. Zakres`) dozwolona, gdy inne dokumenty linkują kotwice.
Limit rozmiaru: ARCHITECTURE.md §3 (dokument L2); powyżej podziel po granicy odpowiedzialności.
-->

# <Nazwa modułu>

## Zakres

<!-- 1–3 zdania: za co moduł odpowiada i czego NIE robi. Kod: link do katalogu.
Decyzje: lista linków do ADR. -->

## Struktura

<!-- Model danych (tabele, encje, kluczowe pola i ograniczenia), pliki/klasy i ich role.
Tabela: element · rola · kluczowe własności. -->

## Interfejs

<!-- Co moduł wystawia: endpointy (metoda, ścieżka, uprawnienie), funkcje publiczne,
komendy, zdarzenia, piny. Tabela. -->

## Zachowanie i niezmienniki

<!-- Reguły, które kod realizuje i które muszą zostać prawdą. Jeden punkt = jedna reguła,
z linkiem do kodu albo testu, który ją utrwala. -->

## Konfiguracja

<!-- Stałe, zmienne środowiskowe, flagi budowania: nazwa · wartość · gdzie. -->

## Testy

<!-- Gdzie leżą, co pokrywają, komenda uruchomienia. -->

## Ograniczenia

<!-- Znane braki i to, co świadomie nie jest obsłużone dziś. Bez planów na przyszłość. -->

## Powiązania

<!-- Linki do innych dokumentów L2, CONTEXT.md, procedur. Bez kopiowania treści. -->
