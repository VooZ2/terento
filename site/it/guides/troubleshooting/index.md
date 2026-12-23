---
title: "Il Mac non rileva il Garmin? Aiuto mappe — Terento"
canonical: https://terento.app/it/guides/troubleshooting/
---

# Risolvi i problemi di orologio Garmin e mappe su Mac

Trova il tuo problema, da un orologio Garmin che il Mac non rileva a un download della mappa non riuscito, e segui i brevi passaggi. Se niente funziona, invia un rapporto e ci darò un’occhiata.

## Garmin Edge non rilevato dal Mac

I ciclocomputer Garmin Edge più recenti con supporto alle mappe si collegano al Mac come gli orologi Garmin attuali, quindi la maggior parte dei passaggi di questa pagina vale anche per un Edge: usa un cavo USB dati, chiudi Garmin Express e attendi fino a 2 minuti. I modelli Edge meno recenti che compaiono nel Finder come disco funzionano in modo diverso.

[Leggi la guida Garmin Edge](https://terento.app/it/guides/install-garmin-maps-edge-mac/)

## Problemi di connessione dell’orologio Garmin

### Orologio Garmin non rilevato dal Mac

Collega l’orologio direttamente al Mac con un cavo USB che trasferisca i dati, sbloccalo e attendi fino a 2 minuti: Terento lo rileva automaticamente.

1. Usa un cavo dati. I cavi solo di ricarica e alcuni hub USB non funzionano.
2. È normale che l’orologio o l’Edge non compaia nel Finder: macOS non apre come disco la maggior parte degli orologi Garmin attuali e dei modelli Edge più recenti. Terento comunica direttamente con il dispositivo.
3. Su un Mac portatile, se macOS chiede se consentire il collegamento dell’accessorio, scegli Consenti.
4. Attendi fino a 2 minuti mentre Terento controlla la connessione.
5. Se l’orologio non appare ancora, scollegalo, attendi qualche secondo e ricollegalo.
6. Se è aperta un’altra app, vedi [Garmin Express o un’altra app sta usando l’orologio](https://terento.app/it/guides/troubleshooting/#garmin-busy).

### Garmin Express o un’altra app sta usando l’orologio

Chiudi Garmin Express e le app di trasferimento file come Android File Transfer, OpenMTP o MacDroid: solo un’app alla volta può usare la connessione con l’orologio o con l’Edge.

1. Chiudi Garmin Express, Android File Transfer, OpenMTP, MacDroid e le altre app MTP. Se Terento indica un’app, chiudi prima quella. Garmin Express resta attivo anche dopo la chiusura della finestra: chiudilo dall’icona nella barra dei menu, oppure chiudi “Garmin Express Service” in Monitoraggio Attività.
2. Se Garmin Express continua ad aprirsi da solo, vai in Impostazioni di Sistema › Generali › Elementi login ed estensioni e disattiva la voce Garmin nell’elenco delle app autorizzate in background.
3. Chiudi anche Acquisizione Immagine, Foto e Anteprima se sono aperte.
4. Se l’orologio appare nel Finder, espellilo da lì.
5. Scollega l’orologio, ricollegalo e poi scegli “Refresh” in Terento.

### Più dispositivi Garmin collegati

Scollega tutti i dispositivi Garmin tranne l’orologio che vuoi usare: Terento funziona con un solo Garmin alla volta.

1. Scollega gli altri orologi, ciclocomputer e dispositivi portatili Garmin.
2. Lascia collegato l’orologio scelto e attendi che Terento lo trovi.

### Orologio Garmin non riconosciuto: modalità USB (MTP)

Se Terento indica che l’orologio non è pronto per il trasferimento dei file, imposta la modalità USB dell’orologio su MTP, se il tuo modello ha questa impostazione.

1. Sull’orologio apri Modalità USB, di solito in Impostazioni › Sistema. Non tutti i modelli la hanno.
2. Scegli MTP.
3. Scollega l’orologio e ricollegalo.

Più dettagli

MTP (Media Transfer Protocol) è il modo in cui la maggior parte degli orologi Garmin attuali condivide i file via USB, come i telefoni Android. macOS non supporta MTP in modo nativo, quindi l’orologio non appare come disco; Terento usa MTP da solo, quindi non ti servono Android File Transfer né OpenMTP.

### Orologio Garmin rilevato ma non pronto

Se Terento trova l’orologio ma la connessione non è pronta entro 2 minuti, scollega l’orologio e ricollegalo.

1. Chiudi le altre app che potrebbero usare l’orologio. Vedi [Garmin Express o un’altra app sta usando l’orologio](https://terento.app/it/guides/troubleshooting/#garmin-busy).
2. Prova un’altra porta USB o un altro cavo.
3. Se continua a succedere, riavvia l’orologio e ricollegalo.

Più dettagli

I blocchi occasionali della connessione sono un limite noto della versione attuale.

### L’orologio Garmin non risponde più

Scollega l’orologio, attendi qualche secondo e ricollegalo: la connessione si è interrotta o l’orologio ha smesso di rispondere a Terento.

1. Se Terento stava installando, aggiornando o rimuovendo una mappa, dopo il ricollegamento apri “Manage maps” e controlla il risultato prima di riprovare.
2. Riavvia l’orologio se succede di nuovo.

## Controlli di orologio e mappe

### Installazione mappe non disponibile per questo modello Garmin

Terento installa mappe solo sugli smartwatch Garmin con supporto alle mappe abilitati in Terento.

1. Verifica che il tuo modello di orologio supporti le mappe.
2. Terento controlla il suo elenco aggiornato a ogni collegamento. Se il tuo modello viene abilitato in seguito, ricollega l’orologio.
3. Indicaci il modello esatto così possiamo valutarlo. Vedi [Come segnalare un problema con Terento](https://terento.app/it/guides/troubleshooting/#send-report).

Più dettagli

Puoi comunque collegare l’orologio e sfogliare le mappe.

### Terento non è riuscito a controllare l’orologio Garmin

Verifica che il Mac sia connesso a Internet e ricollega l’orologio: Terento ha bisogno di Internet per verificare se su questo orologio si possono installare mappe.

1. Apri un sito web per verificare che il Mac sia online.
2. Scollega l’orologio e ricollegalo per ripetere il controllo.
3. Se non riesce ancora, attendi qualche minuto e riprova.

### L’elenco delle mappe Garmin non si carica o Terento va aggiornato

Se Terento non riesce a caricare l’elenco attuale delle mappe, controlla la connessione Internet e riprova tra qualche minuto.

1. Se questa versione di Terento è troppo vecchia per l’elenco attuale e Terento segnala una versione più recente, installa l’aggiornamento.
2. Finché Terento mostra un elenco salvato meno recente, l’installazione e l’aggiornamento delle mappe del catalogo restano non disponibili fino a quando non è possibile verificare l’elenco attuale.

Più dettagli

Le mappe già presenti sull’orologio non sono interessate.

## Download delle mappe e spazio libero

### Download della mappa Garmin non riuscito

Controlla la connessione Internet e riprova più tardi: Terento scarica ogni mappa direttamente dal suo provider, e i provider a volte sono lenti o temporaneamente non disponibili.

1. Leggi il motivo indicato accanto alla mappa. Se il provider non è raggiungibile o i download sono sospesi, riprova più tardi.
2. Avvia di nuovo l’installazione.

### Spazio insufficiente sul Mac per scaricare la mappa

Libera spazio sul Mac e riprova: Terento ha bisogno di spazio temporaneo per scaricare e preparare una mappa.

1. Elimina i file che non ti servono più e svuota il Cestino.
2. Riprova. Le regioni grandi richiedono più spazio.

### Spazio insufficiente per le mappe Garmin sull’orologio

Scegli una regione più piccola o rimuovi una mappa che non ti serve più: Terento controlla lo spazio libero sull’orologio prima di installare e non inizia se le mappe non ci stanno.

1. Scegli una regione più piccola o meno mappe.
2. Apri “Manage maps” e rimuovi una mappa che non ti serve più.
3. Un aggiornamento richiede spazio extra mentre la nuova mappa viene verificata. Libera spazio se un aggiornamento non può iniziare.

## Installare, aggiornare e rimuovere mappe

### Installazione della mappa non riuscita: mappa rimasta sull’orologio

Rimuovi la mappa rimasta in “Manage maps” e poi installala di nuovo.

1. Ricollega l’orologio e attendi che Terento sia pronto.
2. Apri “Manage maps” e controlla l’elenco.
3. Se la mappa dell’installazione non riuscita è nell’elenco, rimuovila e poi installala di nuovo.
4. Se non riesce di nuovo, [invia un rapporto](https://terento.app/it/guides/troubleshooting/#send-report).

Più dettagli

Se un’installazione si interrompe dopo l’inizio della copia, parte della mappa può restare sull’orologio e Terento non la rimuove automaticamente.

### Aggiornamento o rimozione della mappa molto lenti

Nella versione attuale è previsto: durante l’aggiornamento o la rimozione di una mappa l’avanzamento può restare per un po’ su una percentuale alta prima di terminare.

1. Non scollegare l’orologio mentre Terento è al lavoro.
2. Attendi che Terento segnali che ha finito.
3. Se Terento segnala un errore, ricollega l’orologio e controlla “Manage maps” prima di riprovare.

Più dettagli

Lascia l’orologio collegato e il Mac attivo.

## Ottenere assistenza

### Come segnalare un problema con Terento

Nella schermata di errore scegli “Report issue”: Terento apre GitHub con il rapporto salvato sul Mac già compilato.

1. In seguito puoi usare “Report latest failure” in “Diagnostics”.
2. Se il modulo GitHub è vuoto, fai clic nel campo del rapporto, premi ⌘A e poi ⌘V.
3. Controlla il rapporto prima di pubblicarlo: le issue su GitHub sono pubbliche.
4. Non hai un account GitHub? Scrivi a [hello@terento.app](mailto:hello@terento.app?subject=Terento%20installation%20issue) indicando il modello dell’orologio, la regione della mappa e cosa è successo.

Metti una mappa gratuita sul tuo Garmin

[Scarica per Mac](https://terento.app/it/download/) [Usa l’installer web](https://terento.app/it/install/)
