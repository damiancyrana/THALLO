# Stary system nawadniania — analiza działania

Dokument referencyjny opisujący sterownik nawadniania działający na Raspberry Pi Pico W
przed rozpoczęciem nowego projektu. Powstał 2026-08-12 z odczytu flasha płytki.

**Ten kod nie jest podstawą nowego systemu.** Nowy sterownik piszemy od zera; ten opis
służy wyłącznie jako źródło sprawdzonych rozwiązań i katalog błędów, których nie chcemy
powtórzyć.

## Pochodzenie

Kod nie był nigdzie zwersjonowany — istniał wyłącznie na flashu płytki:

| | |
|---|---|
| Płytka | Raspberry Pi Pico W (RP2040) |
| Firmware | MicroPython 1.26.0, build `RPI_PICO_W` (2025-08-09) |
| `machine.unique_id()` | `e661410403125330` |
| Port na Macu | `/dev/cu.usbmodem2101` |
| Flash | 848 KB, wolne 656 KB |

Odczyt zawartości bez instalowania czegokolwiek na stałe:

```bash
uvx mpremote connect /dev/cu.usbmodem2101 ls
uvx mpremote connect /dev/cu.usbmodem2101 cp -r :/ ./dest/
```

Pliki na płytce: `main.py` (1035 linii), `main_work.py` (kopia różniąca się tylko
nastawami), `calib.py`, `hc_sr04_mm.py`, `oled_display.py`, `i2c.py`, `lib/`
(`ssd1306.py`, `urequests.py`), `schedule_state.json`, `soil_calibration.json`.

`main.py` zawiera w plaintext hasło Wi-Fi i token bota Telegram — token należy uznać za
spalony i wygenerować nowy przez BotFather, zanim cokolwiek z tego trafi do repozytorium.

## Stan zastany

System **nie działał** w momencie analizy i nie jest to skutek podłączenia debuggera.
Zmierzone na płytce: `machine.reset_cause()` = PWRON, ciągły uptime bez resetów od
watchdoga, `network.WLAN.active()` = False, RTC na 2021-01-01, `i2c.scan()` pusty.

Przyczyna, potwierdzona bezpośrednim testem: `OledDisplay(...)` →
`SSD1306.init_display()` → `i2c.writeto` rzuca `OSError [Errno 110] ETIMEDOUT`, gdy OLED
nie odpowiada pod 0x3C. Konstruktor nie ma `try/except`, a wywołanie stoi w linii 959 —
**przed** inicjalizacją watchdoga (965) i przed Wi-Fi (983). Awaria elementu czysto
informacyjnego kładzie podlewanie, pomiary i powiadomienia.

## Mapa pinów

| Funkcja | Pin | Uwagi |
|---|---|---|
| Sonda gleby (ADC) | GP26 | ADC0 |
| Zasilanie sondy | GP28 | przełączane, aktywny stan wysoki |
| Sterowanie pompą | GP15 | → tranzystor → moduł przekaźnika |
| HC-SR04 TRIG | GP16 | |
| HC-SR04 ECHO | GP17 | bez dzielnika napięcia |
| Zasilanie HC-SR04 | GP11 | przełączane, 1 s wygrzewania |
| DHT22 dane | GP22 | |
| DHT22 zasilanie | GP21 | przełączane |
| OLED I2C0 SDA / SCL | GP0 / GP1 | SSD1306 128×32, adres 0x3C |
| LED | `"LED"` | pin na CYW43, nie GPIO |

## Nastawy

| Parametr | Wartość |
|---|---|
| Okres cyklu | 3 h |
| Próg włączenia / wyłączenia | 40 % / 55 % |
| Kalibracja sondy | `DRY_RAW` 30000, `WET_RAW` 16900 |
| Maksymalny czas pracy pompy | 10 s |
| Minimalny czas pracy pompy | 8 s |
| Potwierdzeń warunku stopu | 6 × 0,5 s |
| Watchdog | 8000 ms |
| Podlewanie awaryjne | co 100 h |
| Zbiornik | wys. 450 mm, promień 8 → 12 cm, 14 L |
| Martwa strefa / próg wody | 35 mm / 0,1 L |
| Seria pomiarowa | 8 s × 128 próbek/s, obcięcie 10 % |
| Odrzucany początek serii | 4 s |
| Przerwa między seriami | 3 s |
| Maksymalny dopuszczony dryf | 12 pp |

## Architektura

Jeden plik robi wszystko: ~130 linii stałych konfiguracyjnych, pięć klas sprzętowych
(`PowerSwitch`, `SoilSensorAnalog`, `PumpRelay`, `TemperatureDHT22`,
`WaterTankUltrasonic`), orkiestrator `MoistureController` i ~90 linii kodu startowego na
poziomie modułu. Nie ma `boot.py`, nie ma `if __name__ == "__main__"`, nie ma warstwy
konfiguracji — import pliku *jest* uruchomieniem systemu.

