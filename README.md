# Git-Commit eines ESPHome-Pakets in Home Assistant

Der Textsensor meldet beim Start den vollständigen Git-Hash des Paket-Repositorys. Der Wert gehört zur installierten Firmware. Auch Änderungen an anderen Dateien desselben Repositorys können den Hash ändern.

## Installation

1. Entpacke die ZIP-Datei auf deinem Rechner. Kopiere den Ordner `package_commit` aus `components` nach `/config/esphome/components/`, beispielsweise mit Studio Code Server. Wenn du bereits einen Ordner `components` hast, behalte dessen übrigen Inhalt bei. Die Datei `text_sensor.py` liegt danach unter `/config/esphome/components/package_commit/text_sensor.py`, zusammen mit `__init__.py` und `package_commit.h`.
2. Öffne deine Geräte-YAML im ESPHome Device Builder. Übernimm den Ausschnitt aus `beispiel.yaml` und ersetze `user/repo` durch dein Repository. Behalte den bisherigen Paketnamen bei. Ergänze vorhandene Abschnitte, sodass jeder Schlüssel auf oberster Ebene nur einmal vorkommt. Die Beispiel-YAML ist keine eigene Gerätekonfiguration.
3. Der YAML-Anker `&common_source` und der Verweis `*common_source` müssen in derselben YAML-Datei stehen. Der relative Pfad `components` bezieht sich auf den Ordner der Geräte-YAML.
4. Kompiliere und installiere die Firmware. Im Build-Protokoll steht `Package Commit` mit der vollständigen ID. Nach dem Neustart findest du bei bestehender ESPHome-API-Verbindung unter den Diagnose-Entitäten des Geräts in Home Assistant den Sensor „Common Git-Commit“.

## Aktualisierung

Mit der Kurzform prüft ESPHome 2026.12.1 den Paketstand standardmäßig im Abstand von einem Tag, wenn es die Konfiguration lädt. Ein Push löst keinen Build aus. Wähle alternativ den Ausschnitt aus `aktuell.yaml`, wenn ESPHome beim Laden nach Änderungen suchen soll. Verwende nur eine der beiden Varianten. Ersetze in der langen Variante beide Vorkommen von `user/repo`. Behalte dabei das Suffix `.git` der HTTPS-URL bei, damit die GitHub-Kurzform auf denselben Cache verweist.

Wenn du lieber zwölf Zeichen anzeigen möchtest, ergänze im Textsensor unter `entity_category` diese beiden Zeilen mit gleicher Einrückung für `filters` und `entity_category`.

```yaml
    filters:
      - lambda: return x.substr(0, 12);
```

## Funktionsweise und Grenzen

Die Komponente liest während der Codegenerierung mit `git rev-parse --verify HEAD` den von ESPHome verwalteten Checkout. Sie lädt selbst nichts von GitHub und benötigt auf dem Gerät keinen GitHub-Token. Der Hash bezeichnet das Repository zum Build-Zeitpunkt. Werden mehrere Geräte parallel gebaut, vermeide gleichzeitige Aktualisierungen desselben Cache-Verzeichnisses zwischen dem Laden des Pakets und der Codegenerierung.

Die Komponente verwendet interne ESPHome-Funktionen zur Ermittlung des Cache-Pfads. Nach einem Versionswechsel kann eine Anpassung nötig sein. Falls der Checkout fehlt, prüfe die Quellangabe und die installierte ESPHome-Version. Der Build bricht bei fehlender Quelle ab, um keinen falschen Wert anzuzeigen.

Geprüft mit ESPHome 2026.12.1, einem lokalen Git-Testrepository mit zwei Commits, dem nativen Host-Build und der ESP32-Codegenerierung. Kein Test auf einem physischen ESP oder im Home-Assistant-Add-on.
