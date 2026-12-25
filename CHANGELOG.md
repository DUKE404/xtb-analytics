# Zmiany

## 2.0.3

- „Ile naprawdę zarabiam”: Nasdaq 100 jako stała druga linia porównania, obok indeksu z Ustawień; różnica liczona wobec każdego.

## 2.0.2

- „Ile naprawdę zarabiam” liczy się od nowa dla wybranego okresu (1M, 3M, YTD, przesuwanie suwaka) i pokazuje obok te same wpłaty
  w wybranym indeksie, z różnicą w kwocie i w punktach procentowych. Linia TWR zniknęła z tego wykresu: jest w tabeli „Wynik w okresach”.
- Przyciski zakresu na wykresach zaczynają od ostatniego zamknięcia przed okresem, tak jak tabela „Wynik w okresach”.

## 2.0.1

- Przegląd: wykres procentowy „Ile naprawdę zarabiam” (zysk od wpłaconego kapitału obok stopy zwrotu TWR).
- Naprawione: data wyceny w nagłówku nachodziła na treść ekranu.

## 2.0.0 (22.12.2026)

### Nowe
- Natychmiastowy start: ostatnie ekrany od razu z zaszyfrowanej kopii w telefonie, także bez sieci.
- Karta pozycji: wynik rozbity na cenę, walutę, dywidendy i koszty, transakcje na wykresie, udział w ryzyku.
- Wyniki → Dywidendy: wypłaty netto, kto płacił, historia, szacunek na 12 miesięcy.
- Kod odzyskiwania konta i nowe hasło bez utraty sejfu.
- „Warto sprawdzić” na Przeglądzie oraz wynik w okresach obok indeksu.
- Zamknięte pozycje z łącznym wynikiem, pod listą.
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
- Kurs waluty zmieniał w „wartości teraz” cały nominał CFD zamiast samego wyniku. Widżet: skopiuj jego tekst ponownie.
- Zapis z karty otwartej przed zmianą hasła mógł trwale zablokować sejf.
- Portfel złożony tylko z pozycji ręcznych był wyceniany na dzień ostatniego zakupu.
- Otwarte jednocześnie kupno i sprzedaż tego samego CFD wyglądały jak pozycja zamknięta.
- Instrument bez notowań pokazywał zmianę dnia 0,00%.
- Po nieudanym wczytaniu portfela dane przykładowe pojawiały się bez trwałego wyjaśnienia, a zmiany w nich trafiały do ustawień portfela.
- Martwy przycisk „Usuń” przy rachunku „Ręczne …”.
- Nowa wersja potrafiła przeładować stronę w trakcie wpisywania.
- Nieoczekiwany błąd serwera pokazywał treść wyjątku.
- Ucięte dolne części liter w tytułach.

### Baza danych i limity
- Sejf: do 36 MB na konto (było 80 MB), żeby zawsze dało się zmienić hasło.
- Nowa tabela `recovery`, tworzona automatycznie. Istniejące dane bez zmian; powrót do 1.x jest możliwy.
