# Założenia

Lista decyzji podjętych tam, gdzie specyfikacja zostawiała pole do interpretacji. Każde z nich da się
zmienić w kodzie; najważniejsze są też wystawione w UI (panel boczny, tabela mapowań).

## Zmiana formy w trakcie: aplikacja mobilna (PWA)

- W trakcie budowy zamówienie zmieniło się z aplikacji na komputer (Streamlit) na **aplikację mobilną**.
  Wybrany wariant: PWA z interfejsem pisanym od zera pod telefon + obliczenia w Pythonie na serwerze
  w darmowej chmurze. Silnik `core/` i `data/` został bez zmian; interfejs Streamlit usunięto.
- **Architektura**: `server/` (Flask) wystawia API i serwuje `web/` (HTML/CSS/JS bez etapu budowania i bez
  zewnętrznych bibliotek - wykresy to własny SVG). Ekrany są składane na serwerze z klocków (`server/blocks.py`),
  więc nowy ekran to funkcja w Pythonie, a cała logika jest testowalna pytestem.
- **Dane użytkownika**: eksport z XTB jest zapisany w telefonie (IndexedDB). Na serwer trafia tylko na czas
  obliczeń i żyje w pamięci procesu (maks. 6 sesji, 3 h bezczynności). Gdy serwer zgubi sesję (uśpienie darmowej
  instancji), telefon odtwarza ją sam z zapisanego pliku.
- **Dostęp**: adres w chmurze jest publiczny, więc aplikacja obsługuje hasło (`APP_PASSWORD`). Bez tej zmiennej
  jest otwarta - tak jest wygodnie lokalnie, ale w chmurze hasło trzeba ustawić.
- **Nawigacja**: dolny pasek ma najwyżej 5 pozycji, więc 8 działów ze specyfikacji rozłożono na Przegląd,
  Wyniki, Ryzyko, Symulacje i „Więcej” (Trader, Podatki, AI, Dane i ustawienia, Ustawienia). Długie działy mają
  pod-zakładki u góry.
- **Tooltipy**: na telefonie nie ma najechania kursorem, więc objaśnienie „co to znaczy” rozwija się po
  dotknięciu wiersza z liczbą.
- **Kolory**: zysk/plus jest niebieski, strata/minus czerwona (zamiast zielony/czerwony) - para czytelna także
  dla osób z zaburzeniami widzenia barw. Paleta serii sprawdzona walidatorem na tle aplikacji.
- **Krój pisma** nagłówków i zdań to podzbiór znaków kroju Lora (licencja SIL OFL 1.1), dołączony pod zmienioną
  nazwą „Ledger Serif”, jak wymaga licencja dla wersji zmodyfikowanych. Liczby i interfejs: krój systemowy.

## Środowisko budowy

- Aplikacja powstała w środowisku bez internetu i bez możliwości instalacji pakietów. Silnik i API są
  przetestowane pytestem, a interfejs mobilny - w prawdziwej przeglądarce (Chrome bez okna, ekran 390×844,
  `tests/test_ui.py`), łącznie z wgrywaniem pliku i edycją tickerów.
- Pobieranie na żywo (yfinance, Stooq, NBP, biblioteka K. Frencha) nie mogło być tam wywołane. Przetestowane
  są parsery formatów odpowiedzi i logika cache/fallbacku, nie same połączenia. Serwer produkcyjny (gunicorn)
  i wdrożenie na Render też nie były tam uruchamiane.
- `riskfolio-lib` zastąpiono własną implementacją (min-variance, max Sharpe, risk parity, HRP) - specyfikacja
  to dopuszcza, a biblioteka ciągnie ciężkie zależności (cvxpy), które nie mieszczą się w darmowej instancji.
- HMM do reżimów rynkowych zaimplementowano w numpy (bez `hmmlearn`), regresję OLS także (bez `statsmodels`).

## Etap 1 - import i rekonstrukcja portfela

- **Format eksportu.** Parser rozpoznaje arkusze po nazwie i po nagłówkach (PL/EN), szuka wiersza nagłówków
  w pierwszych 40 wierszach, usuwa wiersze „Total/Suma”. Sufiks `_9` w symbolu (akcje rzeczywiste) jest
  obcinany, `_4` (CFD na akcje) zostaje i oznacza CFD.
- **Waluta konta.** Zakładam konto w PLN: kwoty w operacjach gotówkowych, „Purchase value”, „Sale value”
  i „Gross P/L” są w PLN, ceny w walucie instrumentu. Konto w EUR/USD jest obsłużone w podstawowym zakresie:
  kwoty przeliczane na PLN po kursie NBP z dnia operacji.
- **Dane przykładowe** są w pełni syntetyczne (`data/sample_generator.py`), a ceny w trybie demo pochodzą
  z modelu czynnikowego (`data/synthetic.py`), nie z rynku. W zachowaniu przykładowego tradera celowo zaszyto
  dwa wzorce (większe pozycje CFD po stracie, szybsza realizacja zysków niż strat), żeby było co wykrywać.
- **Kalendarz.** Dni robocze pon-pt. Operacje z weekendu trafiają na najbliższy dzień roboczy. Ceny w dni
  świąteczne danej giełdy = ostatnie znane zamknięcie.
- **Stan posiadania** liczony na koniec dnia: pozycja otwarta w dniu D jest w portfelu od D, zamknięta w D już
  nie. Pozycje intraday nie pojawiają się w stanie - ich wynik jest w operacji „close trade”.
- **Wycena.** Akcje/ETF: ilość × cena zamknięcia × kurs średni NBP. CFD: w wartości portfela jest tylko
  niezrealizowany wynik `loty × mnożnik × (cena − cena otwarcia) × kurs`; depozyt zostaje w gotówce.
  Ekspozycja CFD = nominał ze znakiem.
- **Gotówka** = skumulowana suma operacji gotówkowych z raportu. Wymaga to pełnej historii operacji.
- **Przepływy zewnętrzne** = wpłaty, wypłaty, transfery. Dywidendy, odsetki, podatki, swapy i prowizje to wynik.
  Nierozpoznany typ operacji jest traktowany jako wynik (i wypisany w uwagach).
- **Brak notowań** dla instrumentu: pozycja wyceniana po cenie otwarcia (płasko) + ostrzeżenie, żeby jedna
  zła nazwa tickera nie psuła całej krzywej kapitału.
- **Mnożniki CFD** (wartość punktu na lot) i stawki depozytu pochodzą z tabeli w `data/mapping.py` wg
  specyfikacji instrumentów XTB znanej autorowi; są edytowalne w UI. Sprawdź je dla swoich instrumentów.
- **Ceny z Yahoo** są skorygowane o splity, ale nie o dywidendy (dywidendy przychodzą z operacji gotówkowych).
  Akcje z LSE (`.UK`) mają domyślnie mnożnik 0,01 (pensy → funty); znane ETF-y notowane w USD mają 1.
- **Cache**: SQLite w `.cache/market.sqlite`; dane odświeżane, gdy brakuje zakresu albo są starsze niż 12 h.

## Etap 2 - performance

- **TWR** liczony dziennie z przepływami na początku dnia: `r = V_t / (V_{t-1} + F_t) − 1`, potem łańcuchowany.
- **MWR/XIRR**: konwencja ACT/365 jak w Excelu; wpłata ujemna, wypłata i wartość końcowa dodatnie.
  Dla okresu krótszego niż cała historia wartość portfela na początku okresu jest traktowana jak wpłata.
- **Annualizacja**: 252 dni sesyjne. Zmienność i Sharpe z odchylenia standardowego próby (ddof=1).
- **Stopa wolna od ryzyka**: domyślnie 4,0% rocznie, ustawiana w panelu bocznym (Sharpe, Sortino, alfa).
- **Sortino**: odchylenie w dół liczone względem stopy wolnej od ryzyka, po wszystkich dniach.
- **Obsunięcie** liczone na indeksie TWR (nie na wartości w PLN), więc wpłaty go nie maskują; poziom startowy
  też jest szczytem. Czasy trwania w dniach kalendarzowych.
