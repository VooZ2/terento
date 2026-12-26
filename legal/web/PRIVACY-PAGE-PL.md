# Prywatność

Informacja dotyczy witryny Terento, aplikacji macOS i instalatora webowego. Korzystanie z nich nie wymaga konta. Mapy i dane urządzenia pozostają na Twoim Macu lub w przeglądarce; ograniczona diagnostyka i statystyki opisane poniżej są wysyłane oddzielnie.

## Kontakt

Administrator danych: osoba prywatna. Przeczytaj [O Terento](/pl/about/) lub napisz do [privacy@terento.app](mailto:privacy@terento.app) w sprawie danych.

## Diagnostyka aplikacji

W aplikacji pobranej z terento.app dwa strumienie są domyślnie włączone, aby poprawiać niezawodność i zgodność. Podczas instalacji nie ma wyboru udostępniania. Każdy strumień można wyłączyć w **Terento → Diagnostics** bez ograniczania aplikacji. Zatrzymuje to przyszłe wysyłanie i usuwa niewysłaną kolejkę tego strumienia. Wysłanych raportów nie można usunąć z aplikacji; żądania dotyczące prywatności kieruj na adres powyżej.

- **Zgodność:** model i oprogramowanie zegarka, wersje aplikacji i macOS, dostawca/mapy, wynik instalacji i ograniczone techniczne informacje o błędach, a także krótkie informacje o przebiegu łączenia zegarka, sprawdzania modelu i wczytywania katalogu map oraz o tym, dlaczego instalacja nie mogła się rozpocząć, grupowane losowym kodem tworzonym przy każdym uruchomieniu aplikacji.
- **Zgodność, od wersji 1.4.0:** także powód, dla którego zegarek się nie połączył lub katalog map się nie wczytał. Jeśli zegarek jest zajęty: które z tych aplikacji działają na Macu (Garmin Express lub jego usługa w tle, OpenMTP, MacDroid, Android File Transfer, Image Capture) i czy macOS wskazuje, że jakiś program zajmuje zegarek; inne aplikacje nie są zgłaszane. Jeśli zegarek jest połączony w trybie, którego Terento nie może użyć: kod produktu USB, który oznacza rodzaj produktu, a nie Twój zegarek, oraz rodzaj połączenia USB. Jeśli katalog się nie wczytał: jeden powód ze stałej listy (katalog niedostępny lub niezgodny, brak połączenia z internetem, przekroczony czas oczekiwania, błąd serwera, nieczytelna odpowiedź).
- **Użycie map:** dostawca, mapa/region, wynik pobrania lub instalacji, czas, build aplikacji i losowe identyfikatory operacji/zdarzeń. Własne importy `.img` są wyłączone z tego strumienia.

Raporty nie zawierają Garmin Unit IDs, wartości numerów seryjnych, kont, lokalnych ścieżek, map ani surowych logów. Raporty indywidualne są prywatne; publikowane są tylko sprawdzone zbiorcze wyniki zgodności. Podstawą jest uzasadniony interes w poprawie niezawodności i obsługi urządzeń, zgodnie z art. 6 ust. 1 lit. f RODO.

**Wersja z Mac App Store.** Oba strumienie są wyłączone, dopóki nie zdecydujesz się udostępniać danych. Po udanej instalacji lub aktualizacji mapy Terento pyta, czy udostępniać wyniki instalacji Terento; nic nie jest wybrane z góry. **Share** włącza oba strumienie i udostępnia także tę instalację lub aktualizację; **Don't share** pozostawia oba wyłączone. Po **Not now** nic nie jest udostępniane, a Terento zapyta jeszcze raz po następnej udanej instalacji lub aktualizacji, potem już nie. Wersje do 1.2.2 włącznie pytają tylko po instalacji, oferują tylko **Share** i **Not now** i zapisują **Not now** jako brak zgody na udostępnianie; od wersji 1.3.0 Terento zapyta jeszcze raz, jeśli w jednej z tych wersji odmówiono. Wybór można zmienić w dowolnym momencie w **Terento → Diagnostics**. W tej wersji podstawą jest zgoda, zgodnie z art. 6 ust. 1 lit. a RODO; jej wycofanie zatrzymuje przyszłe wysyłanie i nie wpływa na dane już wysłane. Raporty z tej wersji mają w wersji aplikacji oznaczenie App Store.

