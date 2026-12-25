# Squawk: Bedienungsanleitung

*[English version](MANUAL.md)*

Squawk zeigt live, welche Flugzeuge gerade unterwegs sind, auf einer Karte oder wie auf dem
Radarschirm der Flugsicherung. Die Oberfläche ist englisch. Englische Beschriftungen stehen hier
*kursiv*.

![Kartenansicht mit einem ausgewählten Flugzeug und seinen Details](screenshots/map.jpg)

## So funktioniert es

Die meisten Flugzeuge senden laufend Position, Höhe und Geschwindigkeit per Funk (ADS-B).
Freiwillige empfangen diese Signale und stellen sie kostenlos ins Internet. Squawk fragt dort alle
paar Sekunden die Flugzeuge im sichtbaren Kartenausschnitt ab. Nötig ist nur Internet, kein Konto
und kein Empfänger.

Nicht jedes Flugzeug erscheint: Manche senden keine Position, und in Bodennähe oder über dem Meer
fehlen oft Empfänger. Squawk ist nicht für die Navigation gedacht.

## Karte bedienen

| Aktion | Maus und Tastatur | Touchscreen |
|---|---|---|
| Karte verschieben | ziehen | wischen |
| Zoomen | Mausrad oder **+** / **−** | zwei Finger oder **+** / **−** |
| Details eines Flugzeugs öffnen | anklicken | antippen |
| Details schließen | **×** oder `Esc` | **×** |
| Erklärung zu einem Feld mit gepunkteter Linie | Maus darüberhalten | antippen |
| Overwatch-Pin setzen | Rechtsklick | lange drücken |
| Flugzeug suchen | `Strg+F`, eingeben, `Enter` | Suchfeld oben |
| Radaransicht ein/aus | `Strg+R` | *Radar view* |
| Overwatch ein/aus | `Strg+O` | *Overwatch* |

Gesucht wird nach Rufzeichen (z. B. `DLH400`), Kennzeichen (z. B. `D-ABCD`) oder ICAO-Hex, auch
außerhalb des Kartenausschnitts (mit der Datenquelle OpenSky nur eingeschränkt).

## Farben und Symbole

| Farbe | Bedeutung |
|---|---|
| Orange → Gelb → Grün → Blau → Violett | Höhe, von 0 ft bis 40.000 ft (12.000 m) und mehr |
| Grau | am Boden, Höhe unbekannt oder seit 30 Sekunden kein neues Signal |
| Rot, pulsierend | Notfall |

Die Symbole unterscheiden große Jets, Jets, Kleinflugzeuge und Hubschrauber. Ein kleines Rechteck
ist ein Fahrzeug am Flughafen.

Beim ausgewählten Flugzeug zeigt die durchgezogene Linie den geflogenen Weg seit dem Start, die
gestrichelte Linie die vermutliche Strecke.

## Details eines Flugzeugs

Angezeigt wird nur, was das Flugzeug sendet und die Datenquelle liefert.

| Feld | Bedeutung |
|---|---|
| *Type*, *Category* | Flugzeugtyp, Größenklasse |
| *Registration*, *Built*, *Operator* | Kennzeichen, Baujahr, Betreiber |
| *ICAO hex* | feste Funkadresse des Flugzeugs |
| *Callsign* | Rufzeichen des Flugs |
| *From*, *Via*, *To*, *Airline* | Start, Zwischenstopp, Ziel, Fluggesellschaft |
| *Remaining* | Luftlinie bis zum Ziel |
| *Squawk* | vierstelliger Code, den die Flugsicherung zuteilt |
| *Altitude*, *GPS altitude* | Höhe nach Luftdruck, Höhe nach GPS |
| *Selected alt.* | im Autopiloten eingestellte Höhe |
| *Ground speed* | Geschwindigkeit über Grund |
| *Airspeed* | Geschwindigkeit in der Luft: angezeigt (IAS), tatsächlich (TAS), Mach (M) |
| *Vertical rate* | Steigen ↑ oder Sinken ↓ |
| *Track* | Flugrichtung (0° = Norden, 90° = Osten) |
| *Wind*, *Outside temp.* | Wind und Außentemperatur am Flugzeug, berechnet |
| *Position*, *Position from* | Koordinaten und wie sie ermittelt wurden |
| *Last seen* | Zeit seit dem letzten Signal |
| *Flight path* | seit wann der Flugweg bekannt ist |
| *Source* | Datenquelle |