- **Benchmarki**: WIG20, WIG, S&P 500 i ETF na MSCI World (URTH) przeliczone do PLN kursem NBP. WIG jest
  indeksem dochodowym, WIG20 i S&P 500 cenowymi - portfel z dywidendami ma nad nimi lekką przewagę z definicji.
- **Beta/alfa/TE/IR** z dziennych zwrotów względem benchmarku wybranego w panelu bocznym (domyślnie MSCI World).
  Giełdy w USA zamykają się po GPW, więc dzienna beta portfela mieszanego jest lekko zaniżona.
- **Atrybucja**: dzienny wynik instrumentu = zmiana wyceny + jego operacje gotówkowe. Rozkład na efekt cen
  (ilość z wczoraj × zmiana ceny × kurs z wczoraj), efekt walutowy (wartość w walucie × zmiana kursu, z członem
  mieszanym), dywidendy netto i resztę (koszty, swapy, intraday, różnica cena transakcji/zamknięcie). Wkłady
  w TWR łańcuchowane tak, by sumowały się dokładnie do TWR.

## Etap 3 - ryzyko

- **Podejście**: dzisiejsze ekspozycje w PLN × historyczne dzienne zwroty instrumentów widziane z PLN
  (ostatnie 504 sesje, także sprzed zakupu). Dla CFD czynnikiem ryzyka jest sama cena instrumentu - nominał
  CFD nie niesie ryzyka walutowego, tylko jego wynik.
- **VaR/CVaR** podawane jako strata dodatnia. Historyczny: kwantyl empiryczny; dla 10 dni nakładające się
  okna 10-dniowe (przy krótkiej historii skalowanie √10). Parametryczny: rozkład normalny, średnia = 0
  (ostrożnie). Monte Carlo: 20 000 losowań skorelowanych zwrotów wszystkich pozycji; gdy kurtoza historii jest
  dodatnia, z wielowymiarowego rozkładu t-Studenta o stopniach swobody dopasowanych metodą momentów.
- **Efektywna liczba zakładów**: definicja Meucciego (entropia rozkładu wariancji po składowych głównych).
  Przy portfelu samych akcji wychodzi nisko, bo dominuje wspólny czynnik rynkowy - to cecha miary, nie błąd.
- **Koncentracja** (top 5, HHI) liczona po wartości bezwzględnej ekspozycji, bez gotówki.
- **Płynność**: dni do zamknięcia = ilość / (20% średniego wolumenu z 30 sesji). Dla CFD nie liczona.
- **Czynniki Fama-French 5 + momentum**: zwroty portfela przeliczone na USD, domyślnie dane tygodniowe
  (łagodzą różnicę godzin sesji PL/USA). Czynniki są amerykańskie - dla spółek z GPW to przybliżenie.
- **CFD**: zabezpieczeniem jest tylko gotówka + niezrealizowany wynik na CFD (wartość akcji nie jest liczona -
  założenie ostrożne). Stop out przy poziomie depozytu 50%. Odległość do stop outu = strata, która do niego
  prowadzi, podzielona przez nominał brutto CFD (jednolity ruch przeciw wszystkim pozycjom). Roczny koszt
  swapów = suma swapów / (nominał × czas utrzymywania).

## Etap 4 - stress testy i symulacje

- **Scenariusze historyczne** (2008, marzec 2020, 2022) to przybliżone, zaokrąglone ruchy od szczytu do dołka
  dziewięciu czynników: S&P 500, Nasdaq 100, WIG20, akcje europejskie (DAX), akcje globalne, złoto, ropa,
  USD/PLN, EUR/PLN. Wartości wpisano z pamięci autora o publicznie znanych poziomach indeksów; nie były tu
  weryfikowane ze źródłem. Tabela szoków jest widoczna na ekranie i w `core/stress.py`.
- **Mapowanie pozycji na czynniki**: akcje polskie → WIG20; amerykańskie → Nasdaq 100 (technologia,
  telekomunikacja) albo S&P 500; europejskie → DAX; ETF-y wg rodzaju; reszta → akcje globalne. Waluta: USD →
  USD/PLN, pozostałe waluty obce → EUR/PLN (przybliżenie). CFD na waluty i kryptowaluty są poza modelem.
- **Skalowanie betą** (domyślnie włączone): szok pozycji = beta względem jej czynnika × szok czynnika, beta
  z 504 sesji, ograniczona do [0,3; 2,5]. Strata pozycji nie przekracza jej wartości.
- **Monte Carlo**: symulowane są dzienne zwroty dzisiejszego składu portfela (z gotówką), 2 000 ścieżek,
  zawsze 10 lat (krótsze horyzonty to odczyt z tych samych ścieżek). Bootstrap blokowy: bloki 20 sesji
  z zawijaniem. Model z grubymi ogonami: niezależne zwroty t-Studenta, stopnie swobody z kurtozy.
- **Oczekiwany zwrot** w symulacji to domyślnie założenie 6% rocznie, a nie średnia z historii - dwa lata
  danych nie pozwalają wiarygodnie oszacować średniej. Można przełączyć na średnią historyczną lub wpisać własną.
- **Dopłaty** wchodzą na początku każdego miesiąca od drugiego. Obsunięcie w symulacji liczone na stopie
  zwrotu (dopłaty go nie maskują). Bez podatków i bez zmian składu portfela.
- **Co jeśli**: kapitał się nie zmienia, zmienia się podział między gotówkę a pozycję; dla CFD kwota to
  nominał i gotówka zostaje bez zmian. Bez kosztów transakcyjnych. Nowy instrument jest mapowany regułami
  automatycznymi i jego notowania są dociągane przez dostawcę.
- **Optymalizacja** (analiza, nie rekomendacja): tylko długie pozycje w akcjach i ETF-ach, które użytkownik
  już ma; wagi ≥ 0, suma 100%, limit wagi na pozycję (domyślnie 35%). Kowariancja z 504 sesji ściągnięta
  w 20% do diagonalnej; średnie zwroty ściągnięte w 50% do średniej wszystkich pozycji. Parytet ryzyka
  rozwiązywany w postaci wypukłej; HRP wg Lópeza de Prado (pojedyncze wiązanie, podział rekurencyjny).

## Etap 5 - analityka tradera i koszty

- **Transakcja** = jedna zamknięta pozycja z raportu. Wynik netto = wynik brutto + prowizja + swap + rollover.
  Wielkość: dla akcji/ETF wartość zakupu z raportu, dla CFD nominał (loty × mnożnik × cena × kurs NBP).
- **Godziny i dni tygodnia** wg czasu z raportu XTB, bez przeliczania stref.
- **Większe pozycje po stracie**: wielkość normalizowana medianą wielkości na tym samym instrumencie;
  „poprzednia” transakcja to ostatnia zamknięta przed otwarciem bieżącej. Wzorzec = stosunek ≥ 1,2 i p < 0,05
  (test Manna-Whitneya).
- **Efekt dyspozycji**: mediana czasu trzymania strat ≥ 1,5 × mediana dla zysków i p < 0,05.
- **Zbyt wczesna realizacja zysków**: ruch ceny przez 20 sesji po zamknięciu zyskownej transakcji, w kierunku
  pozycji; wzorzec = średni ruch > 0, ponad 55% przypadków na korzyść i p < 0,10 (test t).
- **Wielkość pozycji** (kalkulator): kapitał × ryzyko ÷ (k × zmienność dzienna × √dni), zmienność z 120 sesji.
  Kelly: f = p − (1 − p)/b, w aplikacji pokazana także połowa; odnosi się do kapitału ryzykowanego w transakcji.