## Przebieg działania

### 1. Bootstrap (linie 944–1016)

1. `alloc_emergency_exception_buf(2048)` — jeszcze przed konfiguracją, żeby wyjątek
   rzucony w przerwaniu dało się w ogóle wypisać.
2. Inicjalizacja LED (pin na CYW43).
3. `SoilSensorAnalog()` — ADC na GP26, zasilanie GP28, natychmiast wyłączone.
4. `PumpRelay()` — kolejność celowa: najpierw `Pin(15, IN, PULL_DOWN)` na 5 ms, dopiero
   potem `Pin(15, OUT, value=OFF)` i `drive(3)`. Chodzi o okno między resetem a objęciem
   kontroli nad pinem.
5. DHT22 i HC-SR04.
6. **OLED na I2C** — tu program się wykłada, patrz „Stan zastany".
7. `WDT(timeout=8000)` — dopiero tutaj, cała inicjalizacja sprzętu leci bez zabezpieczenia.
8. Wi-Fi (limit 20 s, mruganie LED-em, `wdt_feed()` co 200 ms) → NTP (3 próby co 2 s).
   Porażka nie zatrzymuje systemu — praca offline, tylko wyrównanie harmonogramu przestaje
   być wiarygodne.
9. `run_forever_scheduled()` — sterowanie nigdy nie wraca.

### 2. Harmonogram

Program nie śpi między cyklami i nie odlicza czasu w pętli:

- `start_scheduler()` czyta `last_cycle_ts` ze `schedule_state.json` i wylicza resztę do
  najbliższego punktu na siatce: `rem = period - (elapsed % period)`. Po resecie zasilania
  system wraca na tę samą siatkę zamiast odliczać od zera. Brak historii → czeka pełny okres.
- `Timer(ONE_SHOT)` podnosi flagę przez `micropython.schedule()` — przerwanie nie robi nic
  poza ustawieniem `_cycle_due`, ciężka robota dzieje się w wątku głównym.
- Pętla główna kręci się co 100 ms: sprawdza flagi, odświeża OLED raz na sekundę, karmi
  watchdoga. Flaga `_busy` blokuje wejście w drugi cykl.

### 3. Cykl pomiarowy wilgotności (~54 s)

Sonda pojemnościowa pod napięciem **dryfuje** — im dłużej jest zasilana, tym niżej schodzi
odczyt. Cała poniższa maszyneria to obrona przed tym zjawiskiem:

1. **Rozładowanie wejścia** — GP26 przestawiony na wyjście w stan niski na 1 s, żeby
   rozładować pojemność przewodu i wejścia ADC. Potem pin wraca do trybu ADC.
