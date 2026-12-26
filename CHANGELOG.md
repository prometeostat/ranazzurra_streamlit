# Novità dell'app

Le modifiche di ogni versione, dalla più recente. Il numero di versione ha tre
parti: la prima cambia con il modo di usare l'app, la seconda con l'arrivo di
nuove funzioni, la terza con le correzioni. La versione in uso è indicata in
fondo al Profilo.

## 1.4.0 · 26/12/2026

### Auguri di compleanno

Nel giorno del compleanno di un membro della squadra, in cima all'Agenda
compare una fascia con gli auguri: "Buon compleanno, Mario Rossi!", oppure
tutti i nomi quando i festeggiati sono più d'uno. L'età non viene
indicata. Chi compie gli anni, aprendo l'Agenda, riceve anche una finestra
di auguri con i palloncini, una volta per sessione.

## 1.3.0 · 21/12/2026

### Agenda con il calendario

L'Agenda si apre ora sul calendario del mese. Ogni manifestazione è
segnata da un pallino sotto i suoi giorni: teal per le gare FIN, oro per il
circuito Aquasport, grigio per le non ufficiali. Il pallino è pieno quando
ci sei anche tu, iscritto o con un tempo, vuoto altrimenti. Si cambia mese
con le frecce o scorrendo col dito; toccando il nome del mese si torna a
oggi.

Toccando un giorno compare il riassunto delle manifestazioni di quel
giorno. Per quelle da nuotare indica il termine della pre-iscrizione o le
gare già scelte e porta alla pre-iscrizione; se le pre-iscrizioni non sono
ancora aperte o sono già chiuse lo indica, e chi è già iscritto viene
portato a Le mie iscrizioni. Per quelle passate indica quanti di noi hanno
gareggiato e porta ai risultati, gli stessi di Cerca > Manifestazioni.

L'elenco di prima resta disponibile con il selettore Elenco in cima alla
pagina.

## 1.2.2 · 21/12/2026

### Pre-iscrizione con un solo bottone

Il passaggio Rivedi e conferma è stato eliminato: molti atleti si fermavano
lì convinti di aver già salvato, e la pre-iscrizione non veniva registrata.
In Iscriviti e in Modifica ora c'è un unico bottone, Salva, che registra
subito le gare scelte.

Dopo il salvataggio si apre al centro dello schermo una finestra con il
messaggio "Pre-iscrizione avvenuta con successo!" e l'elenco delle gare
così come sono state registrate. Se sono state tolte tutte le gare, la
finestra indica che la pre-iscrizione è stata annullata. Gli eventuali
errori, per esempio un tempo scritto in un formato non valido, compaiono
subito sopra il bottone e in quel caso non viene salvato nulla.

## 1.2.1 · 14/12/2026

### Resta connesso, nuova correzione

La correzione della versione 1.1.0 non era sufficiente: anche con la spunta
Resta connesso, l'app chiedeva di nuovo e-mail e password dopo la chiusura,
dopo qualche minuto di inattività o all'apertura dall'icona sulla home.
L'accesso restava salvato nel browser, ma non arrivava al server.

Ora, con la spunta attiva, l'app ti riconosce per 30 giorni dall'ultimo
utilizzo. All'apertura compare per un istante "Un attimo…" e la pagina si
carica senza chiedere credenziali. Al primo accesso dopo l'aggiornamento la
password potrebbe servire un'ultima volta.

Su iPhone è preferibile aprire l'app dall'icona sulla home, perché Safari può
cancellare l'accesso dopo circa una settimana di inutilizzo. La spunta vale per
il singolo dispositivo: su un telefono o un computer non tuo lasciala
disattivata oppure, al termine, premi Esci.

## 1.2.0 · 30/11/2026

### Classifiche del circuito Aquasport

In Cerca, tra Manifestazioni e Calcolatore, è disponibile la voce Aquasport.
In alto compaiono le giornate della stagione, con la spunta su quelle già
disputate, e tre classifiche.