- **Koszty**: prowizje i swapy z raportu. Spread = połowa spreadu z tabeli tickerów od każdej nogi transakcji
  (wartości domyślne są szacunkiem autora: akcje GPW 15 pb, USA 4 pb, ETF 8 pb, CFD na indeksy 2,5 pb).
  Przewalutowanie = 0,5% od kupna i sprzedaży akcji/ETF w walucie obcej - stawka przyjęta z pamięci, do
  sprawdzenia w aktualnej tabeli opłat XTB. Spread i przewalutowanie są już zawarte w cenach transakcji.
- **Reżimy rynku**: wyznaczane na benchmarku z ustawień. HMM z rozkładami normalnymi (Baum-Welch + Viterbi,
  własna implementacja), stany uporządkowane po zmienności; alternatywnie progi zmienności z 21 sesji
  (67. percentyl przy 2 stanach; 50. i 85. przy 3). Reżimy są wyznaczone ex post - nie służą do prognoz.

## Etap 6 - podatki (PIT-38)

- To **pomoc obliczeniowa, nie porada podatkowa** - adnotacja jest na ekranie, w PDF i w CSV. XTB jako polski
  dom maklerski wystawia PIT-8C i to on jest dokumentem dla urzędu; zestawienie służy do zrozumienia i kontroli.
- **FIFO** liczone osobno dla każdego instrumentu po wszystkich zakupach z eksportu (zamknięte i otwarte
  pozycje), niezależnie od tego, którą pozycję XTB wskazał jako zamkniętą.
- **Kurs**: średni NBP (tabela A) z ostatniego dnia publikacji przed dniem transakcji, osobno dla zakupu
  i sprzedaży. Za dzień transakcji przyjęto datę z raportu XTB, nie datę rozliczenia (T+2).
- **Koszty**: koszt zakupu wg FIFO + prowizje od zamkniętych pozycji (w PLN z raportu). Koszt przewalutowania
  XTB nie jest osobną pozycją kosztów.
- **CFD**: kwoty w PLN z raportu; zyski = przychód, straty + swapy + prowizje = koszty, wg roku zamknięcia.
- **Dywidendy zagraniczne**: 19% brutto minus podatek u źródła (maks. 19% brutto), liczone per kraj,
  zaokrąglane łącznie do pełnych złotych. Gdy komentarz operacji podaje kwotę na akcję w walucie, a stan
  posiadania z eksportu zgadza się z wypłatą (±10%), kwota brutto jest przeliczana po kursie NBP D-1; w innym
  razie brana jest kwota PLN z raportu. Dywidendy polskie pokazane informacyjnie (podatek pobiera płatnik).
- **Kraj do PIT/ZG** pochodzi z tabeli tickerów (dla ETF-ów to obszar inwestycji, nie kraj rejestracji
  funduszu - do poprawienia ręcznie).
- **Poza zakresem**: straty z lat ubiegłych, inne rachunki, pozycje przeniesione od innego brokera, konta
  IKE/IKZE, numery pól formularza (zmieniają się co roku).
- **Wariant porównawczy** „Kwoty z raportu XTB” używa wartości PLN przeliczonych przez brokera.

## Etap 7 - AI i wdrożenie

- **AI**: wywołanie wprost do Messages API (`POST /v1/messages`, nagłówki `x-api-key` i `anthropic-version:
  2023-06-01`) biblioteką `requests`, bez dodatkowego SDK. Model domyślny `claude-sonnet-5-5`, zmieniany zmienną
  `ANTHROPIC_MODEL`. Wywołanie nie było wykonywane podczas budowy (brak sieci i klucza) - przetestowany jest
  kształt zapytania, obsługa błędów i interfejs z podstawionym modelem.
- **Co trafia do modelu**: tylko paczka z `server/ai_payload.py` - wartości zbiorcze portfela, wskaźniki, udziały
  i nazwy kilku pozycji o największym wpływie. Bez imienia i nazwiska, numeru rachunku, transakcji i operacji
  gotówkowych. Paczkę można podejrzeć w aplikacji przed wysłaniem. Kwoty w PLN są w niej zawarte, bo bez nich
  memo ryzyka nie miałoby treści.
- **Zasady dla modelu**: tylko liczby z paczki, żadnych rekomendacji kupna/sprzedaży, treść pól tekstowych
  traktowana jako dane, a nie polecenia.
- **Hosting**: Render, plan darmowy, region Frankfurt, jeden proces gunicorn z 4 wątkami (sesje w pamięci
  wymagają jednego procesu). Cache notowań leży na dysku ulotnym - po uśpieniu instancji pobiera się od nowa.
- **Pobieranie notowań** u dostawcy „na żywo” idzie w 4 wątkach naraz (zmienna `FETCH_WORKERS`), żeby pierwsze
  przeliczenie po przebudzeniu serwera było krótsze.
- **Monte Carlo** losuje zwroty miesiąc po miesiącu, żeby zmieścić się w 512 MB pamięci darmowej instancji.

## Po etapie 7 - prawdziwy eksport, kilka rachunków, waluta wyświetlania

Powód: pierwszy prawdziwy plik użytkownika (`USD_51672516_2006-01-01_2026-11-11.xlsx`) miał inny układ niż
założony w etapie 1, rachunek był w USD, a użytkownik ma też drugi rachunek w PLN i chce je łączyć.

- **Układ pliku** odtworzono ze zrzutów ekranu obu rachunków: metadane nad nagłówkiem, kolumna `Ticker`
  zamiast `Symbol`, czasy z dopiskiem „(UTC)”, w otwartych pozycjach wiersz zbiorczy instrumentu nad wierszami
  pozycji, na końcu zamkniętych wiersz sumy. Pliki testowe (`tests/real_layout.py`) są zbudowane według tych
  zrzutów; oryginalnego pliku nie miałem.
- **Waluta rachunku** jest brana z arkusza otwartych pozycji (kolumna Currency przy „Open position value”),
  a gdy jej tam nie ma - z początku nazwy pliku (`USD_…`). Numer rachunku: z wiersza „Account number”.
- **Data raportu**: „Data as of report generated”. Daty „Date from 2006-01-01” nie biorę za początek historii -
  portfel zaczyna się od pierwszej operacji.
- **Otwarte pozycje** nie mają wartości zakupu; przyjmuję wartość rynkowa minus wynik brutto.
- **Podpowiedzi z raportu**: nazwa i kategoria instrumentu idą do tabeli tickerów. Gdy wartość pozycji równa się
  cena × ilość, instrument jest notowany w walucie rachunku (tak rozpoznaję np. SMH.UK jako ETF w USD).
  Kolejność: poprawki użytkownika > wbudowana tabela > podpowiedzi z raportu > reguły z końcówki symbolu.
- **Kilka rachunków**: pliki są grupowane po numerze rachunku. Kilka plików xlsx tego samego rachunku - liczy
  się najnowszy raport (starszy powtarzałby te same operacje).
- **Przelewy wewnętrzne**: operacja `Transfer` z komentarzem „from TA: A to: B”, gdy oba rachunki są zaznaczone,
  nie jest przepływem zewnętrznym. Obie nogi są wyceniane kursem NBP z dnia przelewu, więc różnica (marża
  wymiany XTB) wychodzi jako mały ujemny wynik w koszyku gotówki. Gdy zaznaczony jest jeden rachunek, ten sam
  przelew jest dla niego wpłatą albo wypłatą.
- **Gotówka w kilku walutach**: saldo prowadzę osobno w walucie każdego rachunku i wyceniam codziennie kursem
  NBP. Zmiana wartości salda z samego kursu jest częścią wyniku (koszyk gotówki; w atrybucji jako efekt walutowy).
