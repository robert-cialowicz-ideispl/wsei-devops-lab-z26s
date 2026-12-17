# Lab 10 – Studenci kontra AI

Podczas jednej rundy studenci i agent AI równolegle diagnozują cztery awarie w dwóch identycznie wdrożonych sklepach. Na projektorze cała sala widzi, kto pierwszy rozwiązuje poszczególne problemy i ile zostało czasu.

## Zakres

- Dwa sklepy w osobnych kontenerach mają prawdziwe endpointy i błędy w kodzie. Oba startują z tej samej wersji i z tymi samymi danymi. Zmiany po jednej stronie nie wpływają na drugą.
- Obie aplikacje działają w Azure. Jeden pipeline wdraża ten sam obraz startowy w obu sklepach. Podczas rundy studenci i AI zmieniają kod na osobnych branchach. Ich poprawki przechodzą przez ten sam pipeline i trafiają wyłącznie do przypisanego sklepu.
- Prowadzący wybiera usterki, uruchamia je równocześnie w obu sklepach i steruje zegarem. Zachowujemy pauzę i reset z [obecnego prototypu](./README.md).
- Przez całą rundę generator symuluje klientów i składa zamówienia testowe w obu sklepach. Ruch trwa także wtedy, gdy studenci tylko czytają logi.
- Studenci korzystają z przeglądarek na własnych komputerach. Mogą równolegle analizować logi i konfigurację, pracując na wspólny wynik.
- Agent diagnozuje i naprawia swoją kopię. Tablica pokazuje postęp na żywo od analizy po testy i wdrożenie. Prowadzący widzi szczegóły w trakcie rundy. Na projektorze pojawią się po zakończeniu rywalizacji.
- Ekran na projektorze przypomina centrum dowodzenia. Pokazuje oba sklepy obok siebie, wspólny zegar, cztery wskaźniki i kolejność rozwiązywania awarii.
- Cała aplikacja, definicje infrastruktury, skrypty uruchomieniowe, testy i instrukcje mieszczą się w folderze `lab10`. Priorytetem jest prostota uruchomienia i obsługi zajęć.

## Proponowana architektura

Wspólne środowisko Azure Container Apps i dwie osobne aplikacje, `shop-students` i `shop-ai`, pozwolą wykorzystać znany z lab8 model wdrażania. Jeden przebieg pipeline’u zbuduje obraz w ACR, odczyta jego identyfikator SHA-256 i przekaże go do obu wdrożeń. Ten sam moduł Bicep ustawi port, zasoby, liczbę replik i sondy. Osobne będą nazwy, adresy HTTPS, dane sesji i uprawnienia.

Studenci otworzą konsolę swojej aplikacji przez HTTPS. Panel prowadzącego, tablica na projektorze i Codex CLI mogą działać na laptopie prowadzącego. Dzięki temu w Azure wystarczą dwa sklepy. Przed startem kontroler sprawdzi zgodność wersji i wyników czterech sond po obu stronach.

### Ruch i zamówienia

Proponujemy jeden generator w procesie kontrolera na laptopie. Działa niezależnie od otwartych kart przeglądarki. Raz na sekundę przygotowuje jeden koszyk i równolegle wysyła go przez HTTPS do obu sklepów. Osobne kolejki i limity czasu chronią szybszy sklep przed opóźnieniami drugiego. W 15 minut do każdego sklepu trafi 900 zaplanowanych prób zakupu, o ile nie przerwiemy rundy.

Każda para prób ma ten sam identyfikator rundy i zamówienia, produkty, ilości, kod rabatowy i plan ponowień. Dane klientów i operator płatności są fikcyjne. API faktycznie wycenia koszyk, próbuje autoryzować płatność i zapisuje zamówienie we własnym stanie sklepu. Wartość sprzedaży to suma kwot unikalnych opłaconych zamówień w groszach.

Przed startem wyścigu przez 30 sekund oba sklepy pracują poprawnie. W chwili rozpoczęcia rundy kontroler włącza wybrane awarie i zeruje wynik, zachowując wcześniejszy fragment wykresu do porównania. Część koszyków korzysta z płatności przy odbiorze, więc awaria bramki nie wstrzyma wszystkich zamówień.

