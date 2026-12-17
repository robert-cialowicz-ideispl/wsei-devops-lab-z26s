# Lab 10 – sklepy w Azure

- `store/` zawiera sklep HTTP, konsolę studentów i reguły biznesowe. Pipeline buduje obraz wyłącznie z plików sklepu.
- `mission_control/` zawiera lokalny panel prowadzącego, tablicę na projektor, generator ruchu i integrację z Codex CLI.

## Próba lokalna

W katalogu lab10 uruchom **Start-Lab10.cmd** albo:

    python -B -m cloud.mission_control.controller --local --open

Kontroler otwiera tablicę i prywatny panel. Terminal wyświetla też adres konsoli studentów. Tryb lokalny uruchamia dwa niezależne serwery HTTP na tym samym komputerze i stosuje zatwierdzony kod reguł bez kolejki GitHub Actions. Ustaw krótką rozgrzewkę przez `--warm 3` i alternatywny port przez `--port 8720`. Testy wykonasz przez `python -B -m unittest -v` w lab10.

## Pierwsze wdrożenie

1. Umieść kod na chronionej gałęzi domyślnej razem z plikiem `.github/workflows/lab10.yml`. Repozytorium może być publiczne. W takim przypadku uczestnicy widzą kod i historię branchy obu drużyn. Workflow weryfikuje źródło zmian przed logowaniem do Azure.
2. Wybierz subskrypcję IDEIS i grupę zasobów przeznaczoną do pokazu. Uruchom skrypt z tej grupy i unikalną nazwą ACR.

       ./cloud/Provision-Lab10.ps1 -ResourceGroup rg-lab10 -Prefix lab10-demo -RegistryName acrlab10demo12345

   Nazwa ACR zawiera wyłącznie małe litery i cyfry. Do utworzenia roli AcrPull potrzebujesz prawa przydzielania ról w grupie. Środowisko, ACR i dwa sklepy naliczają opłaty zgodnie z konfiguracją subskrypcji.
3. Skonfiguruj logowanie GitHub Actions przez OIDC dla gałęzi domyślnej tego repozytorium. Tożsamość CI potrzebuje prawa wykonania builda ACR oraz zarządzania wdrożeniami w grupie Lab 10. Ustaw zmienne repozytorium.

   | Zmienna | Co wpisać |
   |---|---|
   | LAB10_CLIENT_ID, LAB10_TENANT_ID, LAB10_SUBSCRIPTION_ID | Identyfikatory Entra i subskrypcji dla CI. |
   | LAB10_RG | Grupa zasobów Lab 10. |
   | LAB10_PREFIX | Prefiks z polecenia Provision-Lab10.ps1. |
   | LAB10_ACR | Nazwa rejestru bez domeny. |

   Ustaw dwa odrębne, losowe sekrety repozytorium `LAB10_TOKEN_STUDENTS` i `LAB10_TOKEN_AI`. W sesji kontrolera ustaw zmienne środowiskowe o tych samych nazwach i wartościach. Nie umieszczaj ich w pliku JSON ani w repozytorium.
4. Uruchom workflow **Lab 10** z `side=both`, `source` równym nazwie gałęzi domyślnej i `sha` równym pełnemu SHA bazowego commita. Pipeline testuje reguły, buduje obraz i wdraża jego digest w dwóch sklepach. Log etapu pokaże oba adresy, gdy każda aplikacja zwróci właściwe SHA przez HTTPS.
5. Skopiuj publiczne adresy i informacje o repozytorium do pliku na podstawie **mission_control/config.example.json**. W sesji prowadzącego sprawdź konto przez `gh auth status`. Na tym koncie kontroler tworzy branche i uruchamia workflow. Uruchom kontroler z folderu lab10.

       python -B -m cloud.mission_control.controller --config cloud/mission_control/config.local.json --open

## Na sali

- Otwórz tablicę na projektorze i zachowaj panel prowadzącego na prywatnym ekranie. Po kliknięciu **Start** wyślij studentom adres sklepu A i podaj kod rundy.
- Domyślna rozgrzewka trwa 30 sekund. Potem sklep A i B dostają identyczny zestaw awarii. Kontroler utrzymuje jeden koszyk testowy na sekundę na sklep. W logach pokazuje również niezależne pomiary czterech usterek.
- Studenci edytują rzeczywisty plik reguł w konsoli i dodają diagnozę. Kontroler tworzy commit w ich branchu. Codex CLI dostaje tę samą dokumentację i bieżące wyniki sond z własnego sklepu. Wysyła poprawkę osobno, przez ten sam pipeline.
- Czas diagnozy zaczyna się wraz z rundą. Kontroler zapisuje go po odebraniu poprawnego zgłoszenia z opisem. Punkt za naprawę pojawia się po potwierdzeniu nowego SHA i przejściu sondy przez HTTPS. W panelu można podejrzeć wyrażenia zmienione przez obie drużyny i postęp agenta. W trybie lokalnym chwila wymiany reguł zastępuje wdrożenie obrazu.
- Po zakończeniu rundy przycisk **Reset** przywraca obraz bazowy. Poczekaj na gotowość obu sklepów. Reset nie przepisuje historii branchy poprzedniej rundy.

## Dane i ograniczenia

Dane klientów i płatności są testowe. Rzeczywiste żądania HTTP katalogu, wyceny i zamówień przechodzą przez oba sklepy. Model płatności używa całkowitych kwot w złotych. Koszyki z kuponem używają płatności przy odbiorze, dzięki czemu błąd rabatu można obserwować niezależnie od awarii bramki. Ponowienie jest częścią testowej transakcji po stronie sklepu. Każda runda uruchamia osobne sondy diagnostyczne, których wyniki nie zwiększają sprzedaży.

Sklepy używają jednej repliki i trzymają zapisy testowe w pamięci. Zmiana rewizji czyści jej lokalną historię. Kontroler utrzymuje zagregowaną sprzedaż, klucze rundy i punktację podczas wszystkich wdrożeń. Jeżeli zamkniesz kontroler, nowa sesja zaczyna bez wyników poprzedniej.

Zasoby można usunąć po zajęciach przez usunięcie **dedykowanej** grupy Lab 10 po sprawdzeniu jej zawartości.