- **Waluta wyświetlania** (PLN / USD / EUR) to waluta bazowa całego silnika, nie przeliczenie gotowych liczb:
  kursy krzyżowe przez złotego z tabeli NBP, benchmarki przeliczone na bazę, VaR i scenariusze w bazie. W scenariuszach
  szok „USD/PLN +15%” przy bazie USD oznacza spadek wartości aktywów złotowych o 1/1,15 − 1.
- **Koszt przewalutowania** (szacunek 0,5%) dotyczy tylko instrumentów w walucie, w której nie ma zaznaczonego
  rachunku - akcje w USD kupowane z rachunku USD nie są przewalutowywane.
- **Podatki** zawsze w PLN, z kursów NBP, niezależnie od waluty wyświetlania. FIFO osobno na każdym rachunku.
  Kwoty z rachunku walutowego, których nie da się policzyć z ceny instrumentu (prowizje, opłaty, CFD, dywidendy
  bez kwoty na akcję), przeliczam kursem NBP z dnia operacji - uproszczenie względem D-1.
- **Kontrola wyceny**: ostrzeżenie, gdy ostatnia cena z notowań różni się o ponad 8% od „Current price” z raportu.
- **Domyślna waluta wyświetlania to PLN** także dla samego rachunku USD (polski podatnik, podatki w złotych).
- **Czas UTC** z eksportu traktuję jak czas lokalny przy przypisaniu do dnia.

### Poprawka po pierwszym wczytaniu prawdziwych danych (TWR −100%, wartość portfela chwilowo ujemna)

Na prawdziwych danych krzywa kapitału zeszła na kilka dni poniżej zera, co wyzerowało TWR na zawsze. Samymi
akcjami nie da się zejść poniżej zera (gotówka + wartość ≥ 0), więc źródłem musi być pozycja krótka albo CFD
wyceniony jak akcja lub po złym poziomie cen. Pliku nie widziałem, dlatego poprawka obejmuje całą klasę błędów:

- **CFD po kategorii**: każda kategoria inna niż STOCK/ETF to CFD (wartość = wynik, nie cena × ilość). Wcześniej
  CFD na akcję o tickerze znanej spółki był liczony jak akcja - krótka pozycja dawała wtedy ujemną „wartość”.
- **CFD na akcję** dostaje symbol `TICKER_4`; operacje gotówkowe są przypisywane po kategorii wiersza.
- **Mnożnik CFD z raportu**: wynik / (kierunek × wolumen × zmiana ceny × kurs przeliczenia), mediana po zamkniętych
  pozycjach, zaokrąglona do typowych wartości. Depozyt: Margin / nominał.
- **Kotwiczenie wyceny**: ceny transakcji z raportu są pewne, notowania dają kształt ścieżki. Gdy notowania
  w dniu otwarcia lub zamknięcia odbiegają od ceny transakcji o więcej niż 25% (akcje) albo 2% (CFD), pozycja
  jest wyceniana notowaniami przeskalowanymi (interpolacja logarytmiczna współczynnika między oboma końcami).
  Dla otwartych pozycji końcem jest „Current price” z raportu.
- **Ujemna wartość portfela** to błąd danych: taki dzień i dzień powrotu mają stopę zwrotu 0, a ostrzeżenie
  podaje daty i pozycję o największym ujemnym wkładzie.
- **Powłoka aplikacji** ładuje się najpierw z sieci (2,5 s na odpowiedź), dopiero potem z pamięci telefonu -
  po wdrożeniu nowa wersja jest od razu, bez dwukrotnego otwierania.

## Widok portfela, moduł Spółki, układ na komputer

- **CFD wyceniane wynikiem z raportu**: niezrealizowany wynik CFD = wynik brutto z raportu × część drogi ceny
  od otwarcia do ceny końcowej (zamknięcia albo bieżącej). Nie zależy od mnożnika, waluty instrumentu ani
  poziomu notowań. Gdy raport nie podaje wyniku (albo jest poniżej 1 jednostki waluty), zostaje wzór z mnożnikiem.
- **Pomiń CFD**: pozycje CFD znikają, a ich operacje gotówkowe (symbol CFD albo typ close trade / swap /
  rollover) stają się przepływem zewnętrznym. To wydzielenie portfela akcyjnego, nie usunięcie danych -
  saldo gotówki zostaje zgodne z rachunkiem. Podatki liczą wszystko.
- **Okres analizy** to wspólne ustawienie widoku (nie parametr pojedynczego ekranu): portfel jest liczony raz
  na pełnej historii i przycinany, więc stopy dzienne w oknie są identyczne z pełną historią. Kapitałem
  początkowym jest wartość z dnia przed początkiem. Minimalna długość okna: 2 tygodnie.
- **Dlaczego to ważne przy małym rachunku na starcie**: TWR waży każdy dzień tak samo niezależnie od kapitału,
  więc strata 90% na rachunku 500 zł zostaje w krzywej i w max drawdown na zawsze. Okno analizy i pomijanie
  CFD to dwa uczciwe sposoby, żeby ocenić to, czym portfel jest dziś.
- **Benchmarki**: WIG usunięty (Yahoo go nie ma, Stooq przestał odpowiadać), dodany Nasdaq 100 (^NDX).
- **Spółki**: źródłem jest yfinance (info, income_stmt, cashflow, revenue_estimate, earnings_estimate,
  analyst_price_targets), cache 24 h. Każdy fragment pobierany osobno - brak jednego nie psuje reszty.
  Odwrócony DCF: FCF z ostatnich 12 miesięcy rośnie w stałym tempie przez 5/10/15 lat, potem wzrost wieczny
  (Gordon); szukane tempo zrównuje wartość z EV (gdy brak EV - z kapitalizacją). Domyślnie dyskonto 10%,
  wzrost wieczny 2,5%. Ceny docelowe i „nastawienie analityków” są opisane jako cudze opinie; aplikacja
  dalej niczego nie rekomenduje.
- **Kolory**: zysk zielony, strata czerwona (konwencja rynkowa) - zawsze razem ze znakiem +/−, więc kolor nie
  jest jedynym nośnikiem informacji. W tabelach czerwone są wszystkie wartości ujemne.
- **Układ na komputer** od 1024 px: ta sama treść i te same bloki, inny układ (CSS), bez osobnego kodu ekranów.

## Dział Fundusz, pasek okresu, benchmarki bez polskich indeksów

- **Benchmarki**: zostały S&P 500, Nasdaq 100 i MSCI World. WIG i WIG20 usunięte z wyboru (zawodne źródła,
  niepotrzebne przy portfelu akcji zagranicznych). WIG20 jest pobierany tylko jako czynnik do scenariuszy
  i tylko wtedy, gdy w portfelu są polskie instrumenty.
- **Pasek okresu** nad treścią: ten sam mechanizm co w „Widoku portfela”, tylko widoczny od razu.
- **Przechwytywanie rynku**: średni miesięczny wynik portfela w miesiącach wzrostu (spadku) benchmarku
  podzielony przez średni wynik benchmarku w tych miesiącach.
- **Beta portfela** (ex ante): suma waga × beta instrumentu; bety z dziennych zwrotów z ostatnich 504 sesji
  w walucie wyświetlania; instrument bez historii dostaje betę 1. Ekspozycja = wartość akcji/ETF i nominał CFD.
- **Kalkulator zabezpieczenia**: nominał = (beta portfela − beta docelowa) × NAV. To arytmetyka, nie zalecenie.
- **Limity**: progi domyślne (pozycja 15%, sektor 35%, top 5 60%, brutto 150%, VaR 95% 1d 3%, obsunięcie 20%,
  gotówka min 2%) to typowe ograniczenia portfela akcyjnego przyjęte jako punkt startu; „blisko” = od 80% progu.
- **Epizody obsunięć**: od szczytu do pierwszego dnia z nowym szczytem; długości w dniach kalendarzowych.

## Spółki / Lista: notowania, raporty, wiadomości