Società mostra la classifica del circuito dopo la giornata selezionata, con i
punti di ogni giornata sotto ciascun nome e il dettaglio delle partenze
toccando la riga. Giornata riporta i nostri atleti con i punti della
classifica assoluta, quelli di categoria e il totale; toccando un nome si
vedono gare, tempi, posizioni e punti. Atleti somma i punti individuali su
tutte le giornate, e dai bottoni in alto si apre la classifica di una singola
giornata.

Il bottone Regole punti riassume il regolamento: da 10 punti al primo a 1 al
nono, sia in classifica assoluta sia di categoria, al massimo due atleti per
società in ogni classifica, punteggio doppio per le staffette.

### Segni accanto ai tempi

In Cerca > Manifestazioni ogni tempo è accompagnato da un segno: 🔥 personale,
📈 miglior tempo delle ultime tre stagioni, 🆕 prima volta in quella gara e in
quella vasca. Il confronto considera tutte le manifestazioni precedenti a
parità di gara e vasca; con il filtro sulle sole gare ufficiali FIN, solo
quelle.

### Più pre-iscrizioni aperte in Agenda

Quando sono aperte più pre-iscrizioni, l'Agenda ne mostra fino a tre: la più
urgente in evidenza, le altre in righe compatte con il bottone Vai. In testa
quelle ancora da decidere, in ordine di scadenza; in fondo quelle completate o
scadute. Il nome della manifestazione rimanda al sito ufficiale o, in
mancanza, al programma.

### Manifestazioni rimosse dal calendario

Una manifestazione tolta dal calendario scompare dall'Agenda entro un minuto.
Se si arriva a Iscriviti da un link non più valido, l'app lo segnala invece di
aprire un'altra manifestazione.

### Per allenatori e amministratore

In Gestione > Iscrizioni gare la tabella si modifica come un foglio di
calcolo: le righe si aggiungono in fondo e si eliminano con il cestino.
L'Excel esportato segue il tracciato del portale federale, con l'ID della
manifestazione e il codice FIN di ogni atleta. L'ID FederNuoto si inserisce in
Anagrafica manifestazioni, dove ora è possibile anche disattivare e riattivare
una manifestazione. I risultati delle giornate Aquasport si caricano da
Gestione > Aquasport.

## 1.1.0 · 26/10/2026

### Calcolatore dei punteggi FIN

In Cerca è disponibile il Calcolatore, in due modalità. Calcolatore Punti
restituisce il punteggio a partire da gara, vasca, sesso, categoria e tempo
(minuti, secondi, centesimi). Calcolatore Tempo fa il percorso inverso: dato
un punteggio, indica il tempo più lento che lo raggiunge.

I tempi base sono quelli della tabella individuale FIN 2026/2027: 1157 valori,
18 gare in vasca corta e 17 in vasca lunga, dalla M20 alla M100. Il tempo base
vale 1000 punti e gli altri punteggi sono in proporzione. Il calcolatore non
usa il database, quindi funziona anche per tempi non ancora nuotati. Dove la
tabella federale non riporta il tempo base (quasi sempre in M100, più un paio
di gare a delfino in M95) l'app segnala che il punteggio non è calcolabile.

### Preferiti salvati

Le stelle assegnate agli atleti ora sono salvate in modo permanente: restano
dopo l'uscita, al prossimo accesso e anche da un altro dispositivo. In
precedenza si perdevano alla scadenza della sessione. L'elenco nel Profilo
include anche gli atleti che non hanno ancora gareggiato nella stagione, così
la stella si può sempre togliere.

### Resta connesso

La spunta Resta connesso mantiene l'accesso per trenta giorni, rinnovati a
ogni apertura, anche quando l'app si apre dall'icona sulla home. Il bottone
Esci chiude la sessione in modo definitivo.

### Scadenza delle pre-iscrizioni

