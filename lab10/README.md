# Lab 10 • Studenci vs AI

Wersja z dwoma sklepami HTTP, generatorem zamówień, nową tablicą i pipeline’em Azure ma własną [instrukcję uruchomienia](cloud/README.md). Do lokalnej próby uruchom `Start-Lab10.cmd`.

Poniższa instrukcja opisuje wcześniejszy symulator.

Lokalny symulator diagnozowania awarii dla prowadzącego. Dwa egzemplarze sklepu w pamięci wykonują niezależne testy na tych samych danych. Każda strona może zmieniać tylko własne ustawienia. Poprawną zmianę zalicza test w symulatorze. Kod źródłowy, pliki konfiguracyjne i zasoby Azure pozostają bez zmian.

![Tablica podczas treningu](tablica.png)

## Uruchomienie na Windows

1. Uruchom `Start-Lab10.cmd --classic` albo `python -B race.py --open`. Wystarczy Python 3.10+ bez dodatkowych pakietów.
2. Przed podłączeniem projektora przenieś prywatną kartę prowadzącego do osobnego okna. W terminalu są adresy tablicy, konsoli i panelu z losowym kluczem. Nie pokazuj tego klucza ani kodu symulatora studentom.
3. Na ekranie sali otwórz [tablicę](http://127.0.0.1:8710/) i w drugiej karcie [konsolę studentów](http://127.0.0.1:8710/team). Przełączaj karty skrótem Ctrl+Tab. Adresy działają tylko na komputerze prowadzącego. Jedna osoba wpisuje odpowiedzi w imieniu grupy.
4. Najpierw przetestuj jedną usterkę bez AI. W panelu zaznacz tylko katalog, kliknij **Start**, w konsoli wybierz odpowiedni klucz, wpisz nową wartość i kliknij **Sprawdź poprawkę**. Klucz odpowiedzi znajdziesz w prywatnym panelu. Po próbie kliknij **Reset**.
5. Przed właściwą rundą wybierz wszystkie cztery usterki, ustaw np. 12 minut i zaznacz **Uruchom prawdziwego agenta Codex CLI**. Kliknij **Start**. Zaznaczenie opcji AI zostaje w formularzu po resecie, dopóki karta jest otwarta.
6. Zatrzymaj serwer przez Ctrl+C w terminalu. Po zamknięciu procesu wyniki znikają. Jeśli port jest zajęty, w PowerShell ustaw `$env:LAB10_PORT=8711` i wykonaj `python -B race.py --open`.

## Co powiedzieć grupie

> Sklep wdrożył nową konfigurację przed świąteczną promocją. Proces API działa. Cztery testy biznesowe wykrywają nieprawidłowości. Macie 12 minut. Wy i AI widzicie takie same dane, każda strona naprawia własną kopię. Podajcie błędne ustawienie, jego nową wartość i log, który potwierdza Waszą diagnozę.

Podziel grupę na cztery zespoły. Każdy zajmuje się jednym obszarem. W konsoli są logi, konfiguracja, pseudokod i wymagania. Wartości wpisuje się bez cudzysłowów. System sprawdza klucz i wartość, uzasadnienia wysłuchaj ustnie.

- **Katalog** sprawdza trasę od proxy do usługi.
- **Płatności** sprawdzają zgodność kwoty z fakturą.
- **Promocje** sprawdzają wycenę po rabacie.
- **Zamówienia** sprawdzają, co dzieje się po powtórzeniu żądania.

Wszystkie sondy działają oddzielnie. Płatności są testowane na gotowych fakturach, także podczas awarii katalogu. Procenty dotyczą stałych przypadków testowych. Żadne zamówienie ani płatność nie opuszcza symulatora jako rzeczywista transakcja.

## Punktacja i omówienie

Za każdą pierwszą poprawną naprawę w danej kopii drużyna dostaje punkt. Gwiazdka oznacza, kto rozwiązał dany problem szybciej. Licznik u góry odlicza pozostały czas, znaczniki napraw pokazują czas od startu. Wygrywa pierwsza strona z kompletem. Druga może grać dalej. Gdy zabraknie czasu, decydują kolejno liczba punktów i czas ostatniej poprawnej odpowiedzi. Jeśli oba wyniki są identyczne, jest remis.

Po rundzie rozwiń w panelu **Diagnozy zaakceptowane przez testy**. Porównaj uzasadnienie agenta z argumentem grupy. Zapytaj, którą z awarii wykryłby sam test HTTP 200 i jaki test dodać do CI.

## Agent i plan awaryjny

- Tryb AI wymaga zainstalowanego Codex CLI, działającego logowania i internetu. Przed zajęciami sprawdź `codex login status` i zrób próbę z jedną usterką. Jeśli CLI zainstalowano po starcie serwera, zrestartuj serwer.
- Każde wywołanie `codex exec` w trybie tylko do odczytu dostaje w katalogu tymczasowym dane diagnostyczne symulatora i poprzednie odrzucone odpowiedzi. Oczekujemy jednego zgłoszenia JSON na wywołanie. Prowadzący uruchamia te wywołania na swoim koncie. Każde zużywa dostępny limit. Nie udostępniaj rzeczywistych danych studentów.
- Skrypt stosuje poprawki w pamięci po walidacji. Agent nie dostaje zlecenia edycji repozytorium ani publikacji PR. Czas wyniku obejmuje uruchomienie CLI, oczekiwanie na model i weryfikację.
- Limit jednej serii wynosi 8 prób, maksymalnie 120 sekund na wywołanie. Pauza przerywa bieżącą próbę, wznowienie zaczyna nową serię dla pozostałych usterek. Reset unieważnia spóźnione odpowiedzi.
- Gdy agent zgłosi błąd, użyj **Ponów AI** albo zakończ i zresetuj rundę, odznacz AI i uruchom trening. W treningu prawa kolumna to stan początkowy do porównania. Nie ma symulowanych odpowiedzi agenta.
- Do sprawdzenia logiki uruchom `python -B -m unittest -v`. Testy korzystają z kontrolowanych odpowiedzi zamiast płatnych wywołań modelu.