- **Zakładka zamiast wycofanego Kalendarza**: terminy raportów wróciły jako część listy pozycji, bez kalendarza dni.
- **Bieżąca cena** z `Ticker.info` (currentPrice / regularMarketPrice wobec regularMarketPreviousClose);
  zmianę dzienną liczę sam z tych dwóch liczb. Zapas: dwa ostatnie zamknięcia z historii notowań.
  Cena przechodzi przez `price_factor` z tabeli tickerów (np. pensy → funty).
- **Cache**: notowanie 10 min, wiadomości 30 min, terminy 12 h; przy błędzie zostaje ostatnia zapisana wersja.
  Wynik ekranu jest trzymany w sesji przez bieżące 10-minutowe okno.
- **Lista jest „na dziś”**: korzysta z pełnego portfela (nie z okna analizy), ale respektuje „Bez CFD”.
- **Dzień (kwota)** = ekspozycja pozycji z daty raportu × zmiana ceny; **zmiana wartości pozycji** = suma tych
  kwot / kapitał. Bez efektu walutowego z tego dnia.
- **Od zakupu** = cena wobec średniej ceny otwarcia ważonej wolumenem (w walucie instrumentu, bez dywidend).
- **Od szczytu 52 tyg.** z najwyższego zamknięcia z 252 sesji historii notowań (i bieżącej ceny).
- **Raporty i wiadomości** tylko dla akcji i CFD na akcje; ETF-y i CFD na indeksy mają samo notowanie.
- **Wiadomości**: tylko tytuł, wydawca, czas i odnośnik (wyłącznie http/https, otwierany w nowej karcie);
  treści artykułów nie pobieram. Najwyżej 3 nagłówki na spółkę, 15 łącznie.
- **Kolumny ze znakiem** w tabelach (zielony plus, czerwony minus) są włączane per kolumna - tylko tam,
  gdzie liczba jest zmianą lub wynikiem.

## Ulepszenia po audycie: nawigacja, wycena na dziś, tabele, cache