Die Strecke ist die *übliche* für dieses Rufzeichen, kein Flugplan. Sie kann falsch sein.

**Markierungen:** *MILITARY* = Militär, *ON GROUND* = am Boden, *STALE* = Daten veraltet,
*ROUTE UNCONFIRMED* = Strecke passt nicht zur Position.

**Notfallcodes:** 7500 = Entführung (*HIJACK*), 7600 = Funkausfall (*RADIO FAILURE*),
7700 = allgemeiner Notfall (*EMERGENCY*).

**Einheiten:** 1 ft = 0,3 m · 1 kt = 1,85 km/h · 1 nm = 1,85 km ·
FL350 = 35.000 ft ≈ 10.700 m

## Radaransicht

![Radaransicht mit Datenblöcken und Entfernungsringen](screenshots/radar.png)

Neben jedem Flugzeug steht ein Datenblock:

```
DLH4AB        Rufzeichen
120↑ 250      Höhe in 100 ft (hier 12.000 ft), steigend, 250 kt
```

- *GND* = am Boden, `---` = Höhe unbekannt.
- Der Strich zeigt, wo das Flugzeug in einer Minute sein wird. Die Punkte sind seine letzten
  Positionen.
- Weiß = ausgewählt, Rot = Notfall, Graugrün = am Boden oder veraltet.
- Die Ringe zeigen die Entfernung in nm zur nächsten Flugsicherungszentrale. Es gibt sie nur in
  Europa und Nordamerika.
- Weit herausgezoomt verschwinden die Datenblöcke.

## Overwatch

Overwatch beobachtet einen Ort, zum Beispiel dein Zuhause, und zeigt automatisch, was dort fliegt.

![Overwatch verfolgt ein Flugzeug im Kreis um den Pin](screenshots/overwatch.jpg)

1. Auf der Karte den Ort suchen und den Pin setzen: Rechtsklick oder lange drücken.
2. *Overwatch* einschalten.

Um den Pin liegt ein gestrichelter Kreis. Ist er leer, wartet Squawk (*Standby*). Fliegt etwas
hinein, zoomt Squawk auf das nächstgelegene Flugzeug, folgt ihm und öffnet die Details. Verlässt es
den Kreis, kommt das nächste an die Reihe. Das Feld mit *Tracking …* zeigt das verfolgte Flugzeug,
seinen Abstand zum Pin und seine Höhe.

- **Anderem Flugzeug folgen:** anklicken oder antippen (*Following your pick*). Auf die leere Karte
  tippen, und Overwatch wählt wieder selbst.
- **Details ausblenden:** mit **×**. Overwatch läuft weiter und öffnet sie beim nächsten Flugzeug.
- **Eigener Zoom:** Wenn du selbst zoomst, behält Overwatch diesen Zoom bei.
- **Karte frei bewegen:** Overwatch ausschalten. Der Pin bleibt gespeichert.
- **Pin versetzen:** an der neuen Stelle erneut setzen.

Unter den Zoomtasten erscheint eine weitere Taste, sobald ein Pin gesetzt ist:

| Taste | Sichtbar | Wirkung |
|---|---|---|
| Punkt im gestrichelten Kreis | Overwatch aus | Karte auf den Pin zentrieren |
| Kreis im Rahmen | Overwatch an | Karte bleibt auf dem Pin, statt dem Flugzeug zu folgen |

### Desktop-Widget

Die Taste *Widget* in der Symbolleiste verkleinert Squawk zu einem kleinen Fenster in der rechten
unteren Bildschirmecke (dafür braucht es einen Pin). Es zeigt den ganzen Beobachtungskreis mit dem
Pin in der Mitte, im selben Aussehen wie die App (Karte oder Radaransicht); die Karte bewegt und
zoomt sich nicht. Das Flugzeug, das Overwatch verfolgt, ist
mit Flugweg und Route hervorgehoben.

- **Verschieben:** mit der Maus ziehen.
- **Menü:** Rechtsklick: *Only on alerts* (nur bei Alarm), *Open full window* (zurück zum normalen
  Fenster), *Quit* (beenden).
- **Only on alerts** (`Strg+M`): Das Widget wartet als kleines Headset-Symbol am rechten
  Bildschirmrand. Es erscheint, solange ein unter *Track first* angehaktes Flugzeug (z. B. Militär
  oder ein Notfall) im Kreis ist, und wird 5 s nachdem es den Kreis verlassen hat wieder zum Symbol.
  Symbol anklicken, dann `Strg+M`, und das Widget bleibt immer sichtbar.
