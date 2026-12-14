# pemon-information-table
A table that displays various information about Geometry Dash's Platformer Demons

## Einmal pro Tag automatisch bei Windows-Anmeldung

Nach Installation gibt es nur **Pemon Daily Sync**, mit einem Ausloeser:

- Beim Anmelden an Windows (auch nach PC-Neustart).

Der erste **erfolgreiche** Lauf eines Berliner Kalendertags zaehlt.
In `.sync-state/last-success.json` wird das Datum gespeichert. Weitere
Starts am selben Tag ueberspringen den Scan, auch wenn du den PC
mehrmals neu startest. Schlaegt der Abgleich fehl, darf der naechste
Start am selben Tag erneut versuchen. Ein Logon ist eine Windows-Anmeldung,
kein Start vor dem Login. Bleibt der PC tagelang angemeldet, gibt es
bewusst keinen neuen Lauf bis zur naechsten Windows-Anmeldung. Der PC muss eingeschaltet, der Benutzer
angemeldet und das Netzwerk verfuegbar sein.

Der taegliche **leichte Watch-Modus** geht durch die Seiten der
GD-Suche nach offiziell gerateten Platformer Demons. Dabei gleicht
er Level-IDs, Ratings, Difficulty, Metadaten-Fingerprints und Creator-
Usernames ab. **Er laedt nicht alle Levels einzeln erneut herunter.**
Nur neu entdeckte bzw. veraenderte Levels werden vollstaendig abgefragt.
Reine Creator-Umbenennungen aus den GD-Suchergebnissen brauchen keinen
Level-Download. Dies reduziert die Anzahl an GD-Anfragen erheblich,
aber der komplette Suchseiten-Scan bleibt notwendig, um auch aeltere
geanderte Eintraege und Usernamen zu erkennen. Es ist kein Echtzeit-Push.
Der GD-Server kann Anfragen blockieren; die Anfragen werden begrenzt.

Vorhandene Eintraege werden nicht automatisch geloescht.
Bisherige Rating-Daten, manuelle Checkpoints, NONG/UNKNOWN-Regeln und
andere manuelle Felder bleiben erhalten; neue Levels erhalten den
Berliner Tag ihrer ersten Erkennung als `rateDate`.
Der Git-Push erfolgt nur bei Datenveraenderungen. Eine separate
Arbeitskopie liegt in `.sync-state/checkout`; offene Projektdateien
werden nicht ueberschrieben. Das Log ist `.sync-state/daily-sync.log`.

### Einmalige Einrichtung nach dem Update

Im lokalen Repository in PowerShell:

```powershell
git pull
.\.sync-state\venv\Scripts\python.exe -m unittest discover -s tests
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/install_daily_sync.ps1
```

Das Installationsskript aktualisiert **Pemon Daily Sync** auf den Anmelde-Ausloeser und **loescht die alte Aufgabe Pemon Rating Watch**.

Manuell ausloesen (die Tages-Sperre bleibt aktiv):

```powershell
Start-ScheduledTask -TaskName 'Pemon Daily Sync'
```

Fuer einen ausdruecklich erzwungenen Testlauf (auch am selben Tag)
oder den selten gewuenschten Vollabgleich:

```powershell
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --all
```

Nur ein erfolgreicher Lauf beider Listen zaehlt als Tageslauf.
Einzelne Listen lassen sich jederzeit manuell pruefen, ohne den Tagesmarker
zu veraendern:

```powershell
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --unrated-only
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --rated-only
```

Dabei wird nur die jeweilige Liste gescannt; bei einem Rating-Wechsel
werden beide Listen gemeinsam aktualisiert und gestaged. Ohne Scope-Parameter bleiben beide Listen aktiv. Mit `--all`
werden alle Eintraege der gewaehlten Liste erneut heruntergeladen.
Mit `--check` wird nur der GitHub-Zugriff ueberprueft und kein
erfolgreicher Tageslauf gespeichert.

## GitHub Actions

Der bisherige stündliche GitHub-Zeitplan ist entfernt. Der Workflow bleibt
manuell startbar. Der erste GitHub-Runner wurde vom GD-Server mit HTTP 403
abgewiesen; die Node.js-Warnung war nicht die Ursache. Der tägliche Windows-Lauf
verwendet keinen GitHub Actions Runner. Optional kann ein manueller Workflow
über die Repository-Variable `PEMON_RUNNER` andere Runner-Labels erhalten.



## Unrated / Hyped Platformer Demons

The same daily run also scans GD's Hyped search (type 31, demon,
platformer, noStar). It writes `src/assets/unrated-pemon-ids.txt` and
`src/assets/unrated-pemons.json`, which the website shows under
**Unrated Pemons** at `/unrated-pemons`.

This tracks discovered and manually added unrated levels permanently until
they receive a rating (or are verified not to be platformers). Leaving Hyped
alone does not remove a level. Existing tracked IDs outside Hyped are
reused from JSON without another download in watch mode. New manual IDs
and new or changed Hyped entries are downloaded; creator names can be
refreshed from search. The rated scan detects newly rated platformer demons
and removes them from the unrated list, including in rated-only mode.
An unrated-only scan can promote newly downloaded levels but does not
recheck the rating of every existing manual entry.
Unrated metadata uses the same schema and conservative merge rules as rated
data, with rating Unrated and firstSeen instead of a rate date.
An explicit full sync refreshes all tracked unrated entries. A failed
or ambiguous Hyped search does not overwrite the previous snapshot.
The unofficial API's filtering and availability depend on the GD server.

