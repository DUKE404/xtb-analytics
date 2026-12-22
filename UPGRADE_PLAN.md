# Plan wersji 2.0

Oceny 1–10 są **eksperckie, nie z pomiarów**. W = wartość, Wi = widoczność, R = retencja, Cz = częstotliwość, P = przewaga,
Pe = pewność, K = koszt, Ry = ryzyko regresji, U = utrzymanie.

| # | Zmiana | W | Wi | R | Cz | P | Pe | K | Ry | U | Decyzja |
|---|---|--|--|--|--|--|--|--|--|--|---|
| 1 | Wartość teraz odporna na skalę notowań | 10 | 4 | 8 | 9 | 5 | 10 | 2 | 3 | 1 | P0 |
| 2 | Zamknięcia odświeżane następnego dnia | 9 | 3 | 7 | 9 | 4 | 10 | 1 | 2 | 1 | P0 |
| 3 | Jedna zmiana dnia we wszystkich miejscach | 8 | 5 | 6 | 9 | 5 | 10 | 2 | 3 | 1 | P0 |
| 4 | Awaria źródła ≠ brak zdarzeń | 7 | 4 | 5 | 6 | 4 | 9 | 1 | 1 | 1 | P0 |
| 5 | Natychmiastowy start i praca offline (szyfrowana kopia) | 10 | 10 | 10 | 10 | 8 | 9 | 6 | 6 | 4 | P1 |
| 6 | Karta pozycji: transakcje, wynik z rozbiciem, wykres | 10 | 9 | 8 | 8 | 6 | 9 | 5 | 2 | 2 | P1 |
| 7 | Dywidendy: historia, stopa, szacunek 12 mies. | 9 | 8 | 8 | 5 | 6 | 8 | 4 | 1 | 2 | P1 |
| 8 | Nowy Przegląd: jedna liczba, okresy vs rynek, „Warto sprawdzić” | 9 | 10 | 8 | 10 | 6 | 8 | 4 | 5 | 2 | P1 |
| 9 | Kod odzyskiwania konta | 9 | 5 | 9 | 1 | 6 | 10 | 5 | 5 | 2 | P1 |
| 10 | Lista pozycji jako wiersze, nie tabela | 8 | 9 | 7 | 9 | 3 | 9 | 3 | 4 | 1 | P1 |
| 11 | Wydarzenia (raporty, dywidendy, wiadomości) osobno | 6 | 6 | 5 | 5 | 3 | 8 | 2 | 3 | 1 | P2 |
| 12 | Odświeżanie po powrocie do aplikacji | 8 | 5 | 7 | 9 | 3 | 9 | 2 | 3 | 1 | P2 |
| 13 | Cofanie usunięcia ręcznej pozycji | 6 | 4 | 3 | 2 | 3 | 9 | 1 | 1 | 1 | P2 |
| 14 | Jasny motyw | 5 | 7 | 4 | 6 | 2 | 7 | 3 | 3 | 3 | P2 |
| 15 | Naprawa „Usuń” dla rachunku ręcznego | 5 | 3 | 2 | 1 | 1 | 10 | 1 | 1 | 1 | P2 |
| 16 | Limit sesji na konto, bezpieczne komunikaty błędów | 5 | 1 | 3 | 5 | 1 | 9 | 1 | 2 | 1 | P2 |
| 17 | Import z innych brokerów | 7 | 6 | 6 | 2 | 6 | 4 | 9 | 6 | 9 | P3 |
| 18 | Powiadomienia o progach i raportach | 7 | 7 | 8 | 6 | 5 | 5 | 8 | 4 | 7 | P3 (wymaga działającego serwera) |
| 19 | Rozliczanie strat z lat ubiegłych w PIT | 6 | 3 | 2 | 1 | 5 | 6 | 4 | 5 | 4 | P3 |
| 20 | Benchmarki z dywidendami | 5 | 2 | 2 | 4 | 3 | 6 | 3 | 3 | 2 | P3 |
| 21 | Cel oszczędzania z prognozą | 5 | 6 | 5 | 3 | 3 | 4 | 4 | 2 | 3 | P3 |
| 22 | Logowanie do XTB | – | – | – | – | – | – | – | – | – | REJECTED (zasada projektu, bezpieczeństwo) |
| 23 | Sygnały kup/sprzedaj | – | – | – | – | – | – | – | – | – | REJECTED (zasada projektu) |
| 24 | Grywalizacja, serie dni | 2 | 5 | 3 | 5 | 1 | 7 | 4 | 2 | 4 | REJECTED (zachęca do nadmiernego handlu) |
| 25 | Społeczność i porównywanie portfeli | 3 | 5 | 4 | 3 | 1 | 6 | 10 | 5 | 10 | REJECTED (sprzeczne z prywatnością) |

- **Quick wins:** 2, 4, 13, 15, 16 · **High impact:** 3, 8, 10, 12 · **Strategiczne:** 5, 6, 7, 9
- **Uproszczenia:** Przegląd bez paska „Okres”, bez powtórzonego składu i podwójnych kafelków; Lista bez drugiego wykresu tych samych zmian.
- **Połączyć lub usunąć:** tabela składu z Przeglądu → Pozycje; raporty i wiadomości z Listy → Wydarzenia; pełna tabela zostaje zwinięta.
