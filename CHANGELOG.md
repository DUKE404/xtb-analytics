# Zmiany

## 2.0.0 (gałąź `wersja-2.0`, niewdrożona)

### Nowe
- Natychmiastowy start: ostatnie ekrany od razu z zaszyfrowanej kopii w telefonie, także bez sieci.
- Karta pozycji: wynik rozbity na cenę, walutę, dywidendy i koszty, transakcje na wykresie, udział w ryzyku.
- Wyniki → Dywidendy: wypłaty netto, kto płacił, historia, szacunek na 12 miesięcy.
- Kod odzyskiwania konta i nowe hasło bez utraty sejfu.
- „Warto sprawdzić” na Przeglądzie oraz wynik w okresach obok indeksu.
- Jasny motyw (domyślny zostaje ciemny).

### Zmienione
- Przegląd: jedna wartość portfela zamiast trzech, bez paska okresu i bez powtórzonej tabeli składu.
- Pozycje: czytelna lista zamiast tabeli z 10 kolumnami; pełna tabela jest zwinięta pod listą. Raporty i wiadomości w zakładce Wydarzenia.
- Wykres obsunięcia przeniesiony do Wyniki → Statystyki.
- Odświeżanie notowań i wyceny po powrocie do aplikacji; usunięcie pozycji ręcznej można cofnąć.

### Naprawione
- Zła „wartość teraz” po splicie albo przy notowaniach w innej jednostce niż transakcje (także w widżecie).
- Cena z trwającej sesji zostawała w buforze jako zamknięcie.
- Zmiana dnia na liście pomijała ruch walut i różniła się od Przeglądu.
- Awaria źródła wyglądała jak brak zapowiedzianych raportów.
- Martwy przycisk „Usuń” przy rachunku „Ręczne …”.
- Nowa wersja potrafiła przeładować stronę w trakcie wpisywania.
- Nieoczekiwany błąd serwera pokazywał treść wyjątku.
- Ucięte dolne części liter w tytułach.

### Baza danych
- Nowa tabela `recovery`, tworzona automatycznie. Istniejące dane bez zmian; powrót do 1.x jest możliwy.