2. **Włączenie zasilania sondy** + 2 s wygrzewania.
3. **300 próbek „na śmietnik"** — opróżnienie toru po przełączeniu pinu.
4. **10 s stabilizacji**, z karmieniem watchdoga co sekundę.
5. **Cztery serie po 8 s**, przedzielone pauzami 3 s. Każda seria to 8 bloków po 128
   próbek co 200 µs; każdy blok → średnia obcięta 10 %; **pierwsze 4 s serii lecą do
   kosza** (tor jeszcze „goni"); z pozostałych 4 wartości → znowu średnia obcięta.
6. **Seria 1 jest wyłącznie diagnostyczna** — jej wynik trafia do logu, nie do decyzji.
7. **Mediana z serii 2, 3a, 3b**, a na wierzchu dwa filtry:
   - **clipping dryfu**: `wynik = max(mediana, S2 − 12 pp)` — wynik nie może spaść więcej
     niż 12 punktów procentowych poniżej serii 2,
   - **reguła edge-case**: jeśli S2 ≥ 40 % a S3b ≤ 10 %, to taki zjazd jest niefizyczny →
     bierz S2 i zignoruj resztę.

W tym samym cyklu: odczyt DHT22 (2 próby) i pomiar zbiornika.

### 4. Pomiar poziomu wody

1. TRIG w stan niski, ECHO jako wejście z pull-downem — **dopiero potem** włączenie
   zasilania czujnika (żeby nie wstrzykiwać prądu w nieaktywny układ), 1 s wygrzewania.
2. **10 pomiarów, mediana** — nie średnia, odporność na pojedyncze odbicia od ścianki.
3. Każdy pomiar: impuls TRIG 10 µs, aktywne czekanie na zbocze narastające ECHO,
   `ticks_us()`, czekanie na zbocze opadające, różnica. Timeout wyliczany z zasięgu i
   prędkości dźwięku; przekroczenie → `OSError`, próbka odrzucona. Pojedyncze porażki są
   tolerowane, dopiero komplet rzuca wyjątek.
4. **Kompensacja temperaturowa**: `c = 331,3 + 0,606·T` z DHT22. Przy 0 °C vs 30 °C to
   ponad 5 % różnicy — na 450 mm zbiornika realne 2 cm.
5. Odległość → litry przez wzór na **stożek ścięty**, przeskalowany tak, żeby pełny
   zbiornik dawał dokładnie 14 L. Procent liczony liniowo z wysokości słupa, nie z objętości.
6. Wyłączenie zasilania w `finally`.

### 5. Decyzja

| Warunek | Akcja |
|---|---|
| wilgotność > 55 % | nic, koniec cyklu |
| 40 % – 55 % | nic (pasmo martwe) |
| < 40 % | sprawdź wodę → podlewaj |
| woda < 0,1 L | alarm, bez podlewania |
| brak ważnego pomiaru | „CAL ERR", bez podlewania |

Każde wyjście kończy się tak samo: `pump.full_off()`, `sensor.off()`, zapis
`last_cycle_ts`, uzbrojenie timera na kolejny cykl.

### 6. Podlewanie

1. `arm_for_watering(5)` — otwiera 5-sekundowe okno, poza którym `pump.on()` **odmawia
   zadziałania**. Zabezpieczenie przed przypadkowym wywołaniem z innego miejsca kodu.
2. `pump.on()` → GP15 w stan wysoki → tranzystor → przekaźnik.
3. `arm_hard_kill(10)` — sprzętowy `Timer` jednorazowy.
4. Pętla co 0,5 s: `keep_assert_on()` (ponowne wymuszenie stanu pinu — obrona przed
   zakłóceniem od cewki), szybki pomiar wilgotności (64 próbki, obcięcie 20 %), log,
   odświeżenie OLED co drugą iterację.
5. Wyjście: minęło 10 s, albo po minimum 8 s wilgotność ≥ 55 % potwierdzona 6 razy z rzędu
   (patrz „Wady" — ten drugi warunek jest nieosiągalny).
6. Wyłączenie, anulowanie hard-killa, odcięcie zasilania, powiadomienie.

### 7. Podlewanie awaryjne

Osobny `Timer(PERIODIC)` co 100 h włącza pompę na sztywne 10 s **bez patrzenia na
wilgotność** (zbiornik nadal jest sprawdzany). Bezpiecznik na wypadek uszkodzonej sondy,
która utknęła na wysokim odczycie.

## Rozwiązania warte przeniesienia

### Sterowanie przekaźnikiem — pięć niezależnych warstw

1. Pin inicjalizowany jako wejście z pull-downem, dopiero potem wyjście — nie ma szpilki
   przy starcie.
2. `drive(3)` — mocne wyjście, trudniej je zakłócić.
3. Okno uzbrojenia — `on()` bez wcześniejszego `arm_for_watering()` nic nie robi.
4. `keep_assert_on()` co 0,5 s w trakcie pracy.
5. Hard-kill w przerwaniu: callback **najpierw** zeruje pin (operacja bez alokacji pamięci,
   bezpieczna w ISR), dopiero potem oddaje cięższą robotę przez `micropython.schedule()`.

### Watchdog

8 s (praktycznie maksimum RP2040), włączany raz i nie do wyłączenia. `wdt_feed()` rozsiane
po wszystkich pętlach dłuższych niż ułamek sekundy — w środku serii pomiarowych, w pauzach
między nimi, w łączeniu z Wi-Fi i w pętli podlewania. Reset od watchdoga jest bezpieczny
dlatego, że stan „wszystkie piny hi-Z" oznacza „pompa wyłączona".

### HC-SR04

Sekwencja włączania (piny w bezpieczny stan → dopiero zasilanie), mediana zamiast średniej,
timeout wyliczany z fizyki zamiast magicznej stałej, kompensacja temperaturowa, tolerancja
na pojedyncze nieudane próbki.

### Metoda kalibracji sondy (`calib.py`)

Osobne narzędzie, nie część systemu produkcyjnego. Zbiera 3 serie dla punktu suchego i 3
dla mokrego, bierze medianę z serii, zapisuje wynik razem z pełnymi danymi surowymi i
metadanymi pomiaru (liczba próbek, czas serii, obcięcie, `VREF`), i ostrzega, gdy
`WET_RAW >= DRY_RAW`. Wzorzec „zapisz też surowe dane i warunki pomiaru" jest wart
skopiowania.

## Wady — czego nie powtarzać

Wszystkie zweryfikowane w kodzie.

1. **Powiadomienia Telegram nigdy nie działały.** `TelegramNotifier._post()` woła
   `urequests.post(url, json=..., timeout=10)`, ale `request()` w `lib/urequests.py`
   (linia 35) ma sygnaturę `(method, url, data, json, headers, stream)` — **nie przyjmuje
   `timeout`**. Każde wywołanie kończy się `TypeError`, połkniętym przez `except
   Exception`. Fallback na plain text wywala się identycznie.
2. **Miękki warunek stopu pompy jest matematycznie nieosiągalny.** Sprawdzanie startuje po
   8 s, wymaga 6 potwierdzeń co 0,5 s = 11 s, a failsafe tnie na 10 s. Pompa **zawsze**
   kończy na limicie czasu, a raport zawsze mówi „MAX_PUMP_S". Pętla zamknięta jest iluzją —
   realnie to sterowanie w otwartej pętli na stały czas.
3. **Timeout HTTP dłuższy niż watchdog** (10 s vs 8 s). Gdyby `urequests` obsługiwał
   `timeout`, jedno zawieszone połączenie resetowałoby płytkę.
4. **Podlewanie awaryjne liczy od bootu, nie od ostatniego podlewania.**
   `last_safeguard_ts` jest zapisywany do pliku, ale nikt go nigdy nie czyta —
   `start_safeguard_timer()` uzbraja timer na 100 h przy każdym starcie. Przy resecie co
   kilkadziesiąt godzin bezpiecznik nie odpali nigdy. `last_cycle_ts` jest obsłużony
   poprawnie; ta asymetria wygląda na przeoczenie.
5. **Awaria wyświetlacza zabija cały system.** Nic, co jest tylko informacyjne, nie powinno
   stać na ścieżce startu przed watchdogiem.
6. **Zapis stanu nie jest atomowy** mimo nazwy funkcji — `remove()` + `rename()` zostawia
   okno, w którym plik nie istnieje. Zanik zasilania w tym momencie kasuje historię.
7. **`soil_calibration.json` jest sierotą** — żaden plik go nie czyta, `main.py` ma
   kalibrację zaszytą na sztywno. Wartości w nim są w dodatku odwrócone (`dry_raw` 18125 <
   `wet_raw` 19142), a `raw_to_pct()` przy ujemnym zakresie zwraca `None` — przepisanie ich
   do kodu dałoby „CAL ERR" przy każdym pomiarze.
8. **Konfiguracja wymieszana z kodem** — sekrety w plaintext, dwie kopie `main` różniące się
   nastawami i żaden sposób, by stwierdzić, która jest właściwa.

## Różnice względem nowego schematu

Odczytane z `schemat_sterownika_final.svg` (v5).

| Obszar | Stary kod | Nowy schemat |
|---|---|---|
| Wyświetlacz | OLED SSD1306, I2C GP0/GP1 | **brak** — LED_OK (GP18), LED_AL (GP19) |
| Klimat | DHT22 na GP22, zasilanie GP21 | **BME280** po I2C (GP4/GP5) |
| Sondy gleby | jedna, GP26, zasilanie GP28 | **dwie** — MOIST_M (GP26), MOIST_S (GP27), przełączane P-MOS-em AO3401 przez SENS_EN (GP15) |
| HC-SR04 | TRIG 16 / ECHO 17, zasilanie przełączane GP11 | TRIG **GP14** / ECHO **GP13**, zasilany na stałe, ECHO przez dzielnik 1 k/2 k |
| Pompa | GP15 | **GP16** (PUMP_EN) |
| Wejścia | brak | **SW1** (GP10, pompa na żądanie), **SW2** (GP11, pomiar poziomu), **LEAK** (GP12, elektrody wycieku), SW3 na RUN (reset sprzętowy) |
| Zasilanie | — | 12 V → R-78E5.0 → 5 V, VSYS przez SB560, bufor 4700 µF, masa w gwiazdę, AGND osobno |
| Zakres | 1 doniczka | **4 doniczki, 1 pompa** |

Dwie konsekwencje dla kodu od pierwszej linii:

- **SENS_EN ma odwróconą logikę.** P-MOS z podciągnięciem bramki do +3V3 (R6) oznacza, że
  **stan niski włącza** sondy, a hi-Z przy resecie je odłącza. Odwrotnie niż
  `PowerSwitch(active_high=True)` w starym kodzie.
- **Cztery doniczki, dwie sondy, jedna pompa** — nie ma odwzorowania 1:1 między pomiarem a
  nawadnianiem. Jedna sonda „master" rządzi grupą, zgodnie z opisami MS1/MS2 na schemacie
  (bazylia/mięta/kolendra kontra tymianek).

Schemat dokłada też warstwę sprzętową, której stary układ nie miał: **R5 (10 kΩ) trzyma
bazę Q1 przy masie**, gdy pin Pico jest w stanie wysokiej impedancji, a **R9 (10 kΩ)
wymusza stan wysoki na wejściu modułu przekaźnika**. Podczas resetu, przed wykonaniem
pierwszej linii kodu, pompa jest wyłączona sprzętowo — kod nie musi się już ścigać z czasem
przy starcie.
