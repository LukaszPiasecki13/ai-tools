---
id: <obszar>-<english-slug>
status: current
type: fact
scope: <obszar>/<procedura>
last_reviewed: <YYYY-MM-DD>
# applies_to: kod, którego dotyczy procedura. Usuń, jeśli procedura nie dotyczy kodu
# (np. czysto sprzętowa) — pusty glob daje ostrzeżenie W105.
applies_to:
  - <glob/kodu/**>
---

<!--
Procedura (runbook / how-to, L2): jak wykonać jedną czynność end-to-end. Tryb rozkazujący,
kroki numerowane, każdy krok sprawdzalny. Pisz wg STYLE.md. Bez tła i uzasadnień —
uzasadnienie to link do ADR albo do dokumentu modułu. Kolejność sekcji stała.
Tytuł: czynność („Dodanie czujnika Modbus"), nie temat.
-->

# <Czynność>

## Kiedy

<!-- Warunek uruchomienia procedury, jednym-dwoma punktami. -->

## Wymagania

<!-- Narzędzia, dostęp, stan wejściowy. Lista. -->

## Kroki

<!-- Numerowane. Każdy: akcja + plik/komenda. Wynik kroku, jeśli nieoczywisty. -->

## Weryfikacja

<!-- Jak potwierdzić sukces: komenda, oczekiwany wynik. -->

## Typowe błędy

<!-- Tabela: objaw · przyczyna · naprawa. Problem wymagający diagnozy → wpis w
docs/knowledge_base/ i tutaj tylko link. -->
