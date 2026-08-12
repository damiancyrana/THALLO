# THALLO — sterownik nawadniania, dokumentacja techniczna

Stan na 2026-08-12, wersja oprogramowania 0.1.

Dokument opisuje **stan faktyczny**, zweryfikowany pomiarem na zmontowanym układzie, a nie
zamierzenia ze schematu. Wszędzie, gdzie montaż rozjeżdża się ze `schemat_sterownika_final.svg`,
wygrywa montaż i jest to wyraźnie zaznaczone.

---

## 1. Czym jest system

Sterownik automatycznego nawadniania ziół, budowany od zera na Raspberry Pi Pico W. Docelowo
ma podlewać cztery doniczki jedną pompą, pilnować poziomu wody w zbiorniku i mieszać roztwór
nawozu drugą pompą.

Na dziś działa: obsługa wyświetlacza, dwukolorowa sygnalizacja stanu, sterowanie dwiema
pompami przez przekaźniki oraz ręczne uruchamianie pompy głównej przyciskiem. Czujników
i harmonogramu jeszcze nie ma — patrz [rozdział 10](#10-czego-jeszcze-nie-ma).

Poprzednia wersja systemu (inny sprzęt, kod nieprzenoszony) jest opisana w
[`stary-system.md`](stary-system.md) i służy wyłącznie jako źródło sprawdzonych rozwiązań.

---

## 2. Sprzęt

| Element | Model / parametry | Uwagi |
|---|---|---|
| Mikrokontroler | Raspberry Pi Pico W (RP2040) | `unique_id` = `e661410403125330` |
| Firmware | MicroPython 1.28.0, build `RPI_PICO_W` | wgrany 2026-08-12 |
| Wyświetlacz | SSD1306 128×32, I2C, adres 0x3C | zasilany z zewnętrznego modułu |
| Sygnalizacja | dioda dwukolorowa (czerwona + zielona) | wspólna katoda, świeci stanem wysokim |
| Przekaźniki | moduł 2-kanałowy 2PH6309A | zworka JD-VCC połączona z VCC |
| Sterowanie przekaźnikami | 2 × BC547 + R 4,7 kΩ (baza), R 10 kΩ (baza–masa) | tranzystor **odwraca** logikę |
| Przycisk | monostabilny, zwiera do masy | R12 10 kΩ do +3V3, C7 20 nF, R14 22 Ω szeregowo |
| Zasilanie modułów | zewnętrzny zasilacz, masa wspólna z Pico | Pico zasilane z USB |

Pamięć flash: 848 KB, wolne ~656 KB.

---

## 3. Mapa połączeń

Numer GPIO to **nie** numer nóżki. Poniżej oba, bo pomyłka między nimi kosztowała w tym
projekcie kilka godzin diagnostyki.

| Funkcja | GPIO | Pin fizyczny | Kierunek | Stan spoczynkowy |
|---|---|---|---|---|
| OLED SDA | GP14 | 19 | I2C1 SDA | wysoki (pull-up modułu) |
| OLED SCL | GP15 | 20 | I2C1 SCL | wysoki (pull-up modułu) |
| Przycisk ręczny | GP13 | 17 | wejście | wysoki, wciśnięty = niski |
| Pompa główna | **GP21** | 27 | wyjście | niski = pompa stoi |
| Pompa mieszająca | GP17 | 22 | wyjście | niski = pompa stoi |
| Dioda czerwona | GP18 | 24 | wyjście | niski = zgaszona |
| Dioda zielona | GP19 | 25 | wyjście | niski = zgaszona |
| Zasilanie modułów | 3V3 OUT | 36 | — | — |
| Masa | GND | 18, 23, 28 | — | — |

### GP16 — nie używać

Pin **nie wyprowadza sygnału**. Pompa główna była na nim pierwotnie i przekaźnik nigdy nie
zadziałał, mimo że kod poprawnie ustawiał stan wysoki.

Dowód jest pomiarowy i porównawczy. Kanał sterujący obciąża pin bazą tranzystora przez
R4 4,7 kΩ i R5 10 kΩ, czyli około 15 kΩ do masy — to pokonuje wewnętrzny pull-up RP2040
(~50 kΩ), więc pin skonfigurowany jako wejście z podciągnięciem musi czytać zero:

```
GP21 (pompa główna)      [0, 0, 0, 0, 0]  -> obciążony
GP17 (pompa mieszająca)  [0, 0, 0, 0, 0]  -> obciążony
GP16 (stary)             [1, 1, 1, 1, 1]  -> WOLNY
```

Nierozstrzygnięte, czy to uszkodzona nóżka, czy trwale zły styk. Do wyjaśnienia przed
projektowaniem płytki docelowej.

> ⚠️ **Odczyt pinu w trybie `Pin.OUT` zwraca zapisaną wartość, nie napięcie na nóżce.**
> Wpis `GP16=1` w logu nie dowodził, że cokolwiek z pinu wychodzi. Do sprawdzenia, czy coś
> jest naprawdę podłączone, służy odczyt z `PULL_UP` / `PULL_DOWN` — patrz
> [rozdział 9](#9-diagnostyka).

### Logika sterowania przekaźnikiem

```
GPxx ──[R4 4,7k]──┬── baza BC547
                  │
              [R5 10k]        kolektor ── IN modułu (podciągnięte 10k do +5V)
                  │
                 GND          emiter ── GND
```

Moduł przekaźnikowy wyzwala się stanem **niskim** na wejściu `IN`, ale tranzystor tę logikę
odwraca. Z punktu widzenia Pico: **stan wysoki = pompa pracuje**. R5 trzyma bazę przy masie,
gdy pin jest w stanie wysokiej impedancji, więc **podczas resetu pompy są wyłączone sprzętowo**,
zanim wykona się pierwsza linia kodu.

### Przycisk

```
+3V3 ──[R12 10k]──┬──[R14 22R]── GP13
                  │
              [C7 20nF]    SW1
                  │         │
                 GND ──────GND
```

R12 i C7 są **opcjonalne** — kod włącza wewnętrzny pull-up. Stała czasowa R12/C7 wynosi tylko
około 200 µs, a drgania styku trwają 1–10 ms, więc sprzętowy filtr ich nie pokrywa i całe
odkłócanie wykonuje oprogramowanie. R14 chroni wejście przed przepięciem.

---

## 4. Rozjazdy ze schematem

`schemat_sterownika_final.svg` powstał przed montażem i jest w tych punktach nieaktualny:

| Funkcja | Montaż | Schemat |
|---|---|---|
| OLED SDA / SCL | GP14 / GP15 | GP4 / GP5 (BME280) |
| Pompa główna | GP21 | GP16 (`PUMP_EN`) |
| Pompa mieszająca | GP17 | brak — schemat zna jedną pompę |
| Przycisk ręczny | GP13 | GP10 (`SW1`) |
| Dioda czerwona / zielona | GP18 / GP19 | odwrotnie: GP18 = `LED_OK` zielona |
| OLED | jest | brak na schemacie |

**Kolizja do rozwiązania:** schemat przewiduje GP13 na linię `ECHO` czujnika HC-SR04, a tam
siedzi teraz przycisk. Przy montażu czujnika poziomu wody jedno z dwóch musi się przenieść.

---

## 5. Struktura oprogramowania

Kod żyje w `src/` i jest wgrywany na główny katalog flasha płytki.

| Plik | Odpowiedzialność |
|---|---|
| `config.py` | wszystkie stałe: piny, limity, progi, nazwa systemu. Nie dotyka sprzętu |
| `display.py` | SSD1306 — odporny na brak panelu, pomija niezmienione klatki |
| `status_led.py` | dioda dwukolorowa, wzorce migania na timerze w tle |
| `button.py` | przycisk z odkłócaniem i progiem przytrzymania |
| `pump.py` | pompa za przekaźnikiem, czterowarstwowe zabezpieczenia |
| `ui.py` | spina stan sprzętu z ekranem i diodą |
| `main.py` | start, pętla główna, logika trybu ręcznego |
| `lib/ssd1306.mpy` | sterownik z micropython-lib (`mip install ssd1306`) |

### Zasada nadrzędna: stan wyprowadzany z rzeczywistości

`ui.refresh()` **odpytuje** pompy i przycisk, zamiast czekać na powiadomienie. Wynika to
z ograniczenia sprzętowego, nie z upodobania: pompę zatrzymuje także hard-kill wywoływany
z przerwania, gdzie nie wolno dotykać I2C ani alokować pamięci. Powiadomienie stamtąd albo
by się wywaliło, albo wymagałoby kolejki i tak odczytywanej z pętli.

Skutek uboczny jest korzystny: pompa ucięta przez timer sygnalizuje się tak samo jak
wyłączona z kodu, bo interfejs patrzy na stan faktyczny, a nie na intencje. `Pump` nie wie
o istnieniu wyświetlacza.

---

## 6. Przebieg działania

### Start

1. `StatusLed` — timer 125 ms rusza, dioda miga zielono (`BUSY`)
2. `build_pumps()` — przejęcie pinów pomp; do tej chwili trzymają je tylko zewnętrzne
   rezystory bazowe. Obie pompy startują zatrzymane
3. `HoldButton` — konfiguracja wejścia z wewnętrznym pull-upem
4. `Display` — inicjalizacja I2C, skan magistrali, sprawdzenie obecności panelu pod 0x3C
5. `Ui` — powiązanie z pompami i przyciskiem
6. Ekran powitalny na 2 s: `THALLO / Nawadnianie / v0.1`
7. Wejście w pętlę główną

**Awaria wyświetlacza nie zatrzymuje startu.** Konstruktor `Display` łapie wszystko i ustawia
`ok = False`; sterownik pracuje dalej, sygnalizując to na diodzie stanem `WARN`. To główna
lekcja ze starego systemu, w którym brak panelu na I2C kładł całe podlewanie.

### Pętla główna (20 Hz)

```python
while True:
    handle_manual_button()   # odczyt przycisku, sterowanie pompą
    ui.refresh()             # ekran + dioda zgodnie ze stanem sprzętu
    time.sleep(0.05)
```

Częstotliwość dyktuje przycisk, nie ekran: przy 5 Hz pompa mogłaby pracować jeszcze 200 ms po
puszczeniu, co jest wyczuwalne. Odświeżanie ekranu z tą częstotliwością nic nie kosztuje,
bo `refresh()` wraca przed zbudowaniem jakiegokolwiek napisu, gdy ani stan, ani sekunda
licznika się nie zmieniły, a `Display` dodatkowo pomija klatkę o niezmienionej treści.
Na czuwaniu magistrala I2C jest bezruchu.

### Tryb ręczny

Automat stanów w `handle_manual_button()`:

```
zwolniony ──(wciśnięty)──> odliczanie ──(3 s)──> praca ──(puszczony)──> zwolniony
                                                    │
                                                    └──(limit 60 s)──> zablokowany
                                                                            │
                                                            (puszczony) ────┘
```

- **odliczanie** — po przekroczeniu 3 s startuje pompa główna z limitem 60 s
- **praca** — trwa dopóki przycisk jest trzymany
- **zablokowany** — limit uciął pompę, a przycisk nadal jest wciśnięty

Blokada jest istotna: bez niej pompa ruszałaby ponownie w chwili zadziałania timera, obchodząc
limit w nieskończoność. Zwolnienie następuje wyłącznie przez fizyczne puszczenie przycisku,
co zabezpiecza przed zaklinowanym stykiem lub czymś opartym o przycisk.

---

## 7. Interfejs użytkownika

Panel 128×32, font 8×8 — **16 znaków w wierszu, 3 wiersze** przy odstępie 12 px. Teksty bez
polskich znaków diakrytycznych, bo font ich nie zawiera.

| Sytuacja | Ekran | Dioda |
|---|---|---|
| Start | `THALLO / Nawadnianie / v0.1` | zielona miga wolno |
| Czuwanie | `THALLO / GOTOWY / pompy: stop` | zielona ciągła |
| Odliczanie przytrzymania | `RECZNE URUCH. / przytrzymaj / 1s / 3s` | bursztynowa miga wolno |
| Praca ręczna | `PRACA RECZNA / pompa glowna / 5s / 60s` | zielona miga szybko |
| Podlewanie automatyczne | `PODLEWANIE / pompa glowna / 3s / 10s` | zielona miga |
| Mieszanie | `MIESZANIE / pompa pomocn. / 8s / 30s` | bursztynowa miga |
| Obie pompy | `PODLEWANIE / + mieszanie / …` | zielona miga |
| Błąd | `BLAD / <tytuł> / <szczegół>` | czerwona ciągła |
| Zatrzymanie (Ctrl-C) | `ZATRZYMANY / pompy: stop` | zgaszona |

Zapalenie obu diod naraz daje bursztyn, więc dwa piny obsługują trzy barwy.

Wzorce migania to **8-bitowe maski**, wysuwane bit po bicie co 125 ms (pełny cykl = 1 s).
Callback timera nie alokuje ani bajtu — wykonuje wyłącznie przesunięcie, maskowanie i zapis
pinu. Przy ośmiu wywołaniach na sekundę przez całą dobę listy czy napisy zaśmiecałyby stertę.
Nowy stan to jedna linia w `status_led.py`, np. `PAUSED = (0b11000000, 0b11000000)`.

Zmiana stanu jest natychmiastowa: `set()` maluje pierwszy tik od razu i restartuje fazę,
zamiast czekać na zawinięcie poprzedniego wzorca.

---

## 8. Zabezpieczenia pompy

Cztery niezależne warstwy, bo każda z osobna może zawieść:

1. **Bezpieczny start pinu** — najpierw wejście z podciągnięciem do masy, po 5 ms dopiero
   wyjście. W oknie resetu bazę tranzystora trzyma zewnętrzny rezystor; przejście od razu na
   wyjście groziłoby szpilką na przekaźniku. Dodatkowo `drive(3)` — najsilniejsze wyjście.
2. **Okno uzbrojenia** — `on()` bez wcześniejszego `arm()` odmawia zadziałania. Uruchomienie
   pompy musi być zamierzone, nie przypadkowym wywołaniem z dowolnego miejsca w kodzie.
3. **Hard-kill w tle** — jednorazowy timer tnie niezależnie od pętli głównej. Callback tylko
   zapisuje pin, więc niczego nie alokuje i jest odporny na stan interpretera. **Jeśli
   uzbrojenie timera się nie powiedzie, pompa w ogóle nie startuje** — brak działającego
   odcięcia dyskwalifikuje uruchomienie.
4. **`assert_on()`** — ponowny zapis pinu w pętli pracy, na wypadek zakłócenia od cewki.

Limity czasu (`config.py`), celowo krótkie do czasu zmierzenia realnej hydrauliki:

| Tryb | Limit |
|---|---|
| Pompa główna, cykl automatyczny | 10 s |
| Pompa główna, tryb ręczny | 60 s |
| Pompa mieszająca | 30 s |

Limit ręczny jest wyższy, ale **nadal istnieje** — nie ma sposobu, żeby go wyłączyć.

Zweryfikowane pomiarowo: po zadziałaniu hard-killa pin realnie opada do zera (nie tylko flaga
w obiekcie), a `running` przechodzi w `False` bez udziału pętli głównej.

---

## 9. Diagnostyka

### Czy peryferium jest w ogóle podłączone

Najszybszy test, wykonywany **przed** szukaniem błędu w kodzie:

```python
Pin(gp, Pin.IN)                  # pływa?
Pin(gp, Pin.IN, Pin.PULL_DOWN)   # rozstrzygający
Pin(gp, Pin.IN, Pin.PULL_UP)
```

Wewnętrzne rezystory RP2040 mają ~50–80 kΩ. Zewnętrzne podciągnięcie 4,7–10 kΩ **wygrywa**
z wewnętrznym, więc:

| Odczyt | Znaczenie |
|---|---|
| `PULL_DOWN` → 1 | zewnętrzny pull-up obecny (moduł I2C, przycisk z R12) |
| `PULL_UP` → 0 | zewnętrzne obciążenie do masy (baza tranzystora) |
| oba zgodne z podciągnięciem | pin wolny, nic nie podłączone |

Pętla po wszystkich pinach z `PULL_DOWN` daje mapę „gdzie faktycznie coś wisi" i pozwala
znaleźć przewód wpięty w zły pin.

**Uwaga na pływające linie:** jeśli próbkować je z różną częstotliwością, regularny wzorzec
zmieniający się wraz z okresem próbkowania to aliasowany przydźwięk sieciowy 50 Hz — sygnatura
anteny, nie sygnału.

### Log zdarzeń na flashu

`config.BUTTON_DEBUG_LOG = True` włącza dopisywanie zdarzeń do `btnlog.txt` na płytce:
naciśnięcia, start i stop pompy, a w trakcie pracy ręcznej co 2 s realny poziom pinu.

Zapis idzie z otwarciem i zamknięciem pliku przy każdym zdarzeniu, więc **przetrwa reset
i odłączenie kabla**. To jedyny sposób obserwacji sterownika bez podłączonego komputera —
i jedyny, który nie wymaga zgrywania się w czasie z osobą naciskającą przycisk.

```bash
uvx mpremote connect /dev/cu.usbmodem* cat btnlog.txt
```

> Logowanie kosztuje zapis na flash przy każdym naciśnięciu. **Wyłączyć, gdy okablowanie
> będzie sprawdzone.**

### Ważne: własne narzędzia też bywają zepsute

Kilka pomiarów w tym projekcie zwróciło liczby, które wyglądały jak wynik, a były awarią
przyrządu. Warte zapamiętania:

- `timeout` **nie istnieje na macOS** (to GNU coreutils) — komenda zwraca „command not found",
  a potok leci dalej i wygląda jak odpowiedź
- `log` w zsh jest **wbudowanym poleceniem powłoki**; do systemowego loggera trzeba wołać
  `/usr/bin/log`
- wyjście przez potok (`| head`) jest buforowane — zabity proces nie zdąży niczego wypisać;
  ratuje `PYTHONUNBUFFERED=1` i przekierowanie do pliku
- **każde `mpremote exec` przerywa działający `main.py`** (wysyła Ctrl-C, żeby przejąć konsolę),
  więc po diagnostyce trzeba zrobić `reset`, inaczej sterownik zostaje zatrzymany

---

## 10. Czego jeszcze nie ma

| Element | Status |
|---|---|
| Czujnik poziomu wody HC-SR04 | niezaimplementowany; kolizja pinu ECHO z przyciskiem |
| Sondy wilgotności gleby | niezaimplementowane |
| Czujnik BME280 (temperatura, wilgotność powietrza) | niezaimplementowany |
| Harmonogram podlewania | brak — pętla główna ma na to miejsce |
| Wi-Fi, synchronizacja czasu NTP | brak |
| Powiadomienia | brak |
| Watchdog | **brak** — do dodania przed pracą bez nadzoru |
| Wykrywanie wycieku (elektrody) | niezaimplementowane |

Watchdog jest tu najpilniejszy: system ma pracować 24/7 bez nadzoru, a obecnie zawieszenie
pętli głównej przy pracującej pompie zatrzymałaby wyłącznie hard-kill.

---

## 11. Procedury

### Wgranie kodu

```bash
./tools/deploy.sh              # kopiuje src/*.py na płytkę i resetuje
```

Skrypt sam znajduje port i łączy wszystkie kopie w jedno wywołanie `mpremote` — otwarcie portu
kosztuje około sekundy i płacenie tego przy każdym pliku szybko się sumuje.

### Wgranie firmware

**Wyłącznie `picotool`.** Kopiowanie pliku `.uf2` na wolumin `RPI-RP2` zawiesza na tym Macu
proces w stanie nieprzerywalnym (`kill -9` nie działa, a zawieszony montaż blokuje potem
`ls /Volumes` i `diskutil`); odblokowuje to dopiero fizyczne odpięcie płytki.

```bash
diskutil unmount /Volumes/RPI-RP2
picotool load -x firmware.uf2
```

Sukces oceniać po pojawieniu się `/dev/cu.usbmodem*`, **nigdy po kodzie wyjścia programu
piszącego** — bootloader resetuje płytkę na ostatnim bloku, więc writer ginie z definicji.

### Doinstalowanie biblioteki

```bash
uvx mpremote connect /dev/cu.usbmodem* mip install ssd1306
```

### Zajęty port

```bash
pkill -f mpremote
```

---

## 12. Historia decyzji

- **OLED na I2C1, nie I2C0** — kolejność SDA/SCL jest na RP2040 wymuszona sprzętowo (pin
  parzysty = SDA, nieparzysty = SCL). Przy odwrotnym podłączeniu skan magistrali zwraca pustkę,
  nieodróżnialną od braku wyświetlacza.
- **Pompa główna przeniesiona z GP16 na GP21** — GP16 nie wyprowadza sygnału.
- **Przycisk odpytywany, nie na przerwaniu** — przerwanie mogłoby wejść w drogę transmisji I2C.
- **Sterownik SSD1306 z micropython-lib zamiast własnego** — zapis rejestrów wyświetlacza to
  boilerplate; wartość projektu leży w warstwie nad nim.
- **Teksty ekranu po polsku, kod po angielsku.**