Hyped search results may describe a suggested rating rather than an official
Demon flag. The filtered search supplies candidates; the download endpoint
verifies that each new or changed candidate is a platformer with zero awarded
moons. The log shows the raw search difficulty, Demon flag, star and length
fields as well as the download verification. Unrated levels use the generic
Demon label instead of claiming an official Demon tier.

### Manually add unrated IDs

Append one numeric ID per line to `src/assets/unrated-pemon-ids.txt`, then
commit and push that file before running the daily sync. The automation uses
its own checkout and cannot see uncommitted local edits.

```powershell
git add src/assets/unrated-pemon-ids.txt
git commit -m "Add tracked unrated platformer demons"
git push
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --unrated-only
```

Manually added IDs are treated as demon candidates. Unrated levels have no
official demon tier to verify. An individual download returning `-1` removes the level from both the
unrated TXT and JSON files without aborting the run. This also applies to
temporarily unavailable levels; if rediscovered in Hyped or manually added
again, they can be included again. Other invalid responses and HTTP errors
still abort the sync rather than silently discarding data.

### Interrupted syncs / resume

Each successfully processed level (including removals and rating transitions)
is checkpointed immediately in `.sync-state/unrated-progress.json` or
`.sync-state/rated-progress.json` using atomic writes. After an interruption,
rerun the same sync command. Search pages are scanned again, but completed
level downloads are reused if their source metadata and existing record still
match. Checkpoints are kept outside the Git checkout and cleared only after
the respective data files have been saved successfully. The public website
is updated after the usual successful commit/push, not after every download.

## Rated classic demons

The existing Windows logon task now runs a separate classic demon sync after
the platformer sync. Each has its own success marker and commit; a successful
platformer sync is not repeated just because the classic scan failed.
Classic data is published to `src/assets/demon_ids.txt` and
`src/assets/demons.json`, with consecutive numbers and no rateDate.
The initial scan reads the official Awarded search (type 11) down to
Celestial Radiance (15195827), plus an independent rated search split by classic
length. Rated levels outside that Awarded segment are sorted by ascending ID,
then Celestial Radiance and later Awarded levels follow in oldest-to-newest
server order. Platformers and non-demons are excluded. Later runs repeat the
Awarded scan and refresh the historical IDs via batched search requests.
The small demon-order.json marker records the ordering version, not dates.
The scan uses search metadata rather than downloading every level individually;
existing manual NONG/UNKNOWN fields and uncapped object counts are preserved.
The current rated snapshot excludes levels no longer returned as rated, with
guards against incomplete or suspiciously truncated responses.
The first scan can be substantially longer than a platformer scan. If the
server does not expose the anchor or the full required history, it aborts
rather than inventing the order. The existing Windows task does not need
reinstallation, but the local scripts must be updated with git pull.

```powershell
git pull
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --classic-only
# Repeat the independent rated discovery if necessary:
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --classic-only --all
```

The classic sync is also available as a manual GitHub Actions workflow;
there is no hourly or separate scheduled GitHub job.

### Classic sync interruption / resume

Classic search pages and prepared entries are saved immediately in
`.sync-state/classic-progress.sqlite3`, outside the data checkout.
A repeat of the same command after an error or interruption reuses saved
pages without another GD request and resumes the remaining work. The
Awarded head is refreshed before publication to include new ratings.
The journal is cleared only after all three output files are written.
Live search omissions are reconciled via ID lookups and verified rated
levels are included rather than aborting merely because they were omitted
from the independent search. IDs outside the Awarded snapshot are treated
as historical; the server does not supply independent rating timestamps.
To intentionally discard checkpoints, stop the sync before deleting the
SQLite file. An older version of the script did not save its search pages,
so runs interrupted before this change cannot be restored from the text log.

### Import a Geometry Dash list into Unrated Pemons

Add one GD **list ID** per line to `src/assets/unrated-pemon-list-imports.txt`.
The next unrated or combined sync retrieves its level IDs in list order,
skips existing and already known rated IDs, and sends new candidates through
the ordinary unrated verification and checkpoint pipeline. The queue is
cleared only after the unrated data is successfully saved. It is not a
recurring subscription to the list. To run immediately:
```powershell
git pull
.\.sync-state\venv\Scripts\python.exe scripts/run_daily_sync.py --force --unrated-only
```

### Rated Pemon ordering

Rated discovery uses the official Awarded search (type 11), newest first.
Newly discovered levels are inserted in chronological Awarded order, never
sorted by upload ID. Existing historical numbering is preserved except
when a previously missed level must be inserted before a newer known level.
The TXT and JSON numbers are recalculated together. Unrated-only promotions
use the same Awarded ordering; if the new level is not yet visible in the
Awarded feed, the sync retains its checkpoint and retries rather than
guessing a position. Existing rateDate values are preserved.