| Rodzaj ruchu | Co wykonuje generator | Co mierzymy |
|---|---|---|
| Zakup | Pobiera katalog, buduje koszyk, pobiera wycenę i składa zamówienie. Część klientów wraca z gotowym koszykiem. | Ile unikalnych zakupów zakończyło się poprawnie i na którym etapie odpadli pozostali. |
| Rabat | Co trzeci koszyk zawiera kod LAB10. Generator niezależnie oblicza oczekiwaną kwotę. | Błędne ceny także przy odpowiedzi HTTP 200. |
| Ponowienie | Co piąte zamówienie ponawia z tym samym identyfikatorem zamówienia i nowym identyfikatorem żądania. | Czy pojawił się drugi zapis tego samego zakupu. |
| Diagnostyka | Co 5 sekund sprawdza każdą z czterech funkcji na osobnych danych, np. płatność na gotowej fakturze i zapis już opłaconego zamówienia. | Które usterki nadal występują, nawet jeśli inna awaria zatrzymała sprzedaż. |

Sondy diagnostyczne są oznaczone i wyłączone ze statystyk sprzedaży. Jeśli nie ma danych, wskaźnik pokazuje brak pomiaru. Przerwa w pracy generatora wywołuje ostrzeżenie i wstrzymuje rundę. Pauza zatrzymuje zegar i wysyłanie nowych żądań. Reset zmienia identyfikator rundy, a spóźnione odpowiedzi nie zmieniają nowego wyniku.

### Widok na projektorze

Po lewej i prawej stronie tablicy widać te same cztery wskaźniki i wykres liczby udanych zakupów z ostatniej minuty. Pośrodku znajduje się zegar oraz animowany przepływ zamówień od katalogu do zapisu. Każde zdarzenie odpowiada rzeczywistej próbie. Na dole przewija się lista zdarzeń z numerem zamówienia, kwotą, czasem i wynikiem obu sklepów.

Przykład do omówienia po naprawie płatności w sklepie studentów. Dla tej samej faktury na 59 zł sklep studentów potwierdza 5900 gr, a sklep AI wciąż wysyła 59 gr. Na tablicy jedna kolumna pokazuje udany zakup, druga odrzucenie. Szczegóły techniczne trafiają do logów zespołów.

### Branche i wspólny pipeline

Przed każdą rundą kontroler lub skrypt przygotowujący tworzy parę branchy z jednego commita, np. `lab10/r01/students` i `lab10/r01/ai`. Wdrożenie startowe buduje z niego jeden obraz i ustawia jego digest w obu Azure Container Apps. Po rozgrzewce prowadzący uzbraja te same awarie. Zegar rusza po potwierdzeniu przez obie strony. Oba branche należą do jednego repozytorium i mają tę samą historię do chwili pierwszej poprawki.

| Branch | Kto zmienia kod | Cel wdrożenia |
|---|---|---|
| `lab10/<runda>/students` | Studenci analizują dane i edytują kod na swoich komputerach. Wyznaczona osoba przesyła patch w konsoli, a kontroler zapisuje go na branchu studentów. | `shop-students` |
| `lab10/<runda>/ai` | Codex CLI pracuje na wydzielonej kopii kodu. Lokalny kontroler wysyła poprawkę na branch AI. | `shop-ai` |

W obu przypadkach pipeline uruchamia te same testy, buduje obraz oznaczony SHA commita, wdraża go na cel przypisany do brancha i weryfikuje aktywną wersję przez HTTP. Workflow z chronionej gałęzi steruje wdrożeniem, a branch określa kod do zbudowania. Zmiany w branchu konkursowym nie mogą zmienić celu wdrożenia ani testów zaliczających. Wdrożenia do jednego sklepu są serializowane, a nowsza poprawka nie może zostać nadpisana przez starszy przebieg. Generator zamówień działa w trakcie buildu i wdrożenia.