- Squawk startet so, wie du es verlassen hast: als Widget oder als normales Fenster.
- Unter Linux mit Wayland (z. B. Hyprland) bestimmt der Desktop, wo Fenster erscheinen: Ohne
  Fensterregel landet das Widget mit Rahmen in der Bildschirmmitte. Die Regel steht in der README.

## Menüs

### Symbolleiste und Statuszeile

| Element | Funktion |
|---|---|
| *Source* | Datenquelle |
| *Refresh* | Abstand zwischen zwei Abfragen in Sekunden |
| Suchfeld | Flugzeug suchen |
| *Radar view* | Radaransicht ein/aus |
| *Overwatch* | Overwatch ein/aus |
| *Widget* | Squawk als kleines Fenster in der Bildschirmecke ([Desktop-Widget](#desktop-widget)) |
| *Settings* | Einstellungen |

Die Statuszeile unten zeigt Anzahl der Flugzeuge, Datenquelle, letzte Aktualisierung und, falls
begrenzt, die übrigen Abfragen (*quota*).

### Rundes Display

<img src="screenshots/round.png" width="360" alt="Rundes Display: Menütaste oben, Details unten">

Im Rundmodus ersetzt die Taste **☰** oben die Symbolleiste. Das Menü enthält *Source*,
*Radar view*, *Overwatch*, *Settings* und *Leave round screen mode*. Die Details stehen im unteren
Drittel und lassen sich durch Wischen verschieben. Suchfeld und *Refresh* gibt es hier nicht.

> **Achtung:** *Leave round screen mode* fragt vorher nach. Auf einem runden Display *Stay*
> wählen: Die Symbolleiste liegt sonst größtenteils außerhalb des sichtbaren Bereichs, auch
> *Settings*. Wie du zurückkommst, steht unter [Hilfe bei Problemen](#hilfe-bei-problemen).

### Einstellungen (*Settings*)

*Save* speichert, *Cancel* verwirft. Lange Seiten verschiebst du mit der Leiste am rechten Rand.

**Display (Anzeige)**

| Einstellung | Bedeutung |
|---|---|
| *Look* | *Map* = Karte, *Radar scope* = Radaransicht |
| *Radar background* | *Dark map* = dunkle Karte, *Black* = nur Küsten und Grenzen, *Transparent* (nur Linux) = Küsten über dem Desktop; wirkt nach einem Neustart |
| *Range rings* | Entfernungsringe in der Radaransicht |
| *Details panel* | Details rechts (*Side panel*), als Leiste unten (*full width*) oder als schwebende Karte (*floating*) |
| *Round screen* | Rundmodus |
| *Animations* | Animationen, auf dem Raspberry Pi besser aus |

**Overwatch**

| Einstellung | Bedeutung |
|---|---|
| *Watch radius* | Radius des Kreises in nm (Standard 25 nm ≈ 46 km) |
| *Tracking zoom* | Zoom beim Verfolgen, 8 bis 15, höher = näher (Standard 11) |
| *View: Centred* | Karte bleibt auf dem Pin, statt dem Flugzeug zu folgen |
| *Flight history* | Flugweg auch für automatisch gewählte Flugzeuge laden (verbraucht Abfragen bei adsb.lol) |
| *Track first* | Vorrang für *Military* (Militär), *Fast jet* (Kampfjets und andere Hochleistungsflugzeuge), *Supersonic* (Überschall), *Emergency* (Notfall) |
| *Inner circles* | bis zu vier kleinere Kreise um den Pin mit Name und Durchmesser. Flugzeuge darin werden namentlich aufgelistet. *Priority* = Vorrang vor allem anderen. Namen löschen entfernt den Kreis |
| *Clear the pin* | Pin löschen |
| *Widget size* | Durchmesser des Desktop-Widgets in Pixeln (Standard 320) |
| *Widget shows* | *Always* (immer) oder *Only for Track first aircraft* (dazwischen das Headset-Symbol; `Strg+M`) |

**API keys (Zugangsschlüssel):** freiwillig. Kostenlose Schlüssel für adsb.lol und OpenSky erhöhen
die Zahl der erlaubten Abfragen.

**Privacy (Datenschutz)**

| Einstellung | Bedeutung |
|---|---|
| *Proxy* | Internetverbindung über einen Proxy, z. B. Tor. Leer = direkt. Gilt nach einem Neustart |
| *Aircraft photos* | Fotos in den Details (Standard: aus). Der Fotodienst erfährt, welches Flugzeug du ausgewählt hast |
| *Map position* | Kartenposition für den nächsten Start merken |

Die Datenquelle erfährt nur die ungefähre Region, nicht den genauen Ausschnitt. Der Pin wird nur
auf dem Gerät gespeichert. Alle Einzelheiten stehen in der
[README](../README.md#privacy--security) (englisch).

## Datenquellen

| Quelle | Hinweis |
|---|---|
| *adsb.fi* | Standard und empfohlen, kein Tageslimit |
| *adsb.lol* | 500 Abfragen am Tag. Wird es knapp, fragt Squawk seltener ab |
| *airplanes.live* | lehnt Squawk derzeit meist ab (Stand Dezember 2026) |
| *OpenSky* | höchstens alle 30 Sekunden, begrenztes Tageskontingent, weniger Details |

Der Flugweg kommt außer bei OpenSky immer von adsb.lol und zählt dort mit zwei Abfragen pro
ausgewähltem Flugzeug zum Tageslimit.

## Hilfe bei Problemen

| Meldung oder Problem | Ursache und Lösung |
|---|---|
| Rote Meldung *⚠ … showing last known data* | Internet oder Datenquelle nicht erreichbar. Squawk versucht es von selbst weiter. Bleibt die Meldung: Internet prüfen, dann andere *Source* wählen |
| *Zoomed out — showing a sample …* | Weit herausgezoomt zeigt Squawk nur eine Auswahl des weltweiten Verkehrs, einmal pro Minute aktualisiert. Näher heranzoomen |
| *Zoomed out — showing 250 nm …* | Overwatch lädt nur die Umgebung des Pins. Heranzoomen oder Overwatch ausschalten |
| *Right-click the map to place the Overwatch pin* | Es fehlt noch der Pin: Rechtsklick oder lange drücken |
| *Not currently tracked* | Das gesuchte Flugzeug wird gerade nicht empfangen |
| *proxy not usable — offline* | Proxy unter *Settings → Privacy* korrigieren oder leeren, dann neu starten |
| Keine Flugzeuge, keine Meldung | Karte verschieben oder herauszoomen. Mit Overwatch: *Watch radius* vergrößern |
| Karte springt immer zurück | Overwatch ist an. Zum freien Bewegen ausschalten |
| Karte bleibt leer | Squawk so starten: `QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" squawk` |
| Rundmodus auf rundem Display verlassen | Im [Terminal](#raspberry-pi) den folgenden Befehl eingeben, dann neu starten |

```sh
sed -i 's/^round=false/round=true/' ~/.config/Squawk/Squawk.ini
```

Ohne Tastatur am Pi: von einem anderen Computer mit `ssh name@raspberrypi.local` anmelden
(`name` = dein Benutzername, `raspberrypi` = Hostname des Pi; SSH muss auf dem Pi aktiviert sein),
den Befehl oben eingeben, dann mit `sudo reboot` neu starten.

## Raspberry Pi

Für die folgenden Schritte brauchst du eine Tastatur und ein Terminal. Läuft Squawk im Vollbild ohne
Desktop, öffnet `Strg+Alt+F2` ein Terminal, in dem du dich mit Benutzername und Passwort anmeldest.
`Strg+Alt+F1` führt in der Regel zurück.

| Aufgabe | Befehl |
|---|---|
| WLAN einrichten | `sudo raspi-config` → *System Options* → *Wireless LAN* |
| Neu starten | `sudo reboot` |
| Ausschalten | `sudo poweroff`, dann warten, bis die grüne LED aus bleibt, und erst danach den Strom trennen |

Den Strom nicht einfach im Betrieb trennen: Das kann die Speicherkarte beschädigen.

## Installation und Update

Voraussetzungen unter Linux: Python 3.9 oder neuer und eine grafische Oberfläche, auf dem
Raspberry Pi außerdem ein 64-Bit-System. Nötige Zusatzpakete und die Installation unter Windows
beschreibt die [README](../README.md#install) (englisch).

```sh
git clone https://github.com/NyxeI/squawk.git
cd squawk
./install.sh
```

Danach startest du Squawk über das Anwendungsmenü oder mit `squawk`. `squawk --mock` startet eine
Vorführung mit erfundenen Flugzeugen, auch ohne Datenquelle.

**Update:** im Ordner `squawk` ausführen, dann Squawk neu starten. Die Einstellungen bleiben
erhalten.

```sh
git pull && ./install.sh
```

**Deinstallieren:** `./install.sh --uninstall`
