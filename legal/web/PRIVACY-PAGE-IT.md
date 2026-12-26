# Privacy

Questa informativa riguarda il sito Terento, l’app macOS e l’installer web. Non serve un account. Mappe e dati del dispositivo restano sul Mac o nel browser; la diagnostica e le statistiche limitate descritte sotto vengono condivise separatamente.

## Contatti

Titolare del trattamento: privato. Leggi [Informazioni su Terento](/it/about/) o scrivi a [privacy@terento.app](mailto:privacy@terento.app) per i tuoi dati.

## Diagnostica dell’app

Nell’app scaricata da terento.app due flussi sono attivi per impostazione predefinita per migliorare affidabilità e compatibilità. Durante l’installazione non c’è una scelta di condivisione. Disattiva ciascun flusso in **Terento → Diagnostics** senza limitare l’app. Questo interrompe gli invii futuri e cancella la relativa coda non inviata. I rapporti inviati non si eliminano dall’app; usa il contatto sopra per le richieste sui dati.

- **Compatibilità:** modello e firmware dell’orologio, versioni app/macOS, fornitore/mappe scelti, esito e informazioni tecniche limitate sugli errori, oltre a brevi note sull’esito di connessione dell’orologio, verifica del modello e caricamento del catalogo e sul motivo per cui un’installazione non è potuta partire, raggruppate da un codice casuale creato a ogni avvio dell’app.
- **Compatibilità, dalla versione 1.4.0:** anche il motivo per cui l’orologio non si è connesso o il catalogo delle mappe non si è caricato. Se l’orologio è occupato: quali di queste app sono in esecuzione sul Mac (Garmin Express o il suo servizio in background, OpenMTP, MacDroid, Android File Transfer, Image Capture) e se macOS indica che un programma sta occupando l’orologio; nessun’altra app viene segnalata. Se l’orologio è connesso in una modalità che Terento non può usare: il codice prodotto USB, che indica un tipo di prodotto e non il tuo orologio, e il tipo di connessione USB. Se il catalogo non si è caricato: un motivo da un elenco fisso (catalogo non disponibile o incompatibile, nessuna connessione a internet, tempo scaduto, errore del server, risposta illeggibile).
- **Uso delle mappe:** fornitore, mappa/regione, esito del download o installazione, ora, build e ID casuali di operazioni/eventi. Le importazioni `.img` personali sono escluse.

I rapporti escludono Garmin Unit IDs, valori dei numeri di serie, account, percorsi locali, mappe e log grezzi. I rapporti individuali sono privati; vengono pubblicati solo risultati aggregati di compatibilità verificati. La base è il legittimo interesse a migliorare affidabilità e copertura dei dispositivi, ai sensi dell’art. 6(1)(f) GDPR.

**Versione Mac App Store.** Entrambi i flussi sono disattivati finché non scegli di condividere. Dopo un’installazione o un aggiornamento di mappa riuscito, Terento chiede se condividere i risultati dell’installazione con Terento; nulla è preselezionato. **Share** attiva entrambi i flussi e condivide anche quell’installazione o quell’aggiornamento; **Don't share** li lascia disattivati. Dopo **Not now** non viene condiviso nulla e Terento lo chiede ancora una volta dopo la successiva installazione o aggiornamento riuscito, poi non più. Le versioni fino alla 1.2.2 inclusa lo chiedono solo dopo un’installazione, offrono solo **Share** e **Not now** e registrano **Not now** come rifiuto di condividere; dalla 1.3.0 Terento lo chiede ancora una volta se hai rifiutato in una di queste versioni. Puoi cambiare la scelta in qualsiasi momento in **Terento → Diagnostics**. Per questa versione la base è il tuo consenso, ai sensi dell’art. 6(1)(a) GDPR; revocarlo interrompe gli invii futuri e non incide su quanto già inviato. I suoi rapporti riportano un’indicazione App Store nella versione dell’app.

## Installer web

L’installer web ti permette di installare mappe sull’orologio da Google Chrome, Microsoft Edge, Opera o Brave su un computer, senza l’app. Il browser legge dall’orologio, sul tuo computer, ciò che gli serve, come modello, spazio libero e mappe.

Quando scegli una mappa, il server di Terento la scarica dal fornitore originale e la passa al tuo browser. La copia è creata solo per la tua richiesta, non viene condivisa ed è eliminata appena il browser l’ha ricevuta, o dopo due ore se non viene ritirata. Il fornitore vede il server di Terento, non te. Per ogni copia il server conserva un registro della mappa (fornitore, mappa, regione e versione), della sua dimensione, di quanto è arrivato al browser, degli orari, dell’esito e della versione dell’installer web, senza nulla su di te, sul browser o sull’orologio. Questi registri sono conservati per 24 mesi.

La pagina invia a Terento, per ogni passaggio, brevi note che non ti identificano: se questo browser può essere usato, se l’orologio si è collegato e come si è conclusa ogni installazione, aggiornamento o rimozione di mappa. Contengono:

- modello dell’orologio, versione del software e codice modello USB (uguale per tutti gli orologi di quel modello)
- sistema operativo e browser, con la loro versione principale
- la versione dell’installer web, uguale per tutti gli utenti
- fornitore, mappa, fascia di dimensione e se si trattava di una nuova installazione o di un aggiornamento
- il passaggio non riuscito, un codice di motivo fisso, codici di errore standard del browser, del nostro server o dell’orologio e la durata di scrittura e verifica
- un codice casuale creato a ogni apertura della pagina, per raggruppare i passaggi di una visita

Non contengono mai numero di serie o Unit ID dell’orologio, il tuo indirizzo IP, nomi di file, l’elenco delle mappe sull’orologio o testi di errore. L’indirizzo IP è usato nella memoria del server per limitare quante richieste può fare un computer; non viene scritto nel database e viene cancellato periodicamente e al riavvio del server. Le note ci mostrano quali orologi, sistemi e browser funzionano e ci aiutano a correggere gli errori. Le installazioni e gli aggiornamenti di mappe, riusciti o non riusciti, vengono conteggiati anche nelle statistiche di installazione di Terento, insieme a quelli fatti con l’app; la pagina [Compatibilità](/it/compatibility/) mostra quante installazioni riuscite sono state fatte con l’app e quante con l’installer web. La base è il legittimo interesse ai sensi dell’art. 6(1)(f) GDPR. La pagina non ha un interruttore; contattaci per opporti. Le singole note sono private e conservate per 24 mesi.

Alcuni dati restano nel tuo browser, non sul nostro server: quali mappe l’installer web ha installato e su quale orologio, per poterle aggiornare o rimuovere in sicurezza in seguito, una copia temporanea di una mappa fino all’installazione e la lingua scelta. Per riconoscere l’orologio salva un codice a senso unico ricavato dai dati dell’orologio e da un valore casuale, da cui non si può risalire al numero di serie. Cancellare nel browser i dati del sito dell’installer web rimuove tutto questo. Come il resto del sito, anche la pagina dell’installer web carica le statistiche del sito Umami, descritte più sotto.

## Connessioni del sito e dell’app

