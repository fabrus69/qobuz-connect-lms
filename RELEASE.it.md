# Qobuz Connect per piCorePlayer e LMS 1.0.0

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

## Installazione su piCorePlayer

Servono LMS attivo, un player configurato, un account Qobuz con accesso allo
streaming, SSH, Python 3.10 o successivo, pip e una connessione Internet sul
Raspberry Pi. Il pacchetto completo si installa via SSH. Il solo gestore
dei plugin LMS non installa il bridge Python.

Scarica `qobuz-connect-lms-1.0.0.tar.gz` e il corrispondente file `.sha256`.
Nella cartella dei download verifica l’archivio con `shasum -a 256 -c qobuz-connect-lms-1.0.0.tar.gz.sha256`
su macOS o `sha256sum -c qobuz-connect-lms-1.0.0.tar.gz.sha256` su Linux.
Procedi solo se il controllo riesce.

Dal computer, sostituendo il nome del Raspberry se necessario, esegui

```sh
scp qobuz-connect-lms-1.0.0.tar.gz tc@picoreplayer.local:/tmp/
ssh tc@picoreplayer.local
```

Sul Raspberry installa Python e pip con `tce-load -wi python3.tcz python3-pip.tcz`
se mancano. Poi esegui

```sh
cd /tmp
tar xzf qobuz-connect-lms-1.0.0.tar.gz
cd qobuz-connect-lms-1.0.0
sudo sh install.sh
```

Verifica il backup di piCorePlayer prima di riavviare il Raspberry. Riavvia LMS
dalla pagina di piCorePlayer. In **Impostazioni → Plugin → Qobuz Connect** accedi
a Qobuz, seleziona il player e salva. Apri Qobuz sulla stessa rete e scegli il
dispositivo dal menu Connect. Usa una rete fidata e proteggi le preferenze e i
backup di LMS, che contengono il token di accesso.

Ogni istanza gestisce un player. Per provare il gapless disattiva in LMS la
riproduzione casuale, la ripetizione e la dissolvenza. La continuità audio
dipende dal player e dal formato delle tracce. Per aggiornamento, rimozione
e diagnostica consulta il README incluso nell’archivio.