## Instalator webowy

Instalator webowy pozwala instalować mapy na zegarku z Google Chrome, Microsoft Edge, Opery lub Brave na komputerze, bez aplikacji. Przeglądarka odczytuje z zegarka na Twoim komputerze to, czego potrzebuje, np. model, wolne miejsce i mapy.

Gdy wybierzesz mapę, serwer Terento pobiera ją od pierwotnego dostawcy i przekazuje do Twojej przeglądarki. Kopia powstaje tylko dla Twojego żądania, nie jest udostępniana innym i jest usuwana, gdy przeglądarka ją otrzyma, albo po dwóch godzinach, jeśli nie zostanie odebrana. Dostawca widzi serwer Terento, nie Ciebie. Dla każdej kopii serwer zapisuje informację o mapie (dostawca, mapa, region i wydanie), jej rozmiarze, tym, ile dotarło do przeglądarki, czasach, wyniku i wersji instalatora webowego, bez danych o Tobie, Twojej przeglądarce czy zegarku. Te zapisy są przechowywane przez 24 miesiące.

Strona wysyła do Terento krótkie informacje o każdym kroku, które nie pozwalają Cię zidentyfikować: czy tej przeglądarki można użyć, czy zegarek się połączył i jak zakończyła się każda instalacja, aktualizacja lub usunięcie mapy. Zawierają one:

- model zegarka, wersję jego oprogramowania i kod modelu USB (taki sam dla każdego zegarka tego modelu)
- system operacyjny i przeglądarkę z ich główną wersją
- wersję instalatora webowego, taką samą dla wszystkich użytkowników
- dostawcę, mapę, przedział rozmiaru oraz to, czy była to nowa instalacja, czy aktualizacja
- krok, który się nie powiódł, stały kod przyczyny, standardowe kody błędów przeglądarki, naszego serwera lub zegarka oraz czas zapisu i sprawdzania
- losowy kod tworzony przy każdym otwarciu strony, aby połączyć kroki jednej wizyty

Nigdy nie zawierają numeru seryjnego ani Unit ID zegarka, Twojego adresu IP, nazw plików, listy map na zegarku ani tekstu błędów. Adres IP jest używany w pamięci serwera, aby ograniczyć liczbę żądań z jednego komputera; nie jest zapisywany w bazie danych i jest okresowo usuwany, także przy ponownym uruchomieniu serwera. Informacje te pokazują nam, które zegarki, systemy i przeglądarki działają, i pomagają naprawiać błędy. Udane i nieudane instalacje oraz aktualizacje map są też liczone w statystykach instalacji Terento, razem z tymi wykonanymi w aplikacji; strona [Kompatybilność](/pl/compatibility/) pokazuje, ile udanych instalacji wykonano aplikacją, a ile instalatorem webowym. Podstawą jest uzasadniony interes zgodnie z art. 6 ust. 1 lit. f RODO. Na stronie nie ma przełącznika; skontaktuj się, aby zgłosić sprzeciw. Pojedyncze informacje są prywatne i przechowywane przez 24 miesiące.

Część danych zostaje w Twojej przeglądarce, nie na naszym serwerze: które mapy instalator webowy zainstalował i na którym zegarku, aby później bezpiecznie je aktualizować lub usuwać, tymczasowa kopia mapy do czasu instalacji oraz wybrany język. Aby rozpoznać zegarek, zapisuje jednokierunkowy kod utworzony z danych zegarka i losowej wartości, z którego nie da się odtworzyć numeru seryjnego. Wyczyszczenie w przeglądarce danych witryny instalatora webowego usuwa to wszystko. Podobnie jak reszta witryny, strona instalatora webowego również ładuje statystyki witryny Umami, opisane poniżej.

## Połączenia witryny i aplikacji

