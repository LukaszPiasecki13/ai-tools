---
id: <unikalny-slug>
status: current
type: <fact|decision|reference|mixed>
scope: <np. backend/telemetry>
last_reviewed: <YYYY-MM-DD>
# applies_to tylko dla L2 (kontrakty) - włącza wykrywanie rozjazdu doc<->kod.
# Usuń, jeśli dokument nie opisuje konkretnego fragmentu kodu (L3, L4).
applies_to:
  - <glob/kodu/**>
---

<!--
Jeden szablon dla trzech warstw operacyjnych — L2 (kontrakty), L3 (pamięć
robocza), L4 (dowody). Nie jest to skrót jakości: różnią się wymaganymi
polami front-matter (patrz komentarze wyżej i METADATA.md) i tym, na co
kładziesz nacisk w treści — nie strukturą pliku.

Dedykowane szablony mają pierwszeństwo: CONTEXT, adr, KNOWLEDGE-MAP (własna
forma) oraz module, procedure, troubleshooting (szkielety typów, STYLE.md §2).
Ten plik jest dla reszty: kontrakt API, referencja sprzętowa, specyfikacja
zadania, notatka z badania, eksperyment. Treść L2 pisz wg STYLE.md (suche
fakty, stan obecny); L3 i L4 mogą opisywać zamiar i datowany dowód. Jeśli po kilku użyciach ten sam kształt sekcji powtarza się
w kółko dla jednego typu dokumentu, to jest sygnał, żeby wydzielić dla niego
osobny szablon — nie zanim to się stanie.

Test kontrolny tytułu: to PYTANIE, na które dokument odpowiada, nie temat.
„Jak działa provisioning urządzenia?" zamiast „Provisioning".
-->

# <Tytuł>

<!-- Jedno zdanie: na jakie pytanie odpowiada dokument. Bez wstępu i motywacji. -->

## Kontekst

<!--
Tylko L3/L4: co wywołało zadanie albo badanie. Dla L2 sekcję usuń — zakres
mieści się w zdaniu pod tytułem, a uzasadnienie wyboru to link do ADR.
-->

## <Właściwa treść — nazwij sekcję pytaniem, na które odpowiada>

<!--
To jest serce dokumentu i jedyna część, którą naprawdę projektujesz sam.
Podpowiedzi wg warstwy — wybierz to, co pasuje, zignoruj resztę:

L2 (kontrakt / moduł / interfejs):
  • Co to gwarantuje, czego NIE gwarantuje
  • Niezmienniki — warunki, które muszą być prawdą, a kod ich nie wymusza
  • Publiczny interfejs z linkiem do kodu: [`plik.py#L42`](../../src/plik.py#L42)
  • Uzasadnienie wyboru — wyłącznie link do ADR, bez akapitu

L3 (specyfikacja zadania / plan / brief):
  • W zakresie / poza zakresem — obie listy, nie tylko pierwsza
  • Decyzje już podjęte, o które wykonawca nie pyta
  • Definicja ukończenia — warunki sprawdzalne, nie „działa poprawnie"

L4 (badanie / dowód / analiza):
  • Ustalenia, każde z przypisem do źródła i datą źródła
  • Luki i niepewności — czego nie wiadomo i dlaczego
  • Wnioski WYRAŹNIE oddzielone od ustaleń, z jawnym „co dalej"
    (ADR / kolejne badanie / świadome odłożenie)
-->

## Otwarte punkty / znane ograniczenia

<!--
Co jest niedokończone albo niepewne w chwili `last_reviewed`. Gdy nic — usuń
sekcję (STYLE.md S9), ale najpierw faktycznie poszukaj.
-->

## Powiązania

<!-- Linki do dokumentów, kodu, ADR. Nie kopiuj treści — tylko odsyłacz. -->
