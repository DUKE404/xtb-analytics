# Audyt produktu przed wersją 2.0 (22.12.2026)

Oznaczenia: **[F]** fakt z kodu, testu lub pomiaru · **[H]** hipoteza lub ocena ekspercka.

## Produkt w skrócie
| Pytanie | Odpowiedź |
|---|---|
| Problem | xStation nie pokazuje prawdziwej stopy zwrotu, ryzyka całego portfela, wpływu walut ani zestawienia do PIT-38. [H] |
| Użytkownik | Inwestor z rachunkiem XTB (PLN/USD), akcje + ETF-y, czasem CFD; korzysta z telefonu. [F: parser, PWA] |
| Po co wracać | Wartość teraz, co się zmieniło, dywidendy, raporty spółek. Do tej pory rozproszone po ekranach. [H] |
| Wartość główna | Fundusze-klasy analiza własnego portfela bez oddawania hasła do brokera; pliki szyfrowane w telefonie. [F] |
| Największa bariera | Start: serwer zasypia po 15 min, a do jego wstania (do ok. minuty) aplikacja pokazywała tylko „Budzę serwer…”. [F: boot(), README] |
| Dlaczego odinstaluje | Czeka minutę, żeby zobaczyć jedną liczbę; traci hasło = traci konto (zdarzyło się właścicielowi). [F] |
| Przewaga | Prywatność (E2E), język polski, PIT-38, premarket, ryzyko; bez opłat i bez łączenia z brokerem. [H] |

## P0 – poprawność danych (potwierdzone eksperymentem)
1. **„Wartość teraz” i widżet kłamią, gdy notowania są w innej skali niż transakcje** (split, pensy). Silnik skaluje ceny
   do transakcji, a karta mnożyła przeskalowaną ilość przez surowe notowanie. Próba: 147 777 zł zamiast 152 461 zł przy
   niezmienionych cenach. `server/widget.py`
2. **Cena z trwającej sesji zostaje „zamknięciem”**: pobrana o 19:00 nie była odświeżana następnego ranka (próg 12 h). `data/cache.py`
3. **Dwie różne zmiany dnia**: lista pozycji pomijała ruch walut, karta na Przeglądzie go liczyła. [F]
4. **Awaria źródła udawała brak zdarzeń**: przy błędzie Yahoo (401 w logach) aplikacja pisała „nie znalazłem raportów”. [F]

## Spójność i UX
- Przegląd pokazywał **trzy różne „wartości portfela”** (zdanie, karta, kafelek) i powtarzał skład z Pozycji. [F]
- **Pozycje nie dawały się otworzyć.** Brak odpowiedzi na „ile zarobiłem na Apple i kiedy kupowałem”. [F]
- Lista na telefonie to tabela 10 kolumn, z których widać trzy. [F: zrzut]
- Globalny pasek „Okres” i przyciski zakresu wykresu wyglądają tak samo, a robią co innego; na Przeglądzie oba naraz. [F]
- **Brak widoku dywidend**, mimo że dane są w eksporcie; to najmocniejsza funkcja konkurencji. [F + research]
- „Usuń” przy rachunku „Ręczne …” w Imporcie **nic nie robi** (rachunek nie ma pliku). [F]
- Usunięcie ręcznej pozycji jest natychmiastowe i nieodwracalne. [F]
- Po powrocie do aplikacji po kilku godzinach widać poranną wartość; po północy – wycenę z wczoraj. [F: visibilitychange]
- Nowa wersja przeładowuje stronę także w trakcie wypełniania formularza. [F]
- Ekran logowania nie mówi, co zrobić po utracie loginu lub hasła. [F]
- Tytuły ekranów mają ucięte dolne wydłużenia liter („Przegląd”, „XTB Analytics”). [F: zrzut użytkownika]
- Tylko ciemny motyw. [F]

## Technika
- Ekrany liczą się w 10–190 ms (28 ekranów, dane przykładowe) – **wydajność obliczeń nie jest problemem**. [F: pomiar]
- Lista pozycji czekała na raporty i wiadomości każdej spółki, choć potrzebuje samych cen. [F]
- Każde otwarcie zostawiało w pamięci serwera (512 MB) starą sesję z całym portfelem. [F]
- Nieoczekiwany błąd pokazywał użytkownikowi treść wyjątku. [F]
- Testy: komplet przechodził przed zmianami. Brak lintera i sprawdzania typów w projekcie. [F]

## Konkurencja (wyszukiwanie 22.12.2026; streszczenia wyników, bez testowania aplikacji)
- [Porównania](https://www.allinvestview.com/articles/best-portfolio-tracker/) wskazują: Sharesight – podatki i wiele rynków,
  Snowball Analytics – dywidendy i prognozy wypłat, getquin – społeczność, Delta – wiele klas aktywów, Portfolio Performance – darmowy, na komputer.
- Skargi: [Snowball na Trustpilot](https://www.trustpilot.com/review/snowball-analytics.com?page=2) i
  [App Store](https://appshunter.io/ios/app/6463484375/reviews/2) – błędne zyski, niespójna synchronizacja z brokerem;
  [getquin na Trustpilot](https://ca.trustpilot.com/review/getquin.com) – opłaty i import od kilku brokerów.
- [Portfolio Performance nie ma oficjalnego importu z XTB](https://forum.portfolio-performance.info/t/how-to-import-from-xtb/22308).
- Wniosek: wygrywamy **zaufaniem do liczb**, dywidendami netto i prywatnością. Nie gonimy społeczności ani liczby brokerów.