Żądania do witryny, instalatora webowego, API, katalogu i aktualizacji mogą ujawniać adres IP i metadane dostawcom hostingu i zabezpieczeń. W aplikacji mapy są pobierane bezpośrednio z Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps lub T-MZ; do tych połączeń mają zastosowanie ich zasady prywatności. Kontrola aktualizacji przy uruchomieniu pobiera informacje o wydaniu, nie aplikację. Wersja z Mac App Store nie sprawdza aktualizacji; aktualizacje dostarcza Apple. Pobrania, aktualizacje i oceny w App Store przetwarza Apple zgodnie ze swoją [polityką prywatności](https://www.apple.com/legal/privacy/). Apple przekazuje Terento statystyki pobrań oraz, tylko jeśli zgodzisz się udostępniać dane analityczne twórcom aplikacji, raporty awarii i statystyki użycia.

**Obraz urządzenia.** Gdy urządzenie Garmin jest podłączone, aplikacja pokazuje obraz jego modelu. Aplikacja pobrana z terento.app pobiera ten obraz z serwera Terento albo z serwera obrazów Garmin (`res.garmin.com`); w przypadku niektórych modeli najpierw otwiera publiczną stronę produktu danego modelu w `garmin.com`, aby znaleźć obraz. Garmin otrzymuje wtedy Twój adres IP i standardowe dane żądania, w tym nazwę i wersję aplikacji, a z żądanego adresu wynika, którego modelu dotyczy obraz. Serwery Garmin mogą ustawiać pliki cookie; pozostają one w pamięci samej aplikacji i są wysyłane tylko do Garmin. Żądanie nie zawiera numeru seryjnego, Unit ID ani danych konta lub map. Obraz jest przechowywany na Twoim Macu. Do tych połączeń ma zastosowanie [polityka prywatności Garmin](https://www.garmin.com/en-US/privacy/global/). Wersje z Mac App Store do 1.2.1 włącznie nie wysyłają żądań do Garmin i pokazują własny obraz Terento; nowsze wersje pobierają obraz tak samo jak aplikacja pobrana z terento.app.

Połączenia dostarczają treści i żądane funkcje oraz chronią przed nadużyciami. Przetwarzanie dla bezpieczeństwa opiera się na uzasadnionym interesie zgodnie z art. 6 ust. 1 lit. f RODO.

## Pomoc i publiczne zgłoszenia

Gdy piszesz do nas, otrzymujemy adres, wiadomość i załączniki, aby odpowiedzieć i zbadać problem. Nie wysyłaj map, danych logowania ani prywatnych identyfikatorów urządzeń. Obsługa opiera się na uzasadnionym interesie w odpowiadaniu na prośby i utrzymaniu aplikacji.

Zgłoszenie GitHub jest oddzielne od automatycznej diagnostyki: sprawdzasz i wysyłasz je samodzielnie, a treść i nazwa konta mogą być publiczne. Obowiązuje [polityka GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Dobrowolne wsparcie odbywa się przez [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), przetwarzające dane płatnicze na własnych zasadach.

## Raporty pomocy

Gdy aplikacja oferuje wysłanie raportu pomocy do Terento, raport jest wysyłany tylko wtedy, gdy zdecydujesz się go wysłać po zapoznaniu się z jego treścią. Zawiera oczyszczone informacje o problemie używane także w raportach GitHub: wersje aplikacji i macOS, model i wariant zegarka, etap, który się nie powiódł, kategorię i komunikat błędu, dostawcę i region mapy oraz czasy, a także opcjonalny opis. Nie zawiera numerów seryjnych, Unit IDs, danych kont, lokalnych ścieżek, surowych logów ani map; konto GitHub nie jest potrzebne. Nie podawaj w opisie danych osobowych. Od wersji 1.3.0 wersja z Mac App Store proponuje to po nieudanej instalacji, dopóki nie udostępniasz wyników instalacji.

Raporty pomocy służą wyłącznie do diagnozy zgłoszonego problemu, nie są używane w statystykach i są przechowywane przez 12 miesięcy. Dostęp ma administracja projektu, która widzi raport razem z diagnostyką tej samej instalacji lub aktualizacji, aby zbadać problem. Adres IP jest używany w pamięci serwera, aby ograniczyć ponowne wysyłanie; nie jest zapisywany z raportem ani w bazie danych i jest okresowo usuwany, także przy ponownym uruchomieniu serwera. Podstawą jest uzasadniony interes w odpowiedzi na zgłoszenie i utrzymaniu aplikacji, zgodnie z art. 6 ust. 1 lit. f RODO.

## Statystyki i pamięć przeglądarki

Umami jest ładowane dla wszystkich odwiedzających, aby mierzyć odsłony, kliknięcia, porównania stylów map, pobrania i kroki instalatora webowego (sprawdzenie przeglądarki, podłączenie zegarka, wynik instalacji), bez danych o Twoim zegarku ani mapach na nim. Mierzy też szybkość ładowania stron i rejestruje błędy skryptów strony; nazwy lokalnych folderów, adresy e-mail, numery seryjne i inne identyfikatory są usuwane ze szczegółów błędu przed wysłaniem. Nie używa śledzących plików cookie. Może przetwarzać adresy stron i odsyłaczy, przeglądarkę, system, urządzenie i przybliżoną lokalizację. Wartości UTM w linkach opisują źródła kampanii. Terento przekazuje je w adresach URL bez zapisywania kampanii w przeglądarce. Statystyki służą ulepszaniu witryny i pomiarowi kampanii na podstawie uzasadnionego interesu, art. 6 ust. 1 lit. f RODO. Nie ma banera zgody ani przełącznika analityki w witrynie; skontaktuj się, aby zgłosić sprzeciw. Statystyki są oddzielne od ustawień diagnostyki aplikacji.

Wybrany język jest zapisywany jako `terento-language` w pamięci lokalnej. Ta żądana preferencja jest oddzielna od analityki. Cloudflare może używać plików cookie bezpieczeństwa zależnie od ustawień ochrony.

## Odbiorcy i przechowywanie

Witryna, instalator webowy, API i baza danych korzystają z Hostinger; Cloudflare dostarcza i chroni ruch. Umami działa pod `stats.enduristas.lt`. Informacje dostawców znajdziesz w [Cloudflare](https://www.cloudflare.com/privacypolicy/) i [Hostinger](https://www.hostinger.com/legal/privacy-policy). Konfiguracje mogą obejmować przetwarzanie poza EOG; zapytaj nas o stosowane rozwiązania.

Polityka przechowywania wysłanej diagnostyki i informacji z instalatora webowego wynosi 24 miesiące. Dostęp ma administracja projektu. Zaszyfrowane kopie zapasowe bazy danych API i konfiguracji serwera są przechowywane do 14 dni na osobnym sprzęcie kontrolowanym przez projekt. Korespondencja pomocy jest przechowywana tak długo, jak wymaga obsługa zgłoszenia, powiązanych sporów lub obowiązków prawnych. Zapytaj o inne okresy właściwe dla usług lub konkretny raport.

## Twoje wybory i prawa

Możesz żądać dostępu, sprostowania, usunięcia lub ograniczenia oraz sprzeciwić się przetwarzaniu opartemu na uzasadnionym interesie. Przenoszenie danych przysługuje po spełnieniu warunków prawnych.

Napisz do [privacy@terento.app](mailto:privacy@terento.app). Zwykle odpowiadamy w ciągu miesiąca i wyjaśniamy zgodne z prawem przedłużenie. Raporty nie są połączone z kontem lub bezpośrednim identyfikatorem urządzenia, więc możemy potrzebować informacji pozwalających odnaleźć Twój raport. Możesz złożyć skargę do [litewskiego organu VDAI](https://vdai.lrv.lt/) lub innego właściwego organu.

## Techniczne pola diagnostyczne

Zgodność może obejmować oczyszczoną nazwę modelu MTP, USB VID/PID, transport, kategorię źródła tożsamości (nigdy wartość identyfikatora), wydania map, czas, losowe identyfikatory, etap awarii, dozwolone kody błędów aplikacji/systemu, stan zapisu/czyszczenia i przybliżony postęp. Importy własne mają ogólne etykiety źródła. Żaden strumień nie wysyła manifestów, ID obiektów MTP, skrótów map ani nieprzefiltrowanych błędów.

Raporty mogą dodatkowo zawierać oryginalny opis modelu z XML (do 160 znaków) i kod produktu modelu (do 64 liter ASCII, cyfr lub łączników). Dane te określają model produktu, a nie pojedynczy zegarek. Pełne dokumenty XML, Unit ID i numery seryjne są wykluczone. Powiązania kodów modeli i poprawki administratora są przechowywane oddzielnie od oryginalnego raportu.

Aktualizacja: 27 grudnia 2026 r.
