# Laboratorium 9 – Monitoring aplikacji

Od zera utworzysz i uruchomisz w Azure Cloud Shell `WeatherForecast`, przykładowe API z szablonu Microsoftu. Następnie podłączysz je do Application Insights, przeanalizujesz błędy w KQL i skonfigurujesz alert Azure Monitor.

Potrzebujesz subskrypcji Azure z uprawnieniami do tworzenia zasobów i reguł alertów. W Azure Portal otwórz **Cloud Shell** przyciskiem `>_` i wybierz **Bash**. Polecenia wykonuj w tej samej sesji. API nasłuchuje na `127.0.0.1` wewnątrz Cloud Shell, więc wywołasz je z terminala przez `curl`. Jeśli masz zamontowany magazyn Cloud Shell, możesz zacząć w `~/clouddrive`, żeby zachować projekt między sesjami. [Obsługa Azure Cloud Shell](https://learn.microsoft.com/en-us/azure/cloud-shell/using-the-shell-window) · [Przechowywanie plików Cloud Shell](https://learn.microsoft.com/en-us/azure/cloud-shell/faq-troubleshooting)

## 1. Utwórz i sprawdź demonstracyjne API

Sprawdź wersję SDK poleceniem `dotnet --list-sdks`. Dla SDK `9.0.x` użyj `net9.0` jak poniżej. Jeśli masz SDK `10.0.x`, ustaw `framework=net10.0`. Szablon `webapi` tworzy gotowy endpoint `/weatherforecast`. [Przykładowe API w Microsoft Learn](https://learn.microsoft.com/en-us/aspnet/core/tutorials/min-web-api?view=aspnetcore-10.0)

Jeśli masz już projekt `WeatherApi.Lab9` na .NET 10 i pracujesz teraz na SDK 9, wróć do jego katalogu, ustaw `framework=net9.0` i zmień wartość `TargetFramework` w `WeatherApi.Lab9.csproj` z `net10.0` na `net9.0`. Otwórz `Program.cs` przez `code Program.cs` i przejdź do edycji oraz kompilacji.

Jeśli zaczynasz od zera, utwórz projekt poniższymi poleceniami.

```bash
cd ~  # Użyj cd ~/clouddrive, jeśli chcesz zapisać tam projekt.
framework=net9.0
dotnet new webapi --framework "$framework" --no-openapi --output WeatherApi.Lab9
cd WeatherApi.Lab9
code Program.cs
```

W otwartym `Program.cs` usuń wiersz `app.UseHttpsRedirection();`, żeby uruchomić demo po HTTP na adresie `127.0.0.1`. Zapisz plik i skompiluj projekt poleceniem `dotnet build`. Po udanej kompilacji uruchom API w tle i wywołaj endpoint z tej samej sesji.

```bash
api=http://127.0.0.1:5089
dotnet "./bin/Debug/$framework/WeatherApi.Lab9.dll" --urls "$api" > api.log 2>&1 &
api_pid=$!
curl -fsS --retry 5 --retry-connrefused --max-time 5 "$api/weatherforecast"
printf '\n'
```

Oczekiwany wynik to tablica JSON z pięcioma prognozami. Przy starcie może pojawić się `curl: (7) Failed to connect`, po którym ponowienie zwróci JSON. Jeśli wszystkie próby zawiodą, sprawdź początek logu przez `head -n 25 api.log`. Jeśli port jest zajęty, w powyższym bloku ustaw `api=http://127.0.0.1:5090` i powtórz blok. Po udanym teście zatrzymaj API i poczekaj na zwolnienie portu przed krokiem 3.

```bash
kill "$api_pid"
wait "$api_pid"
```

## 2. Przygotuj Application Insights

### Zarejestruj dostawców zasobów

Sprawdź, czy Azure CLI korzysta z tej samej subskrypcji, którą wybierzesz w portalu. Jeśli jest inna, ustaw właściwą poleceniem `az account set --subscription "NAZWA_LUB_ID_SUBSKRYPCJI"`.

```bash
az account show --query '{name:name,id:id}' --output table
```

Przed utworzeniem zasobów zarejestruj `Microsoft.OperationalInsights` dla Log Analytics oraz `Microsoft.Insights` dla Application Insights i alertów. `--wait` kończy polecenie po rejestracji. Oba polecenia sprawdzające powinny wypisać `Registered`. Możesz też sprawdzić i zarejestrować dostawców w **Subscriptions → Twoja subskrypcja → Resource providers**. Jeśli rejestracja zwróci `AuthorizationFailed`, zgłoś to prowadzącemu lub administratorowi subskrypcji. Potrzebne jest uprawnienie `register/action` na poziomie subskrypcji. [Rejestracja dostawców zasobów](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/resource-providers-and-types)

```bash
az provider register --namespace Microsoft.OperationalInsights --wait --output none
az provider register --namespace Microsoft.Insights --wait --output none
az provider show --namespace Microsoft.OperationalInsights --query registrationState --output tsv
az provider show --namespace Microsoft.Insights --query registrationState --output tsv
```

### Utwórz zasoby w portalu

W [Azure Portal](https://portal.azure.com/) utwórz zasoby w swojej subskrypcji. Zastąp `s123456` swoim identyfikatorem.

1. Utwórz grupę zasobów `rg-s123456-lab9`.
2. W tej grupie utwórz **Log Analytics workspace** o nazwie `law-s123456-lab9`. Wybierz region dostępny w Twojej subskrypcji, np. **France Central**. Poczekaj na zakończenie wdrożenia workspace’u przed przejściem dalej.
3. Utwórz **Application Insights** o nazwie `appi-s123456-lab9` w tej samej grupie i regionie. W polu **Log Analytics Workspace** wybierz workspace z poprzedniego kroku.
4. W widoku **Overview** utworzonego Application Insights skopiuj wartość **Connection String**. Użyjesz jej w Cloud Shell.

Jeśli podczas łączenia zasobów pojawi się `ResourceNotFound`, sprawdź nazwę workspace’u, grupę i subskrypcję. Poniższe polecenie powinno zwrócić `Succeeded`. Gdy wdrożenie się zakończy, ponownie wybierz workspace w formularzu Application Insights. [Tworzenie zasobu Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/create-workspace-resource)

```bash
az monitor log-analytics workspace show --resource-group rg-s123456-lab9 --workspace-name law-s123456-lab9 --query provisioningState --output tsv
```

## 3. Podłącz Application Insights i dodaj symulację awarii

W Cloud Shell, w katalogu `WeatherApi.Lab9`, dodaj pakiet Azure Monitor OpenTelemetry i ponownie otwórz `Program.cs`. [Dokumentacja pakietu Azure Monitor OpenTelemetry](https://www.nuget.org/packages/Azure.Monitor.OpenTelemetry.AspNetCore/1.6.0)

```bash
dotnet add package Azure.Monitor.OpenTelemetry.AspNetCore --version 1.6.0
code Program.cs
```

Zastąp początek `Program.cs` aż do wiersza `var app = builder.Build();` włącznie poniższym fragmentem. Zostaw dalszy kod szablonu. W pliku ma pozostać jedno wywołanie `AddOpenTelemetry()`, przed `builder.Build()`. Wywołanie `Build()` zamyka konfigurację usług aplikacji.

```csharp
using Azure.Monitor.OpenTelemetry.AspNetCore;

var builder = WebApplication.CreateBuilder(args);

builder.Services.AddOpenTelemetry().UseAzureMonitor(options =>
{
    options.TracesPerSecond = null;
    options.SamplingRatio = 1.0f;
});

var app = builder.Build();
```

W tym samym pliku znajdź wiersz `app.MapGet("/weatherforecast", () =>` i następującą po nim klamrę `{`. Zastąp te dwa wiersze poniższym fragmentem.

```csharp
app.MapGet("/weatherforecast", (bool? simulateFailure, ILogger<Program> logger) =>
{
    if (simulateFailure is true)
    {
        logger.LogWarning("WeatherAPI: symulowana niedostępność prognozy ({Scenario})",
            "forecast-unavailable");
        return Results.Problem(
            statusCode: StatusCodes.Status500InternalServerError,
            title: "Prognoza pogody jest chwilowo niedostępna");
    }
```

Zachowaj wygenerowany kod tworzący `forecast`. Na końcu tej funkcji zamień `return forecast;` na `return Results.Ok(forecast);`. Zapisz plik. Każde żądanie z `simulateFailure=true` zwróci teraz `500` i zapisze ostrzeżenie z polem `Scenario`. Zwykłe żądanie nadal zwróci pięć prognoz.

Skompiluj zmiany poleceniem `dotnet build`. Następnie uruchom poniższe polecenie osobno, wklej skopiowany Connection String i naciśnij Enter. Wartość pozostanie ukryta podczas wklejania. W ćwiczeniu próbkujemy 100% śladów, żeby każde żądanie testowe mogło trafić do analizy. [Konfiguracja OpenTelemetry](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-configuration)

```bash
IFS= read -rs -p 'Wklej Connection String: ' APPLICATIONINSIGHTS_CONNECTION_STRING
```

Przekaż ustawienia do procesu aplikacji i ponownie uruchom go w tle.

```bash
api=${api:-http://127.0.0.1:5089}
export APPLICATIONINSIGHTS_CONNECTION_STRING
export OTEL_SERVICE_NAME=weatherapi-lab9
dotnet "./bin/Debug/$framework/WeatherApi.Lab9.dll" --urls "$api" > api.log 2>&1 &
api_pid=$!
```

## 4. Wygeneruj ruch i zweryfikuj kody HTTP

Uruchom `grep -F "Now listening on: $api" api.log`, aby sprawdzić, czy API nasłuchuje na wybranym adresie. Jeśli proces zakończył się komunikatem `Aborted`, użyj `head -n 25 api.log`, aby odczytać początek wyjątku.

Jeśli widzisz `Address already in use`, port jest zajęty. Polecenie `jobs -l` pokaże procesy w tle uruchomione w tej sesji. Możesz zatrzymać poprzednią instancję `WeatherApi.Lab9` po potwierdzeniu jej PID albo ustawić `api=http://127.0.0.1:5090` i uruchomić API ponownie poleceniami z końca kroku 3. Pętla testowa poniżej użyje nowego adresu z `$api`. [Konfiguracja adresów Kestrel](https://learn.microsoft.com/en-us/aspnet/core/fundamentals/servers/kestrel/endpoints?view=aspnetcore-9.0)

Gdy API jest gotowe, wyślij w tej samej sesji Cloud Shell 12 żądań do `/weatherforecast`. Co czwarte żądanie włączy symulowaną awarię.

```bash
endpoint="$api/weatherforecast"

for i in {1..12}; do
  url="$endpoint"
  if (( i % 4 == 0 )); then url="$url?simulateFailure=true"; fi
  curl -sS --max-time 5 -o /dev/null -w "$i -> %{http_code}\n" "$url"
  sleep 1
done
```

Jedna seria powinna dać dziewięć odpowiedzi `200` i trzy odpowiedzi `500`. Jeśli zobaczysz `000`, `curl` nie otrzymał odpowiedzi HTTP. Sprawdź `api.log`, poczekaj na `Now listening` i powtórz serię. Zapisz wynik z terminala. Odczekaj kilka minut na dane w Azure, zostawiając aplikację uruchomioną do testu alertu.

## 5. Przeanalizuj żądania i logi w KQL

Otwórz **Log Analytics workspace → Logs** i przełącz edytor w tryb **KQL**. Wybierz zakres **Last 30 minutes**. Z tego widoku dostępne są tabele `AppRequests` i `AppTraces`. [Model danych Application Insights](https://learn.microsoft.com/en-us/azure/azure-monitor/app/data-model-request-telemetry)

### Zmierz ruch i błędy dla `/weatherforecast`

```kql
AppRequests
| where TimeGenerated > ago(30m)
| where AppRoleName == "weatherapi-lab9"
| where tostring(parse_url(Url).Path) == "/weatherforecast"
| summarize Requests = count(),
            Errors = countif(toint(ResultCode) between (500 .. 599)),
            P95Ms = round(percentile(DurationMs, 95), 1)
| where Requests > 0
| extend ErrorRatePct = round(100.0 * Errors / Requests, 1)
```

Dla jednej serii oczekuj `Requests = 12`, `Errors = 3` i `ErrorRatePct = 25`, gdy wszystkie dane dotrą. `P95Ms` szacuje czas, w którym zmieściło się 95% żądań. Przy tak małej próbie pojedyncze wolne żądanie może istotnie zmienić wynik. Dodaj do zapytania grupowanie `by ResultCode` na końcu `summarize` i uruchom je ponownie. Zapisz oba wyniki.

### Ustal, co się stało podczas błędu

```kql
AppRequests
| where TimeGenerated > ago(30m)
| where AppRoleName == "weatherapi-lab9" and ResultCode == "500"
| project RequestTime = TimeGenerated, OperationId, ResultCode, DurationMs
| join kind=inner (
    AppTraces
    | where TimeGenerated > ago(30m)
    | where AppRoleName == "weatherapi-lab9"
    | where tostring(Properties["Scenario"]) == "forecast-unavailable"
    | project OperationId, Message
) on OperationId
| project RequestTime, OperationId, ResultCode, DurationMs, Message
| order by RequestTime desc
```

Znajdź jeden wiersz z `500` i komunikatem o niedostępności prognozy. Zapisz `OperationId` i wyjaśnij w jednym zdaniu, skąd wiadomo, że log dotyczy tego żądania.

Jeśli wynik jest pusty, sprawdź najpierw, czy wybrano workspace powiązany z Twoim Application Insights. Uruchom `AppRequests | take 10` i sprawdź `AppRoleName`. Gdy dane nadal się nie pojawiają, sprawdź connection string w terminalu aplikacji bez wyświetlania jego wartości, uruchom aplikację ponownie z poprawną konfiguracją i powtórz serię. Tabela może się pojawić dopiero po odebraniu pierwszego rekordu.

## 6. Skonfiguruj i sprawdź alert

W Azure Portal otwórz **Monitor → Alerts → Create → Alert rule**. Ustaw **Scope** na swój **Log Analytics workspace**, wybierz sygnał **Custom log search** i wklej poniższe zapytanie. Przycisk **Run** pozwoli sprawdzić, czy wyszukiwanie zwraca dane z Twojego testu, jeśli są jeszcze w wybranym przedziale czasu.

```kql
AppRequests
| where AppRoleName == "weatherapi-lab9"
| where toint(ResultCode) between (500 .. 599)
| project TimeGenerated, OperationId, ResultCode
```

| Pole | Wartość |
| --- | --- |
| Measure | Table rows |
| Aggregation type | Count |
| Aggregation granularity | 15 minutes |
| Threshold type | Static |
| Operator i próg | Greater than `2` |
| Frequency of evaluation | 5 minutes |
| Number of violations | 1, jeśli pole jest dostępne |
| Alert rule name | `alert-weatherapi-s123456-5xx` |
| Resource group | `rg-s123456-lab9` |
| Severity | 2 – Warning |

Najpierw ustaw **Aggregation granularity**, potem **Frequency of evaluation**. Zmiana okna może automatycznie zmienić częstotliwość. Reguła sprawdza co 5 minut, czy w poprzednich 15 minutach zarejestrowano co najmniej trzy odpowiedzi `5xx`. Zostaw kartę **Actions** pustą. Wynik sprawdzisz w portalu. Utwórz i włącz regułę. [Reguły alertów oparte na zapytaniach KQL](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-create-log-alert-rule)

Uruchom jeszcze raz serię z kroku 4, a następnie w **Monitor → Alerts** odfiltruj alerty po nazwie swojej reguły. Po odebraniu danych reguła sprawdzi warunek w kolejnym cyklu oceny. Zapisz instancję alertu ze stanem **Fired**.

## 7. Zrzuty ekranu do oddania

Wyślij w Microsoft Teams zrzuty ekranu z wynikami HTTP, wynikami obu zapytań KQL i alertem w stanie **Fired**.
