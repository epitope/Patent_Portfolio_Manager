# Patent Portfolio Manager — Manual Backup Verification & Recovery Procedure

This guide explains how to verify a backup archive and manually recover your **internal-SSD SQLite database** and **Patent Document Vault** without overwriting intact files until verification succeeds.

> **Paths Note:** The examples below use the neutral defaults under `~/PatentPortfolioManager/`. If you configured custom or external-drive paths via `PPM_DATA_ROOT`, `PPM_VAULT_PATH`, `PPM_BACKUP_DIR`, or **Storage & Backups** (for example `/Volumes/MyExternalSSD/Patent_Vault`), substitute your active Vault, Backup, and checkout paths.

---

## 1. Where Live Data and Backups Live
* **Live SQLite Database (Internal Mac SSD):**
  `~/Library/Application Support/PatentPortfolioManager/db/patents.db`
* **Configuration & Identity File (Internal Mac SSD):**
  `~/Library/Application Support/PatentPortfolioManager/config.json`
* **Automatic Pre-Migration DB Snapshots (Internal Mac SSD):**
  `~/Library/Application Support/PatentPortfolioManager/snapshots/`
* **Patent Document Vault (Default / External Drive):**
  `~/PatentPortfolioManager/Patent_Vault/` *(or `$PPM_VAULT_PATH`; contains `.patent_vault.json` sentinel file)*
* **Verified Backups (Default / External Drive):**
  `~/PatentPortfolioManager/Patent_Backups/Patent_Backup_<YYYYMMDD_HHMMSS>.zip` + matching `.sha256` sidecar *(or `$PPM_BACKUP_DIR`)*

---

## 2. Step-by-Step Verification Before Restoring

1. **Stop the application completely** (quit `Patent Portfolio Manager.app` or press `Ctrl+C` in the Terminal running the local server so no active database writes occur).
2. **Verify the backup archive checksum on your Mac:**
   ```zsh
   BACKUP_DIR="${PPM_BACKUP_DIR:-$HOME/PatentPortfolioManager/Patent_Backups}"
   cd "${BACKUP_DIR}"
   shasum -a 256 -c Patent_Backup_<YYYYMMDD_HHMMSS>.zip.sha256
   ```
   Confirm the output prints **`OK`**. Do **not** restore an archive if checksum verification fails; try your secondary device copy instead.
3. **Extract into a temporary staging folder first** (never directly over live folders):
   ```zsh
   STAGING_DIR="${PPM_DATA_ROOT:-$HOME/PatentPortfolioManager}/Patent_Recovery_Staging"
   mkdir -p "${STAGING_DIR}"
   unzip "${BACKUP_DIR}/Patent_Backup_<YYYYMMDD_HHMMSS>.zip" -d "${STAGING_DIR}"
   ```
4. **Verify internal manifest checksums & restored database integrity** *(run from your checkout's `backend/` directory)*:
   ```zsh
   ./.venv/bin/python -c "
   import json
   from app.services.backup_service import verify_backup_archive
   print(json.dumps(verify_backup_archive('${BACKUP_DIR}/Patent_Backup_<YYYYMMDD_HHMMSS>.zip'), indent=2))
   "
   ```
   Confirm `"valid": true` and `"db_integrity": ["ok"]`.

---

## 3. Restoring the Live SQLite Database (Internal Mac SSD)

1. **Preserve the current (damaged/old) database files before replacing them:**
   ```zsh
   mkdir -p ~/Desktop/Patent_PreRestore_Safety
   mv ~/Library/Application\ Support/PatentPortfolioManager/db/patents.db* ~/Desktop/Patent_PreRestore_Safety/
   ```
   *(Removing any stale `-wal` and `-shm` files alongside `.db` is essential so SQLite does not replay old WAL frames onto the restored file.)*
2. **Copy the verified database from staging:**
   ```zsh
   cp "${STAGING_DIR}/database/patents.db" \
      ~/Library/Application\ Support/PatentPortfolioManager/db/patents.db
   ```
3. **Run `PRAGMA integrity_check` on the restored file:**
   ```zsh
   sqlite3 ~/Library/Application\ Support/PatentPortfolioManager/db/patents.db "PRAGMA integrity_check; PRAGMA foreign_key_check;"
   ```
   Confirm it prints `ok` with zero foreign-key violations.

---

## 4. Restoring the Patent Document Vault

1. **Preserve any existing vault directory if present:**
   ```zsh
   VAULT_DIR="${PPM_VAULT_PATH:-$HOME/PatentPortfolioManager/Patent_Vault}"
   mv "${VAULT_DIR}" "${VAULT_DIR}_Old_$(date +%Y%m%d_%H%M%S)"
   ```
2. **Move the verified `vault/` contents into place:**
   ```zsh
   mv "${STAGING_DIR}/vault" "${VAULT_DIR}"
   ```
3. **Confirm the sentinel file `.patent_vault.json` is present:**
   ```zsh
   cat "${VAULT_DIR}/.patent_vault.json"
   ```
4. **Ensure `config.json` points to both restored paths:**
   Check `~/Library/Application Support/PatentPortfolioManager/config.json` so `database_path`, `vault_path`, and `expected_database_id` match.

---

## 5. Final Verification & Cleanup

1. Launch the app via `~/Applications/Patent Portfolio Manager.app` or `<repo>/Launch_Patent_Portfolio_Manager.command`.
2. Open **Storage & Backups**, verify **Integrity OK** on the Live Database card, **Online** on the Document Vault card, and confirm your expected family/application counts.
3. Once verified, remove the staging directory (`rm -rf "${STAGING_DIR}"`) and keep `~/Desktop/Patent_PreRestore_Safety` only as long as needed so your internal SSD stays free.
