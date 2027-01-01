# Qobuz Connect per piCorePlayer e LMS 1.0.3

Con questa integrazione puoi selezionare un player Squeezebox o Squeezelite
direttamente nell’app Qobuz. Il Raspberry Pi che ospita Lyrion Music Server
gestisce la riproduzione, anche quando cambi dispositivo.

- Trasferisci un brano dal telefono al player mantenendo la posizione.
- Riproduci album dal vivo senza pause sui player compatibili grazie alla coda di LMS.
- Controlla la riproduzione e il volume dall’app Qobuz e visualizza i metadati in LMS.

Il progetto integra **[QobuzProxy 1.9.0 di Leo Lobato](https://github.com/leolobato/qobuz-proxy)**
con il **bridge Python e il plugin Perl per LMS di [Fabrizio Balducci](https://github.com/fabrus69)**.
L’archivio include la licenza MIT originale e i crediti completi. È un progetto
indipendente della comunità.

## Novità della 1.0.3

La pagina delle impostazioni mostra correttamente i trattini nel menu dei
player e i separatori nei crediti. Lo ZIP aggiorna la data dei template per
facilitare il rinnovo della cache di LMS. Sono inclusi l’accesso OAuth e
l’installazione automatica delle dipendenze introdotti nelle versioni precedenti.

## Installazione con LMS

Servono un player configurato, un account Qobuz con accesso allo streaming,
Python 3.10 o successivo e pip sul server LMS. Su piCorePlayer verifica con
`python3 --version` e `python3 -m pip --version`. Se mancano, installa le
estensioni con `tce-load -wi python3.tcz python3-pip.tcz`. LMS deve poter
scrivere nella cartella del plugin e raggiungere PyPI.

### Se il repository GitHub è privato

Dal computer accedi a GitHub e scarica dalla [release 1.0.3](https://github.com/fabrus69/qobuz-connect-lms/releases/tag/v1.0.3)
i file `QobuzConnect-v1.0.3.zip`, `QobuzConnect-v1.0.3.zip.sha256` e
`repo-local.xml`. Nella cartella dei download esegui questi comandi.
Su Linux sostituisci `shasum -a 256` con `sha256sum`. Fermati se la verifica
fallisce. Se necessario sostituisci `picoreplayer.local` con l’indirizzo del Raspberry.

```sh
shasum -a 256 -c QobuzConnect-v1.0.3.zip.sha256
ssh tc@picoreplayer.local 'mkdir -p /tmp/qobuz-lms-repo'
scp QobuzConnect-v1.0.3.zip repo-local.xml tc@picoreplayer.local:/tmp/qobuz-lms-repo/
ssh tc@picoreplayer.local 'cd /tmp/qobuz-lms-repo && python3 -m http.server 8766 --bind 127.0.0.1'
```

Lascia aperto il terminale. In **Impostazioni → Plugin → Repository aggiuntivi**
incolla questo indirizzo, che LMS raggiunge direttamente sul Raspberry.

```text
http://127.0.0.1:8766/repo-local.xml
```

Dopo l’installazione rimuovi l’indirizzo temporaneo dall’elenco, applica la
modifica e premi Ctrl+C nel terminale. Ripeti la procedura per gli aggiornamenti.

### Quando il repository sarà pubblico

Se indice e ZIP sono accessibili senza autenticazione, basta aggiungere
questo indirizzo in LMS. Finché GitHub è privato, LMS può ricevere un errore
404 anche se hai effettuato l’accesso dal browser. Non inserire token nell’URL.

```text
https://raw.githubusercontent.com/fabrus69/qobuz-connect-lms/main/repo.xml
```

### Attivazione e primo ascolto

1. Applica la modifica, seleziona **Qobuz Connect** e riavvia LMS quando richiesto.
2. Apri **Impostazioni → Plugin → Qobuz Connect**. Al primo avvio attendi
   qualche minuto mentre LMS prepara il bridge Python.
3. Seleziona il player e premi **Accedi con Qobuz**. Consenti i popup e lascia
   aperte le impostazioni. Inserisci le credenziali solo sul sito di Qobuz.
   Se hai aperto le impostazioni da più di dieci minuti, ricarica la pagina.
4. Nell’app Qobuz sulla stessa rete scegli il dispositivo dal menu Connect
   e avvia un brano. Per provare il gapless disattiva ripetizione, riproduzione
   casuale e dissolvenza in LMS.

### Aggiornamento, rimozione e problemi comuni

- Per aggiornare o rimuovere il plugin usa **Impostazioni → Plugin**.
  Il riavvio di LMS interrompe la riproduzione. Dopo un aggiornamento LMS
  può reinstallare le dipendenze.
- La disinstallazione può conservare il player e la sessione. Per ripartire
  da zero ferma LMS, sposta `prefs/plugin/qobuzconnect.prefs` in una cartella
  privata fuori dalle preferenze attive e riavvia LMS. Proteggi questo file
  e i backup perché possono contenere il token.
- Se la preparazione si blocca, controlla il file
  `Cache/InstalledPlugins/Plugins/QobuzConnect/runtime/setup.log`, verifica
  pip e Internet, poi riavvia LMS. Per il login e la riproduzione consulta
  `server.log` e `qobuzconnect-bridge.log`, spesso in `/tmp` su piCorePlayer.
  Oscura dati personali e token prima di condividere i log.
- Se il player non compare verifica la rete locale, mDNS e la porta 8690.
  Per l’audio verifica il player selezionato, la porta del proxy 7121 e
  l’interfaccia CLI di LMS, normalmente sulla porta 9090.

## Alternativa via SSH per un bridge esterno

Usa un solo metodo di installazione sullo stesso server. Questa procedura
installa il bridge in `/opt/qobuz-bridge` e richiede l’archivio dei sorgenti.

Scarica `qobuz-connect-lms-1.0.3.tar.gz` e il corrispondente file `.sha256`.
Nella cartella dei download verifica l’archivio con `shasum -a 256 -c qobuz-connect-lms-1.0.3.tar.gz.sha256`
su macOS o `sha256sum -c qobuz-connect-lms-1.0.3.tar.gz.sha256` su Linux.
Procedi solo se il controllo riesce.

Dal computer, sostituendo il nome del Raspberry se necessario, esegui

```sh
scp qobuz-connect-lms-1.0.3.tar.gz tc@picoreplayer.local:/tmp/
ssh tc@picoreplayer.local
```

Sul Raspberry installa Python e pip con `tce-load -wi python3.tcz python3-pip.tcz`
se mancano. Poi esegui

```sh
cd /tmp
tar xzf qobuz-connect-lms-1.0.3.tar.gz
cd qobuz-connect-lms-1.0.3
sudo sh install.sh
```

Verifica il backup di piCorePlayer prima di riavviare il Raspberry. Riavvia LMS
dalla pagina di piCorePlayer. In **Impostazioni → Plugin → Qobuz Connect** accedi
a Qobuz dopo aver selezionato il player. Apri Qobuz sulla stessa rete e scegli il
dispositivo dal menu Connect. Usa una rete fidata e proteggi le preferenze e i
backup di LMS, che contengono il token di accesso.

Per rimuovere l’installazione via SSH, ferma LMS ed esegui
`sudo sh uninstall.sh` dalla cartella estratta. Riavvia LMS e controlla
il backup di piCorePlayer. Le preferenze possono restare sul server.