Le richieste al sito, all’installer web, API, catalogo e aggiornamenti possono comunicare IP e metadati ai fornitori di hosting e sicurezza. Nell’app le mappe si scaricano direttamente da Freizeitkarte, OpenTopoMap, MapRando, BBBike, OSMapaPL, OpenFietsMap, Lucky Maps o T-MZ; a queste connessioni si applicano le loro regole privacy. Il controllo all’avvio recupera informazioni sulla versione, non l’app. La versione Mac App Store non controlla gli aggiornamenti; li fornisce Apple. Download, aggiornamenti e valutazioni nell’App Store sono gestiti da Apple secondo la sua [informativa sulla privacy](https://www.apple.com/legal/privacy/). Apple fornisce a Terento statistiche sui download e, solo se hai accettato di condividere i dati di analisi con gli sviluppatori, rapporti sugli arresti anomali e statistiche di utilizzo.

**Immagine del dispositivo.** Quando è collegato un dispositivo Garmin, l’app mostra un’immagine del suo modello. L’app scaricata da terento.app carica questa immagine dal server di Terento o dal server di immagini di Garmin (`res.garmin.com`); per alcuni modelli apre prima la pagina prodotto pubblica del modello su `garmin.com` per trovare l’immagine. Garmin riceve così il tuo indirizzo IP e i normali dati della richiesta, tra cui nome e versione dell’app; l’indirizzo richiesto indica a quale modello si riferisce l’immagine. I server di Garmin possono impostare cookie; restano nell’archivio dell’app e vengono inviati solo a Garmin. La richiesta non contiene numero di serie, Unit ID né dati di account o mappe. L’immagine viene conservata sul tuo Mac. A queste connessioni si applica l’[informativa sulla privacy di Garmin](https://www.garmin.com/en-US/privacy/global/). Le versioni Mac App Store fino alla 1.2.1 inclusa non inviano richieste a Garmin e mostrano un’immagine propria di Terento; le versioni più recenti caricano l’immagine come l’app scaricata da terento.app.

Le connessioni forniscono contenuti e funzioni richieste e proteggono dagli abusi. Il trattamento per sicurezza si basa sul legittimo interesse ai sensi dell’art. 6(1)(f) GDPR.

## Assistenza e segnalazioni pubbliche

Se ci scrivi, riceviamo indirizzo, messaggio e allegati per rispondere e analizzare il problema. Non inviare mappe, credenziali o identificativi privati del dispositivo. L’assistenza si basa sul legittimo interesse a rispondere alle richieste e mantenere l’app.

Una issue GitHub è distinta dalla diagnostica automatica: la controlli e invii tu; contenuti e nome account possono essere pubblici. Si applica l’[informativa GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). Le donazioni facoltative avvengono tramite [Buy Me a Coffee](https://www.buymeacoffee.com/privacy-policy), che tratta i dati di pagamento secondo le proprie condizioni.

## Rapporti di assistenza

Quando l’app offre di inviare un rapporto di assistenza a Terento, il rapporto viene inviato solo se scegli di inviarlo, dopo averne visto il contenuto. Contiene i dettagli ripuliti usati anche per le segnalazioni GitHub: versioni dell’app e di macOS, modello e variante dell’orologio, passaggio non riuscito, categoria e messaggio di errore, provider e regione della mappa e tempi, oltre all’eventuale descrizione che aggiungi. Esclude numeri di serie, Unit IDs, account, percorsi locali, log grezzi e mappe; non serve un account GitHub. Non inserire dati personali nella descrizione. Dalla versione 1.3.0 la versione Mac App Store lo propone dopo un’installazione non riuscita, finché non condividi i risultati dell’installazione.

I rapporti di assistenza servono solo a diagnosticare il problema segnalato, non sono usati per statistiche e sono conservati per 12 mesi. L’accesso è riservato all’amministrazione del progetto, che vede un rapporto insieme alla diagnostica della stessa installazione o aggiornamento per indagare il problema. Il tuo indirizzo IP è usato nella memoria del server per limitare invii ripetuti; non viene salvato con il rapporto né nel database e viene cancellato periodicamente e al riavvio del server. La base è il legittimo interesse a rispondere alla tua richiesta e mantenere l’app, ai sensi dell’art. 6(1)(f) GDPR.

## Statistiche e memoria del browser

Umami viene caricato per tutti i visitatori per misurare visualizzazioni, clic, confronti tra stili di mappa, download e i passaggi dell’installer web (controllo del browser, orologio collegato, esito dell’installazione), senza dati sul tuo orologio o sulle sue mappe. Misura anche la velocità di caricamento delle pagine e registra gli errori negli script del sito; nomi di cartelle locali, indirizzi e-mail, numeri di serie e altri identificativi vengono rimossi dai dettagli dell’errore prima dell’invio. Non usa cookie di tracciamento. Può trattare URL di pagina/provenienza, browser, sistema, dispositivo e posizione approssimativa. I valori UTM nei link descrivono le fonti delle campagne. Terento li trasmette tramite URL senza salvare campagne nel browser. Le statistiche servono a migliorare il sito e misurare le campagne sulla base del legittimo interesse, art. 6(1)(f) GDPR. Non ci sono banner di consenso analitico o interruttori sul sito; contattaci per opporti. Le statistiche sono separate dalle impostazioni diagnostiche dell’app.

La lingua scelta viene memorizzata come `terento-language` nella memoria locale. Questa preferenza richiesta è separata dall’analisi. Cloudflare può usare cookie di sicurezza secondo le impostazioni di protezione.

## Destinatari e conservazione

Sito, installer web, API e database usano Hostinger; Cloudflare distribuisce e protegge il traffico. Umami opera su `stats.enduristas.lt`. Consulta [Cloudflare](https://www.cloudflare.com/privacypolicy/) e [Hostinger](https://www.hostinger.com/legal/privacy-policy) per i loro trattamenti. Le configurazioni possono comportare trattamenti fuori dallo SEE; contattaci per le disposizioni applicabili.

La politica di conservazione della diagnostica inviata e delle note dell’installer web è di 24 mesi. L’accesso è riservato all’amministrazione del progetto. I backup cifrati del database dell’API e della configurazione del server sono conservati fino a 14 giorni su un dispositivo separato controllato dal progetto. La corrispondenza di assistenza è conservata finché necessaria per la richiesta, controversie collegate o obblighi legali. Chiedici altri periodi specifici dei servizi o informazioni su un rapporto.

## Scelte e diritti

Puoi richiedere accesso, rettifica, cancellazione o limitazione e opporti ai trattamenti basati sul legittimo interesse. La portabilità si applica quando ricorrono i requisiti legali.

Scrivi a [privacy@terento.app](mailto:privacy@terento.app). Normalmente rispondiamo entro un mese e spieghiamo eventuali proroghe previste dalla legge. I rapporti non sono associati a un account o identificatore diretto del dispositivo; potrebbero servire informazioni per individuare il tuo. Puoi presentare reclamo all’[autorità lituana VDAI](https://vdai.lrv.lt/) o a un’altra autorità competente.

## Campi tecnici della diagnostica

La compatibilità può includere un nome modello MTP ripulito, USB VID/PID, trasporto, categoria dell’origine dell’identità (mai il valore), versioni mappe, orari, ID casuali, fase dell’errore, codici autorizzati app/nativi, stato scrittura/pulizia e avanzamento approssimativo. Gli import personali usano categorie generiche. Nessun flusso invia manifesti, ID oggetti MTP, hash delle mappe o errori non filtrati.

I rapporti possono includere anche la descrizione originale del modello XML (fino a 160 caratteri) e il codice prodotto del modello (fino a 64 lettere ASCII, cifre o trattini). Questi dati identificano un modello, non un singolo orologio. Sono esclusi documenti XML completi, Unit ID e numeri di serie. Le associazioni dei codici e le correzioni amministrative sono conservate separatamente dal rapporto originale.

Aggiornamento: 27 dicembre 2026.