- **Nawigacja**: z 11 działów zostało 8 (7 bez AI). Dolny pasek: Przegląd, Spółki, Wyniki, Ryzyko, Więcej -
  Spółki weszły na pasek jako ekran codzienny, Symulacje przeszły do „Więcej”. Dział Fundusz został rozdzielony:
  Tearsheet połączony ze starymi Statystykami (Wyniki → Statystyki), Long / short i Limity są w Ryzyku.
  Ustawienia dołączyły do „Dane i ustawienia”. Żadna funkcja nie została usunięta; identyfikatory ekranów
  zostały, a stare adresy (#/fund, #/settings, fund-tearsheet) przekierowują w nowe miejsca.
- **Jeden wybór okresu**: usunięta osobna kontrolka „Okres” z ekranów Wyniki - dublowała pasek nad treścią
  i dawała dwa różne okresy naraz.
- **Ekran CFD** widoczny tylko przy pozycjach CFD i wyłączonym „Bez CFD” (pole `needs` w konfiguracji nawigacji).
- **Reżimy, Czynniki, Optymalizacja** zostają - audyt proponował ich schowanie, ale to decyzja użytkownika.
- **Wycena na dziś**: przy prawdziwych notowaniach dzień wyceny = dzisiaj (w weekend: piątek), nie wcześniej niż
  data raportu. Skład i gotówka z raportu, ceny i kursy bieżące. „Cena bieżąca” z raportu kotwiczy wycenę w dniu
  raportu; po nim współczynnik skali jest stały, a CFD kontynuuje wynik z raportu proporcjonalnie do ruchu ceny.
  W trybie demo i z danymi syntetycznymi wycena zostaje na dacie raportu (powtarzalne testy).
- **Sortowanie tabel** po stronie telefonu: liczby, daty w tekście (dd.mm.rrrr) i liczby na początku tekstu
  („62,71 USD”) są sortowane liczbowo; puste zawsze na końcu. Kolejność z serwera wraca trzecim kliknięciem.
- **CSV**: średnik, przecinek dziesiętny, BOM UTF-8, procenty jako liczby w kolumnie z dopiskiem „(%)”,
  kwoty do grosza - pod polskiego Excela.
- **Cache**: katalog z `CACHE_DIR`. Darmowego planu Render nie da się tym przyspieszyć (dysk znika po uśpieniu) -
  to ograniczenie hostingu, opisane w `render.yaml`.

## Konta, sejf i bezpieczeństwo

Decyzje użytkownika: konta dla niego i kilku osób (kody zaproszeń), baza Neon (darmowy Postgres), szyfrowanie
kluczem z hasła użytkownika.

- **Baza**: `DATABASE_URL` (Postgres) albo plik SQLite. Darmowy Render nie ma trwałego dysku, a jego darmowa baza
  wygasa po 30 dniach - stąd Neon. Ten sam SQL dla obu baz; testy przechodzą na SQLite i na Postgresie 16.
- **Kryptografia w telefonie** (WebCrypto): PBKDF2-SHA256 600 000 iteracji (zalecenie OWASP) → klucz główny →
  HKDF-SHA256: `xtba-auth-v1` (klucz logowania, na serwer) i `xtba-enc-v1` (AES-256-GCM, zostaje w telefonie).
  Każdy element sejfu: losowy 96-bitowy IV, identyfikator elementu jako dane uwierzytelniane (AAD). Zgodność
  wyprowadzenia JS z Pythonem sprawdza test w przeglądarce (konto założone w Pythonie loguje się w Chrome).
- **Serwer** przechowuje scrypt(klucz logowania) (N=2^14, r=8, p=1), skróty SHA-256 tokenów i szyfrogramy.
  Dla nieistniejącego konta zwraca stałą udawaną sól (HMAC z SECRET_KEY) i liczy scrypt, żeby nie zdradzać,
  kto ma konto.
- **Pierwsze konto** wymaga kodu konfiguracji = dotychczasowe `APP_PASSWORD` (gdy ustawione). Bez tego ktoś mógłby
  założyć konto administratora na świeżo wdrożonym serwerze przed właścicielem. Każde następne - jednorazowy kod
  zaproszenia (60 bitów, w bazie tylko skrót, ważny 7 dni).
- **Brak resetu hasła przez administratora** - konsekwencja szyfrowania kluczem z hasła. Od 2.0 jest kod odzyskiwania (niżej).
- **Zmiana hasła** szyfruje cały sejf od nowa w telefonie i podmienia go w jednej transakcji; serwer sprawdza,
  że przyszły dokładnie te same elementy, które ma (inaczej 409 - sejf zmienił się w trakcie).
- **Ustawienia** (tryb, poprawki tickerów, waluta, okres, rachunki) są w sejfie; przy konflikcie wygrywa nowsza
  wersja (znacznik czasu w zaszyfrowanej treści).
- **Migracja**: pliki z IndexedDB poprzedniej wersji są po zalogowaniu przenoszone do pustego sejfu i usuwane
  z urządzenia.
- **CSP** `script-src 'self'`; style inline dozwolone, bo wykresy ustawiają kolory atrybutem style.
  HSTS tylko przy HTTPS (nagłówek X-Forwarded-Proto od Render).
- **Limit prób z adresu IP** opiera się na X-Forwarded-For; jest drugą linią obrony - pierwszą jest blokada konta.
- **Granica**: odszyfrowane pliki trafiają na serwer na czas sesji analizy (w pamięci, max 3 h, kasowane przy
  wylogowaniu). Liczenie wszystkiego w telefonie wymagałoby przepisania silnika - poza zakresem.

### Tryb danych po błędzie wczytania
- Chwilowy błąd przy starcie (zerwane połączenie, przekroczony czas, 502/503/504 – np. gdy telefon uśpi kartę
  podczas budzenia serwera) jest ponawiany do 3 razy; aplikacja nie przechodzi wtedy na dane przykładowe.
- Gdy zapisanego eksportu nie da się przeliczyć (błąd trwały), dane przykładowe pokazywane są tylko na teraz –
  zapisany tryb i pliki w sejfie zostają, przy następnym starcie aplikacja znów próbuje je wczytać.
- Dane przykładowe przy plikach w sejfie są pamiętane tylko po świadomym wyborze („Wróć do danych przykładowych”,
  znacznik `demo:chosen`). Zapisany tryb demo bez tego znacznika (pozostałość po błędzie starszej wersji) jest
  traktowany jak tryb z plikami.

### Wykresy liniowe z przybliżaniem
- Przybliżanie działa w telefonie, bez zapytań do serwera: zakresy 1M/3M/6M/YTD/1R/3L/Całość (tylko te krótsze niż
  dane), przyciski +/−, mini-wykres całego okresu z oknem (przeciągnij brzeg, środek albo stuknij obok),
  uszczypnięcie dwoma palcami; na komputerze przeciągnięcie myszą zaznacza fragment, Ctrl/⌘ + kółko lub gest
  na gładziku przybliża, dwuklik wraca do całości. Jeden palec nadal pokazuje odczyt dnia.
- Serwer wysyła do 1500 punktów na serię (wcześniej 400), żeby po przybliżeniu było widać dzienne ruchy.
- „Ustaw jako okres analiz” zamienia widoczny zakres na okres wszystkich analiz (przeliczenie na serwerze).
- Benchmarki: serie liczone od 100 na początku widocznego okna, pod wykresem zwrot każdej serii w oknie.
  Wartość portfela: pod wykresem zmiana wartości i wpłat w oknie (zmiana wartości zawiera wpłaty).
- Wartość portfela i obsunięcie na Przeglądzie (oraz wykresy kroczące w Statystykach) przybliżają się razem.

### Rynki (stopy USA, notowania, kalendarz makro)
- Dział nie zależy od portfela: ekrany biorą dane z `provider.markets()` (`data/markets.py`), obliczenia są
  w `core/markets.py`. Do źródeł nie wychodzi nic o portfelu ani użytkowniku.
- Krzywa: oficjalny CSV Departamentu Skarbu USA (par yield curve, bieżący i poprzedni rok). Zapasowo FRED
  (bez 2M i 4M), w ostateczności Yahoo (^IRX, ^FVX, ^TNX, ^TYX - tylko 4 punkty). Zapadalność 1,5 mies. pomijam.
- „Tydzień temu” / „miesiąc temu” = ostatnia obserwacja z dnia sprzed 7 dni / miesiąca albo wcześniej
  (weekendy i święta biorą poprzednią sesję). Zmiany rentowności w punktach bazowych, notowań - w procentach.
- „Od początku roku” liczone od ostatniego zamknięcia poprzedniego roku; brak historii daje „–”, nie zero.
- Kalendarz: tygodniowe pliki JSON Forex Factory (ten i przyszły tydzień; drugi bywa niedostępny). Waga danych
  według źródła. Czas w strefie Europe/Warsaw. Pokazuję wydarzenia od 2 godzin wstecz. Najczęstsze tytuły
  tłumaczę na polski, pozostałe zostają po angielsku; kropkę dziesiętną w prognozach zamieniam na przecinek.
- Cache we wspólnym SQLite (tabela kv): krzywa 3 h, notowania 15 min, kalendarz 1 h; przy błędzie sieci wraca
  ostatnia kopia z ostrzeżeniem. Dodatkowo wynik jest pamiętany w sesji przez 10 minut.
- Krzywa w telefonie: nowy typ wykresu `curve` (linie nad osią kategorii, odstępy równe, nie proporcjonalne
  do czasu - jak w większości serwisów finansowych).
- Opis stanu rynku (np. przedziały VIX: <15 spokój, 15–20 zwykła zmienność, 20–30 nerwowość, >30 stres) to
  informacja, nie rekomendacja.

### Porządek nawigacji (przegląd całości)
- Dział „Spółki” nazywa się „Pozycje”: lista obejmuje też ETF-y i CFD, a wycena dotyczy tylko spółek
  („Wycena spółek”). Adresy (#/companies/...) bez zmian.
- Pasek „Okres” pokazuje się tylko na ekranach, na które okres wpływa (`noperiod` w `server/screens/__init__.py`
  - dla działu albo pojedynczego ekranu). Wcześniej był wszędzie, także tam, gdzie nic nie zmieniał.
- Menu „Więcej” i boczny panel na komputerze są pogrupowane (Rynek / Analizy / Konto), pozycje menu mają ikony.
- Kolejność pod-zakładek: od pomiaru do narzędzi. Ryzyko: VaR → Ekspozycje → Long / short → Korelacje → Czynniki →
  Limity → CFD. Trader: kalkulator wielkości pozycji na końcu (to narzędzie, nie statystyka).
- Przewijane poziomo paski (pod-zakładki, okres) wygaszają krawędź, gdy jest coś dalej - widać, że można przewinąć.
- Przegląd zaczyna się od wartości portfela i wyniku; VaR jest w drugim zdaniu i w kafelkach.
- Etykiety po polsku zamiast angielskich skrótów (Maks. obsunięcie, Skuteczność, Oczekiwany wynik transakcji…);
  objaśnienia są nadal szukane pod dawną nazwą (`LABELS_PL` w `server/blocks.py`). Nazwy własne miar (Sharpe,
  Sortino, CAGR, VaR, Profit factor) zostają, bo tak je znajdziesz w literaturze i u brokerów.

### Wygląd: karty, paleta, odstępy
- Bloki z danymi (wykres, liczby, tabela, wiadomości, lista, sekcja zwijana) rysują się jako karty; zdanie
  otwierające, kontrolki i notatki stoją na tle. Front dodaje każdemu blokowi klasę `blk-<rodzaj>` (web/js/blocks.js),
  więc nowy ekran dostaje wygląd bez zmian w CSS. Blok w zwijanej sekcji nie jest kartą w karcie.
- Paleta: ciemniejsze tło i wyraźniejsze warstwy (tło #0c1217 < karta #141c23 < element #1c2630); zieleń i czerwień
  wyników nieco jaśniejsze. Mosiądz bez zmian - to kolor rzeczy dotykalnych i aktywnych.
- Margines boczny 16 px na telefonie (było 20), wewnętrzny odstęp kart 16 px (na komputerze 20), promień 14 px;
  odstęp między kartami 16 px. Wykres w karcie idzie do jej krawędzi, a jego wewnętrzny margines (PAD w charts.js)
  równa się odstępowi karty.
- Dolny pasek: aktywna zakładka ma ikonę na mosiężnej „pigułce”. Menu „Więcej”: pogrupowane listy w kartach.
- Na komputerze kafelki liczb zostają osobnymi kartami (bez zewnętrznej karty), tabela nie ma podwójnej ramki.

### Kalendarz makro: limity Forex Factory
- Na Render plik tygodniowy Forex Factory odpowiadał HTTP 429 (limit zapytań; adresy darmowych instancji są
  współdzielone), a plik „następny tydzień” nie istnieje (404) - usunięty.
- Po 429 (albo innym błędzie) aplikacja nie pyta źródła przez max(30 min, Retry-After) - przerwa zapisana też
  w bazie, więc restart jej nie kasuje. Udany odczyt ważny 6 h.
- Kalendarz i krzywa rentowności zapisują się w tabeli `market_cache` w bazie kont (Neon) - tylko publiczne dane
  rynkowe. Lokalny SQLite na darmowym Render znika przy uśpieniu, więc bez tego każda pobudka zaczynała od zera.
- Drugie źródło: FRED (`fred/releases/dates`, darmowy klucz `FRED_API_KEY`). Dobrane po nazwie publikacji
  (CPI, Employment Situation, PCE, GDP, Retail Sales, FOMC, PPI, JOLTS, zasiłki, UMich…); godziny to stałe pory
  publikacji w Nowym Jorku przeliczone na UTC. Forex Factory ma pierwszeństwo w swoim tygodniu (ma prognozy),
  FRED dokłada kolejne tygodnie. Klucz jest wycinany z komunikatów błędów i logów.
- Nie podszywam się pod przeglądarkę, żeby obejść limity serwisów - używam tylko źródeł, które pozwalają na
  pobieranie przez aplikacje.

### Zgodność z Modern Web Guidance (GoogleChrome/modern-web-guidance)
Przejrzane przewodniki dotyczące tej aplikacji; pozostałe (karuzele, WebGL, passkeys, WebMCP, wbudowane AI…) nie mają
tu zastosowania.
- **Dialog**: arkusze edycji to natywny `<dialog>` otwierany `showModal()` z `closedby="any"` i `aria-labelledby`.
  Fokus, Esc, gest „wstecz”, wyłączenie strony i powrót fokusu robi przeglądarka - usunięty ręczny kod i własna
  zasłona `#sheet-backdrop`. Przewijanie nie przechodzi na stronę (`overscroll-behavior: contain` na dialogu
  i `::backdrop`). Zamknięcie dotknięciem tła dla przeglądarek bez `closedby` - test położenia palca, nie celu.
- **Powiększanie tekstu (respect-os-text-scale)**: `<meta name="text-scale" content="scale">`, wszystkie rozmiary
  pisma w `rem`, punkty przełamania w `em`, wysokości pasków w `rem`; rozmiaru korzenia nie ustawiamy. Test: przy
  tekście 200% nic nie wystaje w poziomie (etykiety dolnego paska i tytuł skracają się wielokropkiem).
- **Wskazówki przewijania (scrollability-affordance-hints)**: wygaszanie krawędzi pasków w czystym CSS (maska
  i animacja sterowana własną osią przewijania, `@property`), bez nasłuchu `scroll`. Przeglądarki bez
  `animation-timeline` - `IntersectionObserver` na skrajnych elementach (format.js `scrollHints`).
- **Motyw przeglądarki (browser-ui-theming)**: `accent-color`, `scrollbar-color`, `::selection`; tabele mają zwykły
  pasek przewijania (`scrollbar-width: thin` jest za mały do chwytania). Kolor paska przeglądarki i manifestu =
  nowe tło. Ukryte paski przewijania tylko tam, gdzie jest wygaszona krawędź.
- **Rozwijanie sekcji (accordion, animate-to-intrinsic-sizes)**: `<details>` animowane przez `::details-content`
  i `interpolate-size: allow-keywords`; przy „ogranicz ruch” bez animacji. Podpowiedzi metryk zostają na siatce
  `0fr → 1fr` (działa wszędzie; skaner przewodnika szuka tylko sztuczki z `max-height`).
- **Przejścia (same-document-transitions)**: zmiana ekranu z krótkim przenikaniem `startViewTransition` - tylko przy
  nawigacji, nie przy przeliczeniu parametrów, i nie przy „ogranicz ruch”. Gdy element z fokusem znika, fokus
  trafia na `<main>`. Podczas przejścia `<html data-transition>` (testy czekają na jego zniknięcie).
- Bez zmian, bo już zgodne: formularz logowania (`autocomplete`, `required`, typy pól), treść tylko przez
  `textContent` (bez `innerHTML`), `:focus-visible`, `prefers-reduced-motion`, `color-scheme`.
- Świadomie pominięte: jasny motyw (aplikacja jest tylko ciemna; `color-scheme: dark` to deklaruje), kolory
  w `oklch` (obecna paleta jest sprawdzona pod kątem kontrastu i daltonizmu).


### Widżet Claude na ekranie głównym (Android)
- Widżet nie ma dostępu do konta ani sejfu (nie może przechowywać tokenu logowania), więc skład dostaje od użytkownika
  jako krótki tekst (do 500 znaków): `XTBA1 PLN T=… K=… D=… FX=USD:3.64 TICKER*mnożnik[*waluta]@cena …`.
  Tekst generuje serwer z bieżącej sesji analizy (`GET /api/session/<sid>/widget`, tylko po zalogowaniu);
  użytkownik sam go udostępnia albo kopiuje. Do serwera nie trafia nic nowego - sesja i tak liczy na odszyfrowanych plikach.
- Wartość w widżecie = K + Σ mnożnik × cena × kurs. K to część stała (gotówka w walucie bazowej, stała część wyniku CFD,
  pozycje bez tickera Yahoo i najmniejsze pozycje, gdy tekst byłby za długi). W dniu składu wartość widżetu równa się
  wartości w aplikacji (test). Gotówka w innej walucie to pozycja na kursie (np. `USDPLN=X`), więc zmienia się z kursem.
- Ceny: publiczny `GET /api/quotes` (bez logowania, bez bazy) zwraca [ostatnia cena, poprzednie zamknięcie] z Yahoo Finance
  (yfinance, jedno zapytanie na wszystkie tickery, pamięć 5 min). Przyjmuje do 60 tickerów, tylko znaki `A-Z a-z 0-9 . ^ = -`,
  limit 120 zapytań na adres IP w 10 minut. Zwraca wyłącznie dane rynkowe.
- „Zmiana dnia” to zmiana od zamknięcia poprzedniej sesji każdego instrumentu (w weekend: zmiana z piątku).
- W trybie demo przycisk jest ukryty - zmyślone ceny demo nie pasowałyby do notowań na żywo.
- Kolory widżetu dobrał kreator widżetów Claude (jasny róż / śliwka); zmiana koloru to prośba do Claude o zmianę widżetu.

### Wartość teraz: handel przed sesją i po sesji w USA
- Jedno źródło cen „teraz” (`data/quotes.py`) dla karty na Przeglądzie, listy pozycji i widżetu (`/api/quotes`).
  Dwa zapytania do Yahoo na listę: dzienne świece (oficjalne zamknięcia) i świece 5-minutowe z `prepost=True` -
  to drugie tylko dla tickerów z USA (bez sufiksu giełdy, nie `^`, `=X`, `=F`). Wspólna pamięć 5 minut.
- Sesję rozpoznaję po czasie ostatniej świecy w Nowym Jorku: 4:00-9:30 przed sesją, 9:30-16:00 sesja,
  16:00-20:00 po sesji. Świeca sesji starsza niż 30 minut = sesja zakończona bez handlu po sesji.
- Zmiana dnia liczona od zamknięcia poprzedniej sesji: przed sesją od wczorajszego (więc to sam premarket), po
  sesji od wczorajszego (dzień + after-hours). Osobno „sam handel przed/po sesji” = od ostatniego oficjalnego
  zamknięcia. Widżet dostaje [cena teraz, zamknięcie odniesienia] - format bez zmian, zmienia się tylko cena.
- Wartość teraz = część stała + Σ mnożnik × cena teraz × kurs teraz (`server/widget.py`, `portfolio_legs`) - ta
  sama rozkładówka co tekst widżetu, ale bez skracania do 500 znaków. Przy cenach z dnia składu równa się
  wartości w aplikacji (test). Kursy walut też bieżące (`USDPLN=X` itd.).
- Karta jest nowym rodzajem bloku `live`: serwer podaje adres, telefon dociąga dane po narysowaniu ekranu
  (`GET /api/session/<sid>/live`). Przegląd nie czeka na sieć; przy błędzie karta znika.
- Lista pozycji bierze ceny z tego samego źródła (jednym zapytaniem), a z karty spółki w Yahoo już tylko terminy
  raportów i wiadomości - mniej zapytań, spójne liczby z kartą na Przeglądzie.
- Demo: akcje i ETF-y z USA mają zmyślony premarket (±1,5%) od ceny z dnia składu.
- Poza zakresem: handel poza sesją dla CFD na indeksy USA (XTB notuje je prawie całą dobę, ale Yahoo podaje indeks
  tylko w sesji) - można by je wyceniać kontraktami terminowymi (np. ES=F), ale to inna cena niż w XTB.

### Pozycje dodane ręcznie
- Każda waluta = wirtualny rachunek „Ręczne XXX” w formacie sparsowanego eksportu (data/manual.py): otwarta pozycja
  BUY + wpłata równa kosztowi + zakup akcji, wszystko w dniu zakupu (12:00). Kwoty w walucie giełdy, bo rachunek ma
  walutę instrumentu - bez przeliczeń przy zapisie. Silnik (wycena, wyniki, ryzyko, widżet) się nie zmienia.
- Wpłata zamiast zakupu z gotówki XTB: pieniądze na pozycję spoza eksportu przyszły spoza portfela; gdyby zabrać
  je z gotówki XTB, gotówka zeszłaby poniżej zera, a TWR by się przekłamał. Zakup w XTB po dacie eksportu = wgraj
  nowy eksport (i usuń pozycję ręczną).
- Rachunek ręczny nie ma własnej daty raportu (as_of = None): skład z XTB zostaje „z dnia eksportu”, a wycena prawdziwych
  danych i tak idzie do dziś, więc zakupy po dacie eksportu też się liczą.
- Ręczna cena nie steruje skalą notowań (core/portfolio.py, MANUAL_COMMENT): pozycja z XTB z ceną w innej skali
  jest kotwiczona do cen transakcji (split, pensy), ale literówka użytkownika zmieniałaby wartość - dlatego ręczna
  pozycja zawsze idzie za notowaniami, a rozbieżność >25% od notowań z dnia zakupu daje ostrzeżenie.
- Dane: ustawienie `manual` w sejfie (szyfrowane w telefonie, jak poprawki tickerów); na serwer trafia z plikami
  przy tworzeniu sesji (`POST /api/session`, pole `manual`) i przy edycji (`PUT /api/session/<sid>/manual` - najpierw
  przeliczenie i walidacja na serwerze, potem zapis w sejfie). W demo pomijane.
- Walidacja: giełda z listy (`exchanges()` w /api/health), symbol [A-Z0-9-]{1,12} (końcówka „.US” itp. jest
  ucinana), ilość i cena > 0 (przecinek dozwolony), data 1990…dziś, do 100 pozycji. Nowa waluta = nowy rachunek
  od razu wliczony; rachunek odznaczony wcześniej zostaje odznaczony po edycji.


### Wersja 2.0
- **Kopia ekranów w telefonie** (`web/js/snapshot.js`): gotowe odpowiedzi serwera, zaszyfrowane kluczem sejfu, w osobnej bazie
  IndexedDB. Zapisywane są ekrany w domyślnym ustawieniu kontrolek. Zmiana danych lub widoku czyści całość (prościej i pewniej
  niż wersjonowanie); licznik `epoch` nie dopuszcza do zapisania odpowiedzi sprzed zmiany. Service worker dalej nie dotyka `/api`.
- W trybie kopii nic nie wysyłamy i nie zmieniamy ustawień; pasek zawsze podaje datę danych. Zdarzenia `online`
  i powrót do aplikacji same wznawiają połączenie. Nowa wersja nie przeładowuje strony, gdy ktoś coś wpisuje.
- **Wartość teraz a skala cen**: mnożnik liczymy z ceny w skali źródła, nie z ceny dopasowanej do transakcji.
- **Bufor notowań**: cena pobrana przed końcem dnia UTC jest uznawana za tymczasową i pobierana ponownie następnego dnia.
- **Jedna zmiana dnia**: lista, karta i Przegląd biorą ją z `live_value` (cena i kurs waluty).
- **Przegląd jest „na dziś”** i ignoruje okres analizy; okna w tabeli kończą się na ostatniej sesji, a wynik to zmiana kapitału bez wpłat.
- **Warto sprawdzić**: progi 14 dni (eksport), 15% (ruch do stop outu), 10% (obsunięcie) są umowne. Same fakty, bez zaleceń.
- **Dywidendy**: podatek księgowany osobno łączymy z ostatnią wypłatą tego instrumentu sprzed najwyżej 10 dni. Szacunek na rok
  skaluje wypłaty liczbą sztuk z kwoty na akcję w komentarzu XTB, a bez niej największym stanem z 45 dni przed wypłatą (ostrożniej).
- **Karta pozycji**: rozbicie z tej samej atrybucji co Wyniki; suma kart + odsetki rachunku = wynik całkowity (test).
- **Kod odzyskiwania**: 100 bitów, te same PBKDF2 + HKDF co hasło, jednorazowy. Serwer nie zdradza, czy konto ma kod.
  Blokada konta po złych hasłach nie obejmuje kodu (nie da się go zgadnąć, a obcy mógłby odciąć właściciela); zostaje limit prób z adresu IP. Tabela `recovery` powstaje sama przy starcie (`CREATE TABLE IF NOT EXISTS`); starsza wersja aplikacji ją ignoruje.
- **Najwyżej 2 sesje obliczeń na konto** w pamięci serwera (512 MB); starsza znika, a klient w razie potrzeby odtwarza ją sam.
- **Motyw** jest ustawieniem urządzenia, poza sejfem. Domyślnie ciemny, żeby aktualizacja nikomu nie zmieniła wyglądu.
- Jasna paleta serii przeszła kontrolę rozróżnialności dla daltonistów i kontrast co najmniej 3:1 na białym tle.
- **Zmiana hasła wymienia token** także na urządzeniu, które ją robi. Token pełni rolę wersji klucza: karta otwarta wcześniej ma w pamięci
  stary klucz i nie może nim już nic zapisać (dawniej jeden taki zapis blokował cały sejf). Sprawdzenie i podmiana są w jednej transakcji.
- **Odcisk kopii**: z kopią ekranów zapisujemy, z jakich plików i ustawień powstała. Inny odcisk przy połączeniu (zmiana na drugim
  urządzeniu) czyści kopię - inaczej kwoty w złotych mogłyby być podpisane jako dolary.
- **Limit sejfu 36 MB** (było 80 MB): zmiana hasła i odzyskiwanie wysyłają cały sejf jednym żądaniem, a limit żądania to 40 MB.
- **CFD a kurs waluty**: od kursu zależy otwarty wynik CFD, nie nominał. W wartości teraz i w widżecie wynik CFD jest razem z gotówką osobną
  nogą na kursie; format tekstu widżetu się nie zmienił, ale tekst trzeba udostępnić ponownie, żeby widżet liczył poprawnie.
- **CAGR** pokazujemy od ok. 11 miesięcy historii; wcześniej roczna stopa z kilku tygodni to przypadkowa, wielka liczba.
- **„Ile naprawdę zarabiam”**: zysk (wartość minus wpłaty netto) dzielony przez najwyższy dotychczasowy stan kapitału. Zwykłe dzielenie przez
  bieżące wpłaty netto zawyżałoby procent po wypłacie. W wybranym okresie kapitałem jest wartość z jego początku plus późniejsze wpłaty.
- **Porównanie z indeksem na tym wykresie**: te same wpłaty i wypłaty w te same dni, włożone w indeks - bez prowizji, podatku i kosztów
  przewalutowania. Zestawienie własnego zysku od wpłat ze zwykłą stopą zwrotu indeksu byłoby nieuczciwe, bo indeks „miałby” cały kapitał
  od pierwszego dnia. Stopę zwrotu obok indeksu (TWR) pokazują „Wynik w okresach” i Wyniki → Benchmarki.
- **Nasdaq 100 na tym wykresie jest zawsze**, obok indeksu z Ustawień (gdy to ten sam indeks, jest jedna linia). To indeks cenowy, bez dywidend.
