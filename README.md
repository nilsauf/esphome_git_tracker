# Git-Commit eines ESPHome-Pakets

Der Textsensor `package_commit` meldet beim Start den vollständigen Git-Hash des Paket-Repositorys, den ESPHome bei der Codegenerierung aus dem lokalen Checkout gelesen hat. Das Gerät fragt keinen Git-Server ab.

## Komponente über Git laden

Lege den Ordner `components/package_commit` mit seinen drei Dateien direkt im Stammverzeichnis deines Git-Repositorys ab. Wenn du das optionale Paket nutzen möchtest, lege `sensor.yaml` daneben auf der obersten Ebene ab. Ersetze in den Beispielen `user/esphome-package-commit` durch dein Komponenten-Repository und `user/repo` durch das Repository mit deiner `common.yaml`. Die Namen sind Platzhalter.

### Variante mit Sensor in der Geräte-YAML

```yaml
packages:
  common: github://user/repo/common.yaml@main

external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]

text_sensor:
  - platform: package_commit
```

### Variante mit Sensor als Git-Paket

```yaml
packages:
  common: github://user/repo/common.yaml@main
  commit_sensor: github://user/esphome-package-commit/sensor.yaml@main

external_components:
  - source: github://user/esphome-package-commit@main
    components: [package_commit]
```

In dieser Variante liefert `sensor.yaml` bereits den Textsensor. Verwende pro Gerät nur eine Variante. Ergänze bestehende YAML-Abschnitte, sodass kein Abschnitt auf oberster Ebene doppelt vorkommt. Kompiliere und installiere die Firmware. Im Build-Protokoll findest du `Package Commit`, in Home Assistant unter den Diagnose-Entitäten des Geräts den Sensor „user⁄repo Git-Commit“.

### Eigener Git-Server

Für einen eigenen Server kannst du die GitHub-Kurzform ersetzen. Hier ein Ausschnitt für die Variante mit Sensor als Paket.

```yaml
packages:
  common:
    url: https://git.example.org/team/geraete.git
    ref: main
    files: [common.yaml]
  commit_sensor:
    url: &sensor_url https://git.example.org/team/esphome-package-commit.git
    ref: main
    files: [sensor.yaml]

external_components:
  - source:
      type: git
      url: *sensor_url
      ref: main
    components: [package_commit]
```

## Name und Kategorie

Ohne `name` enthält der Sensorname den vollständigen Repository-Namen einschließlich Besitzer oder Gruppen und Untergruppen. Das gilt bei automatischer Auswahl und bei expliziter `source`. Groß- und Kleinschreibung bleiben erhalten.

| Quelle | Sensorname |
| --- | --- |
| `github://user/heizung/common.yaml@main` | `user⁄heizung Git-Commit` |
| `https://git.example.org/team/haus/Smart-Home.git` | `team⁄haus⁄Smart-Home Git-Commit` |

ESPHome reserviert den normalen Schrägstrich für URL-Pfade. Der Sensor verwendet deshalb im Anzeigenamen den Unicode-Bruchstrich `⁄` (U+2044). In der YAML-Quelladresse bleibt das normale `/` stehen. Der Hostname, Anmeldedaten, das abschließende `.git`, die YAML-Datei und der Branch gehören nicht zum Sensornamen. Bei lokalen `file://`-Quellen wird nur der Repository-Ordner angezeigt, damit lokale Verzeichnispfade privat bleiben.

Wenn der Name das ESPHome-Limit von 120 UTF-8-Bytes überschreitet, entfällt zunächst der Zusatz „ Git-Commit“. Ist der Repository-Name allein zu lang, fordert die Validierung einen kürzeren expliziten Namen an. Vergib auch bei gleichen Pfaden auf verschiedenen Servern oder mehreren Branches desselben Repositorys eindeutige Namen.

Die Standardkategorie ist `diagnostic`. Du kannst beide Werte unabhängig voneinander setzen. Verwende z. B. in der Variante mit Sensor in der Geräte-YAML folgenden Abschnitt.

```yaml
text_sensor:
  - platform: package_commit
    name: "Firmwarestand"
    entity_category: ""
```

Der leere String entfernt die Kategorie. Lässt du nur die Zeile `entity_category` weg, erscheint „Firmwarestand“ unter Diagnose. Die optionale `sensor.yaml` enthält nur den Plattform-Eintrag, damit beide Standardwerte greifen.

Bei einem Update ersetze die Komponentendateien und gegebenenfalls die bisherige `sensor.yaml`. Entferne feste Namen in der Geräte-YAML, wenn du den automatisch erzeugten Namen möchtest. Wenn du bereits Automationen oder Dashboards verwendest, prüfe nach der Umbenennung die Entitäts-ID in Home Assistant.

## Welche Quelle wählt der Sensor?

- Ein explizites `source` im Textsensor hat Vorrang. Damit lässt sich auch das eigene Repository wählen, wenn es als Git-Paket geladen wurde.
- Automatisch berücksichtigt die Komponente die unter `packages` geladenen Git-Quellen. Reine `external_components`-Einträge zählen nicht dazu.
- Wenn das Komponenten-Repository auch Git-Pakete liefert und weitere Quellen vorhanden sind, überspringt der Sensor alle Paketquellen aus seinem eigenen Repository. Die Zuordnung erfolgt über den tatsächlichen Ladepfad der Komponente und die Git-URL. Branch und Tag sind für diesen Vergleich unerheblich. Bei HTTP(S) sind die Schreibweisen mit und ohne abschließendes `.git` gleichwertig. Verwende möglichst dieselbe URL. Server-Aliase oder verschiedene Protokolle werden nicht zusammengeführt.
- Bleibt eine andere Quelle übrig, wird sie ausgewählt. Mehrere andere Quellen erfordern eine explizite Zuordnung, auch bei unterschiedlichen Branches desselben Repositorys. Siehe `examples/mehrere.yaml`. Übernimm dafür den Textsensor in die Geräte-YAML und lass das optionale `sensor.yaml` weg.
- Ist das eigene Repository die einzige Git-Paketquelle, wird deren Commit angezeigt. Ohne Git-Paket kann der Sensor keinen Wert ermitteln.

## Lokale Installation und Updates

Alternativ kannst du `components/package_commit` nach `/config/esphome/components/package_commit` kopieren. Die Beispiele `examples/beispiel.yaml`, `examples/kurzform.yaml` und `examples/mehrere.yaml` zeigen die lokale Einbindung. Bei einer lokalen Komponente gibt es kein eigenes Git-Repository zu überspringen.

Ein Push allein aktualisiert keine Firmware. Beachte den Cache für Pakete und externe Komponenten. Bei Bedarf kannst du im Eintrag unter `external_components` auf der Ebene von `components` vorübergehend `refresh: always` setzen. Vermeide gleichzeitige Aktualisierungen desselben Checkouts während der Codegenerierung.

## Kompatibilität

Die automatische Erkennung nutzt interne ESPHome-Funktionen. Bei älteren oder geänderten Versionen kann eine explizite `source` oder eine Anpassung erforderlich sein. Geprüft mit ESPHome 2026.12.1, lokal umgeleiteten Git-Adressen, nativem Host-Build und ESP32-Codegenerierung. Kein Test im Home-Assistant-Add-on oder auf physischer Hardware.