W publicznym repozytorium jeden krótki workflow GitHub Actions pozostaje w katalogu `.github/workflows`. Wszystkie skrypty, testy, kod i Bicep mieszczą się w `lab10`. Katalog `cloud/store` zawiera sklep wdrażany do obu aplikacji, a `cloud/mission_control` zawiera lokalny panel prowadzącego, tablicę, generator ruchu i integrację z Codex CLI. Studentom konsola pokazuje stan ich brancha, logi i wynik wdrożenia. Kontroler przekazuje poprawki obu drużyn do repozytorium i uruchamia workflow dla konkretnego commita. Codex pracuje na wydzielonej kopii. Projektor w trakcie rundy pokazuje postęp i wyniki testów. Szczegóły są dostępne w panelu prowadzącego, a opublikowane commity widać w GitHubie.

### Co zaliczamy jako naprawę

Przyjmujemy dwa czasy. **Czas diagnozy** kończy się, gdy drużyna zgłosi poprawną przyczynę z dowodem w logach. **Czas przywrócenia** kończy się, gdy poprawiona wersja jest aktywna i kontrolna próba przez HTTPS potwierdzi rozwiązanie problemu. Wynik główny to liczba zweryfikowanych napraw w aktywnej wersji, z wcześniejszym czasem ostatniej naprawy jako kryterium przy remisie. Kolejka CI, build i wdrożenie mają osobne znaczniki na osi czasu.

Przykład. Kiedy studenci poprawią kod konwersji kwoty, test z fakturą na 59 zł powinien przejść tylko w ich sklepie. Ustawienia scenariusza pozostają aktywne także po wdrożeniu. Kontroler utrzymuje identyfikator rundy, historię sprzedaży i wynik poza cyklem życia rewizji. Pokazuje również zmianę wersji, żeby odróżnić chwilową niedostępność podczas wdrożenia od błędu biznesowego. Krótki test każdej zaliczonej funkcji sprawdza, czy nowy commit nie przywrócił błędu.

## Proponowana kolejność prac

1. **Sprawdzić symetrię wdrożenia.** Uruchomić jeden endpoint w obu sklepach. Porównać identyfikator obrazu w Azure, wersję aplikacji i wyniki testu HTTP.
2. **Uruchomić generator.** Wysłanie 60 par koszyków bez awarii ma dać ten sam zestaw 60 unikalnych zamówień i identyczną sumę w obu sklepach. Dwanaście ponowień nie może zawyżyć sprzedaży. Powtórzyć test z jedną i z 30 przeglądarkami, żeby potwierdzić stałe tempo ruchu.
3. **Przejść jedną awarię od początku do końca.** Wywołać ten sam błąd płatności po obu stronach. Poprawić kod na branchu studentów i sprawdzić, czy po wdrożeniu tylko ich sklep znów przyjmuje płatności. Zmierzyć czas diagnozy, CI i odzyskania działania. Reset ma odtworzyć bazowy obraz i punktację bez przebudowy.
4. **Dodać równoległą pracę studentów i AI.** Sprawdzić zgłoszenia z dwóch przeglądarek, wzajemną izolację wdrożeń i brak podwójnego punktu za tę samą poprawkę. Przetestować zachowanie po nieudanym buildzie i przy dwóch szybko następujących commitach do jednego sklepu.
5. **Dodać pozostałe trzy awarie i ekran na projektor.** Przy wszystkich usterkach włączonych jednocześnie każda sonda ma ujawnić swój błąd. Sprawdzić odliczanie, chronologię zdarzeń i czytelność obu wyników z końca sali.
6. **Przeprowadzić próbę generalną.** Sprawdzić pełną rundę z CLI, utratę połączenia, pauzę, ponowne dołączenie, reset bez przebudowy obrazu oraz usunięcie zasobów utworzonych na zajęcia.

## Do potwierdzenia podczas próby

- Czas pierwszego i kolejnych wdrożeń w rzeczywistej subskrypcji. Od niego zależy długość rundy.
- Pełny przebieg od pobrania kodu przez studenta do zweryfikowanego wdrożenia. Sprawdzić również odrzucenie patcha przygotowanego dla nieaktualnego commita oraz ograniczenie dostępu do panelu i logów prowadzącego.
