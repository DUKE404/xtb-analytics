# Raport jakości wersji 2.0 (22.12.2026)

## Co uruchomiono
| Zakres | Wynik |
|---|---|
| Testy silnika, API i kont (pytest, SQLite) | przechodzą, 1 pominięty (wymaga Postgresa) |
| Testy w przeglądarce (Playwright, Chromium, ekran telefonu i komputera) | przechodzą |
| Testy kont, sejfu i kodu odzyskiwania na lokalnym Postgresie 16 | przechodzą |
| Migracja: baza założona przez 1.x -> 2.0 -> powrót do 1.x (lokalny Postgres 16) | dane i logowanie zachowane |
| Testy regresji uruchomione na starszym kodzie | nie przechodzą, czyli wykrywają naprawione błędy |

Ostatnie pełne uruchomienie: 385 testów silnika, API i kont (1 pominięty) oraz 55 testów w przeglądarce. Polecenie: `python -m pytest -p no:logging -q`.

## Pomiar startu (Chromium, komputer w chmurze, dane przykładowe, po 2 próby)
| Czas do pokazania portfela | 1.x | 2.0 |
|---|---|---|
| Serwer gotowy | 0,9-1,0 s | 0,2-0,4 s |
| Serwer budzi się 10 s (symulacja) | 11,5-11,6 s | 0,2-0,3 s, dane z ostatniego połączenia |

Na telefonie czasy będą inne. Pierwsze logowanie na urządzeniu nadal czeka na serwer.

## Niezależny audyt
Trzech recenzentów (agenci AI, bez udziału w pisaniu kodu) zgłosiło 36 uwag; część się pokrywała.
- **Liczby (12)**: poprawione wszystkie.
- **Bezpieczeństwo i stan aplikacji (10)**: poprawione wszystkie.
- **UX i wartość (14)**: poprawione 13. Częściowo: pola dotyku nagłówków tabel (26 px) i przycisku waluty (36 px) są mniejsze niż
  zalecane 44 px, ale większe niż minimum 24 px z WCAG 2.2.

## Czego nie sprawdzono
- Prawdziwy telefon (Android, iOS), Safari, Firefox, czytnik ekranu.
- Prawdziwy eksport XTB w wersji 2.0 - testy używają pliku przykładowego w tym samym formacie.
- Bieżące notowania Yahoo i NBP na serwerze Render oraz sam Render i Neon (wersja nie jest wdrożona).
- Obciążenie wieloma użytkownikami naraz.
- Wpływ zmian na korzystanie z aplikacji: brak analityki, więc oceny UX i retencji są eksperckie.