In cima all'Agenda una fascia indica la data entro cui comunicare le gare per
la prossima manifestazione: gialla finché c'è margine, rossa negli ultimi
giorni, azzurra se la pre-iscrizione è già fatta, e in quel caso con il
termine per eventuali modifiche.

La data indicata è **il giorno prima dell'apertura ufficiale delle
iscrizioni**, non la chiusura: entro quel giorno gli allenatori raccolgono le
adesioni da caricare sul portale federale. Le modifiche successive restano
possibili dall'app, ma l'iscrizione potrebbe essere già stata inviata, e in
quel caso va avvisato l'allenatore. Per il 9° Trofeo Città di Belluno del 21
novembre la data era il 30 ottobre.

La stessa data compare anche in cima a Iscriviti e a Modifica. In precedenza lì
era indicato solo il termine ultimo per le modifiche, due settimane più tardi,
che poteva far pensare di avere più tempo; ora resta riportato sotto, in
secondo piano.

## 1.0.0 · 14/10/2026

### Iscrizioni alle gare

In Cerca la prima voce è Iscrizioni, con tre funzioni: Iscriviti per scegliere
le gare, Modifica per cambiarle, Vedi le mie iscrizioni per consultare quelle
in corso e quelle passate.

In Iscriviti si sceglie la manifestazione e si selezionano le gare. Il campo
del tempo è precompilato con il personale sulla stessa distanza e nella stessa
vasca: si può modificare e, se lasciato vuoto, vale il personale. Se la
manifestazione prevede un
limite di gare individuali, le caselle in eccesso si disattivano. Per le
staffette si indica solo la disponibilità: composizione e frazioni le decide
l'allenatore, e non rientrano nel limite.

Modifica elenca le manifestazioni ancora da disputare in cui si hanno gare;
quelle con il termine scaduto restano visibili in sola lettura, con la data di
scadenza. Vedi le mie iscrizioni mostra prima le gare da nuotare, dalla più
vicina, poi lo storico, e per ogni gara lo stato: iscritto, disponibilità per
le staffette, nuotata. In Agenda ogni manifestazione aperta ha il bottone
Iscriviti.

### Termini per le adesioni

Le adesioni si raccolgono da 30 giorni prima dell'apertura ufficiale fino al
giorno prima della chiusura; l'ultimo giorno serve alla squadra per il
caricamento sul portale federale. La data di riferimento è sempre visibile
sopra l'elenco delle gare: fino a quel giorno le scelte si possono modificare,
dopo restano in sola lettura. Per correzioni fuori termine occorre rivolgersi
all'amministratore.

### Programma delle gare

Le gare hanno ora giornata e fascia oraria (mattino, pomeriggio, sera) e, in
iscrizione e in Cerca > Manifestazioni, sono raggruppate nell'ordine di
svolgimento. Per le manifestazioni passate senza programma l'elenco resta
invariato.

### Gare ufficiali e non ufficiali

Un filtro a tre opzioni distingue le manifestazioni del calendario federale
dalle altre (circuito Aquasport, acque libere, gare sociali). È presente nella
scheda atleta, nei confronti, nelle classifiche e in Agenda. Il filtro agisce
solo sulla visualizzazione: tutti i tempi restano archiviati.

### Certificato medico

Il Profilo mostra la scadenza del certificato medico con un indicatore a
colori: verde se valido, giallo a meno di due mesi dalla scadenza, rosso se
scaduto. La data è registrata dall'amministratore.

### Pari merito nelle classifiche

Gli atleti con lo stesso tempo al centesimo occupano la stessa posizione e
compaiono entrambi in elenco. In precedenza uno dei due risultava una
posizione più in basso o, sull'ultima riga visibile, non compariva affatto.

### Altre modifiche

Nella scheda atleta un interruttore permette di vedere tutte le gare nuotate
o solo il miglior tempo di ogni stagione. L'Agenda copre i 75 giorni
successivi. Da questa versione la pagina Novità descrive le modifiche di ogni
rilascio.
