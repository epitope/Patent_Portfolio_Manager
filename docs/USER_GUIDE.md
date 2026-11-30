# Patent Portfolio Manager — User Guide

Welcome to **Patent Portfolio Manager**, a local-first desktop workbench for managing biotech patent families, national/regional phase filings, legal deadlines, document archives, outside-counsel fees (in USD), and verified backups on macOS.

> **Fictional Examples Only:** Every company, inventor, attorney, docket reference, and file path in this guide (such as **Sample BioLabs Inc.** and family **BIO-001**) is strictly fictional.

---

## Table of Contents
1. [First Setup & Storage Layout](#1-first-setup--storage-layout)
2. [Law Firms, Attorneys, Inventors & Owners](#2-law-firms-attorneys-inventors--owners)
3. [Verifying Statutory Deadline Rules & Deadlines](#3-verifying-statutory-deadline-rules--deadlines)
4. [Importing an Existing Patent Family Folder](#4-importing-an-existing-patent-family-folder)
5. [Reviewing Local AI Drafts (Optional LM Studio)](#5-reviewing-local-ai-drafts-optional-lm-studio)
6. [Backups, Secondary Copies & Test Restores](#6-backups-secondary-copies--test-restores)

---

## 1. First Setup & Storage Layout

Patent Portfolio Manager keeps your structured SQLite database fast and safe on your Mac's internal SSD, and stores large patent documents and backup archives in configurable Vault and Backup folders (defaulting under `~/PatentPortfolioManager/`, or on an external SSD configured via `PPM_DATA_ROOT`, `PPM_VAULT_PATH`, `PPM_BACKUP_DIR`, or the **Storage & Backups** tab):

| Component | Default Location | Purpose |
| :--- | :--- | :--- |
| **Live SQLite Database** | `~/Library/Application Support/PatentPortfolioManager/db/patents.db` | Families, applications, deadlines, law firms, financials, search index (FTS5), and extracted text |
| **App Configuration** | `~/Library/Application Support/PatentPortfolioManager/config.json` | Active storage paths, expected `database_id` / `vault_id`, local AI settings |
| **Pre-Migration Snapshots** | `~/Library/Application Support/PatentPortfolioManager/snapshots/` | Automatic SQLite snapshots created before schema upgrades |
| **Document Vault** | `~/PatentPortfolioManager/Patent_Vault/` *(or `$PPM_VAULT_PATH`; sentinel `.patent_vault.json`)* | Read/copy-stored PDFs, Word (`.docx`), Excel (`.xlsx`), and image files, verified by SHA-256 |
| **Verified Backups** | `~/PatentPortfolioManager/Patent_Backups/` *(or `$PPM_BACKUP_DIR`)* | Timestamped `Patent_Backup_YYYYMMDD_HHMMSS.zip` archives + `.sha256` sidecars |

### Launching the App
1. If your Vault and Backup folders live on an external SSD (for example `/Volumes/MyExternalSSD`), plug in that drive before uploading, importing, opening, or backing up document files.
2. Open **`~/Applications/Patent Portfolio Manager.app`** (desktop window) **or** double-click **`Launch_Patent_Portfolio_Manager.command`** (browser workbench at `http://127.0.0.1:8765`).
3. If your external SSD is unplugged:
   * Your portfolio data, deadlines, fees, and extracted text remain **online and searchable** from the internal SSD database.
   * Document uploads, folder commits, and file streaming pause cleanly in **Vault Offline** safe mode (never creating an empty fake Vault folder).
   * Once you plug the drive back in, go to **Storage & Backups** and click **Re-Check Vault Connection**.
4. Open **Storage & Backups** at any time to review the **Local-Only & Outbound Network Security Audit**: zero cloud AI, zero telemetry, zero external CDNs, and **Calendar Sync** disabled by default.

---

## 2. Law Firms, Attorneys, Inventors & Owners

Keep counsel, inventors, and ownership entities clean before linking matters, costs, or folder imports.

1. Click **Firms, Counsel & Owners** in the left sidebar.
2. Switch across the four tabs:
   * **Law Firms** → click **Add Law Firm**
     * Example: *Northbridge IP Partners*, Country `USA`, Covered Jurisdictions `USPTO,WIPO,EPO`, Default Currency `USD`, Billing Terms `Net 30`.
   * **Attorneys** → click **Add Attorney**
     * Example: *Dr. Maya Lin* at *Northbridge IP Partners* (or foreign associates such as *Kenji Sato* at *Pacific Rim Patent LLP* for JP/CN/EP).
   * **Inventors** → click **Add Inventor**
     * Example: *Dr. Elena Novak* (`elena.novak@samplebiolabs.example`), Affiliation *Sample BioLabs Inc.*
   * **Legal Entities** → click **Add Legal Entity**
     * Example: *Sample BioLabs Inc.* (Assignee / Owner, Registration `#REG-90412`).
3. Assign people and counsel inside any application:
   * Go to **Patent Portfolio → [Family] → [Application]** to attach inventors, applicants/owners (including ownership percentage splits and reassignment history), and primary/secondary attorneys.
   * Toggle **Show historical representation** on **Firms, Counsel & Owners** whenever counsel changes so past matters remain traceable without losing current counsel assignments.

---

## 3. Verifying Statutory Deadline Rules & Deadlines

All seeded statutory rules start in **`draft`** status with source citations so a qualified user checks every rule against official patent office rules before relying on it.

### Step A — Verify the Rules Table Once
1. Click **Deadlines & Rules** in the sidebar.
2. Scroll to the **Deadline Rules** table (`draft` badges indicate unverified rules).
3. For each rule you use:
   * Check **Trigger Event**, **Period** (e.g., `12 months` from Filing, `30 months` from Priority Date, `3 months` + extension from Office Action Mail Date), and **Legal Basis**.
   * Click **Source Link** (opens the official patent office manual/statute in your system browser).
   * Click **Verify** → update citation or notes if needed → click **Confirm Traceable Source & Verify Rule**.
4. If patent law or office rules change later, click **Supersede** on an existing rule instead of editing historical dates in place — previously verified deadlines preserve their historical rule snapshot (`RuleSnapshot`) untouched.

### Step B — Generate & Verify Application Deadlines
1. Open **Patent Portfolio → [Family] → [Application]**.
2. Click **Generate New Provisional Deadlines** to compute candidate dates from your filing/priority/prosecution events.
3. Review every provisional deadline carefully and click **Verify Deadline** once confirmed. Verified deadlines are protected by SQLite database triggers against silent edits or deletion (manual corrections require an explicit reason logged to the audit changelog).
4. *(Optional)* To push sanitized reminder events (no document titles, inventor names, or attorney/fee details by default) to Google Calendar, open **Calendar Sync**, review redacted vs. disclosed fields, authorize via OAuth 2.0, tick verified deadlines, and sync manually.

---

## 4. Importing an Existing Patent Family Folder

Use the built-in Folder Importer to archive legacy patent folders (`.pdf` files including saved emails, Word `.docx` drafts, Excel `.xlsx` cost sheets, and `.png` / `.jpg` images or screenshots) without moving or altering your original folders.

### Expected Folder Structure
Create or select **one folder per patent family**. Every folder at any depth that contains files gets its own mapping row:

```text
/Users/example/PatentFolders/BIO-001/
├── 0_strategy notes/                               <- Whole family
├── 1_draft versions/                               <- Whole family (.pdf / .docx)
├── 2_images/                                       <- Whole family (.png / .jpg)
├── 3_Singapore patent prior to PCT/                <- First filing (IPOS; confirm type)
├── 4_PCT application/                              <- Main PCT application (WIPO)
├── 5_PCT publication/                              <- Same application as 4_PCT application
├── 5.1_PCT submission at receiving office/         <- Same application as 4_PCT application
├── 6_National phase after PCT/                     <- Loose files link to Whole family
│   ├── cost estimates.pdf
│   ├── cost estimates.xlsx                         <- Stored unchanged + sheet text indexed
│   ├── screenshot.png                              <- Stored + local Vision OCR indexed
│   ├── EPO/                                        <- New EPO national-phase application
│   │   └── Billing/                                <- Inherits EPO via "Same application as"
│   ├── USPTO/                                      <- New USPTO national-phase application
│   ├── Chinese IPO/                                <- New CNIPA national-phase application
│   ├── Indian IPO/                                 <- New IPIN national-phase application
│   ├── International Preliminary Report on Patentability/ <- Same application as 4_PCT application
│   └── Company name change request/                <- Whole family
└── 7_Deed of assignment/                           <- Whole family
```

### Step-by-Step Import Workflow
1. **Create the Patent Family first** (if not already present):
   * Go to **Patent Portfolio → New Patent Family** (e.g., Internal Ref `BIO-001`, Title *Thermostable Protease Variants*).
   * Optionally add already-known applications (such as an existing filing with its application number).
2. **Open the Folder Importer**:
   * Go to **Documents & Search** and click **Import Family Folder**.
3. **Select Family & Folder (Read-Only Preview)**:
   * Choose Target Patent Family (e.g., `BIO-001`).
   * Click **Choose Folder...** (or paste the folder path) and select the family's root folder.
   * Click **Preview Scan**. **Nothing is copied or written to the database or Vault during preview.**
4. **Configure "Folder → Application" Mapping (At Any Nesting Depth)**:
   * Every folder containing files has its own indented mapping row, defaulting to smart heuristics or its nearest mapped parent:
     * **Whole family (`BIO-001`)**: auto-guessed for folders about strategy, drafts, images/figures, deeds/assignments, name changes, correspondence, and loose files inside container folders like *National phase after PCT*.
     * **Create new application from folder**: lets you set **Jurisdiction** and **Application Type** (leaving **Application Number** and **Filing/Priority Dates** blank for you to enter after verifying official receipts). Folders containing *"prior to PCT"*, *"priority"*, *"first filing"*, or *"provisional"* are never guessed as PCT and require you to explicitly confirm their application type (**Provisional** vs. **Direct Non-Provisional**) because it drives the 12-month priority deadline.
     * **Map to existing application**: links the folder's files to an existing application in this family.
     * **Same application as another folder...**: groups secondary folders (such as *5_PCT publication*, *5.1_PCT submission at receiving office*, *International Preliminary Report on Patentability*, or nested *EPO/Billing/*) onto the same single application created/selected for another folder in the same import.
     * **Exclude this folder**: skips the entire folder and unticks its files cleanly.
   * Top-level files in the family root default to **Whole family (`BIO-001`)**.
5. **Review & Edit Every File Row**:
   * Check the six preview columns:
     * **Include**: all readable new `.pdf`, `.docx`, `.xlsx`, `.png`, and `.jpg`/`.jpeg` files are ticked; exact SHA-256 **duplicates** are unticked by default and labeled clearly as **`Duplicate (in this import)`** or **`Duplicate (in Vault)`**; **unsupported** files (such as `.pptx`, `.txt`, corrupt files) are shown unticked; hidden/system files (`.DS_Store`, `~$*.docx`, `.*`) are omitted automatically.
     * **File Name**: shows filename, relative path inside the family folder, extension badge (`PDF` / `DOCX` / `XLSX` / `PNG` / `JPG`), and duplicate notices.
     * **Document Type**: auto-guessed from filename keywords first, then enclosing folder names (editable dropdown: `Invoice`, `Quotation`, `Office Action`, `Receipt`, `Email`, `Draft`, `Assignment`, `Sequence Listing`, `Prior Art`, `Filing`, `Correspondence`, `Other`).
     * **Links To**: defaults from top-level (`Whole family`) or the folder's mapping (including `Same as ...`), overridable per file to any application or family.
     * **Document Date**: guessed from the filename first (e.g., `2026-03-01` or `20260301`), otherwise PDF metadata creation/mod date or Word/Excel `core.xml` date, otherwise left **blank** for you to enter or leave empty.
     * **Status**: `new`, `Duplicate (in this import)`, `Duplicate (in Vault)`, `unsupported`, or `excluded folder`.
6. **Customize Document-Type Keywords (Optional)**:
   * Click **Edit Type Keywords** directly inside the preview modal (or go to **Storage & Backups → Document Type Auto-Guess Keywords**, or **Documents & Search → Type Keywords**).
   * Add, edit, or reorder comma-separated keywords per document type (supports English and non-English terms such as `rechnung`, `hóa đơn`, `báo giá`, `审查意见`), save, and re-run preview if desired.
7. **Confirm & Import**:
   * Click **Confirm & Import**. The backend strictly follows this safe sequence:
     1. **Creates & SHA-256 verifies a full backup archive first** (`Patent_Backup_YYYYMMDD_HHMMSS.zip`). If the backup cannot be written or verified, the import aborts with zero changes.
     2. Creates one application per confirmed new-application root folder (multiple folders linked via *Same application as* share that single application record; numbers & dates remain blank).
     3. **Copies** (never moves or modifies) each ticked file into your configured **Document Vault** (e.g., `~/PatentPortfolioManager/Patent_Vault/` or `/Volumes/<YourDrive>/Patent_Vault/`), records its **`original_source_path`**, indexes text (running local Apple Vision OCR automatically on scanned PDFs and `.png`/`.jpg` screenshots, and extracting sheets/cells from `.xlsx` workbooks and text/tables from `.docx` drafts), and logs the batch to `audit_log`.
     4. **Never automatically creates invoices, quotations, or deadlines.**
8. **Review the Import Report & Finish Up**:
   * Inspect imported PDF / `.docx` / `.xlsx` / image counts, OCR count, skipped duplicates/excluded/unsupported counts, and the pre-import backup path.
   * For any newly created application shown in the amber notice, click **Fill in Dates →** to open that application and enter the official application number and filing/priority dates.
9. **Working with Word (`.docx`), Excel (`.xlsx`), and Images (`.png` / `.jpg`)**:
   * Every file is stored **byte-for-byte unchanged** in the Vault and indexed in SQLite FTS5 where practical.
   * Select any `.docx` or `.xlsx` in **Documents & Search** to read its extracted text/sheets, verify its SHA-256, click **Download**, or click **Open in Word** / **Open in Excel**. Images display inline right inside **Documents & Search** along with extracted local Vision OCR text.

---

## 5. Reviewing Local AI Drafts (Optional LM Studio)

Extracting fees/quotations or deadlines from imported correspondence remains an **explicit, optional, review-first step** using strictly local **LM Studio** on `127.0.0.1` (no data ever leaves your Mac).

1. Start **LM Studio** on your Mac, load a local instruction model, and turn on its Local Server on `http://127.0.0.1:1234/v1`.
2. In **Patent Portfolio Manager**, open **AI Analysis & Quotes → Settings** (if needed) to confirm the loopback URL (`http://127.0.0.1:1234/v1`) and enable Local AI calls.
3. Choose an input:
   * From **Documents & Search**, select an imported PDF or `.docx` (note: Sequence Listings marked `Exclude from AI Index` are blocked from AI) and click **Analyze with Local AI**, OR
   * Open **AI Analysis & Quotes → Extract Quotation (PDF / Email)** to analyze a quotation PDF or paste/`.eml`-import a counsel email (if an `.eml` has `.pdf` attachments, a notice lists them so you can upload and run PDF extraction separately).
4. Review warnings & coverage:
   * Long documents show a truncation notice (`analyzed first N of M characters (pages X–Y)`).
   * Unparseable model replies mark the run `extraction_failed` rather than silently showing empty results.
   * AI deadline drafts without a parseable date leave **Due Date blank** and require you to enter a valid date manually before saving.
5. Inspect quotes, line items, currency, and citations under **Provisional AI Drafts**, edit any field needed, and either **Save as Provisional Deadline** / **Verify & Commit Quotation to Ledger**, or click **Reject Draft**. All committed deadlines still require explicit verification on **Deadlines & Rules**.

---

## 6. Backups, Secondary Copies & Test Restores

1. Open **Storage & Backups**.
2. Review the **Single Physical Drive Backup Notice**: storing backups in your local backup folder or on the same physical external SSD as your Vault protects against accidental edits, deletions, and DB corruption, though keeping Vault and Backups on the same physical drive does not protect against hardware failure of that drive. Configure `PPM_BACKUP_DIR` (or change it in **Storage & Backups**) to use a separate volume, or connect an optional second USB/Thunderbolt drive whenever convenient to make an off-drive copy.
3. To create a manual backup at any time:
   * Keep **Include Document Vault files** checked (unless the Vault is offline and you only need a quick DB backup).
   * *(Optional)* Enter a **Secondary Off-Drive Copy Folder** path (e.g., `/Volumes/SecondBackupSSD/Patent_Copies`).
   * Click **Create SHA-256 Verified Backup**. Every file inside the zip and the archive `.sha256` sidecar are verified before success is reported.
4. To test recoverability without touching your live database or Vault:
   * Pick any entry in **Backup History** and click **Test Isolated Restore**.
   * Confirm **Live DB Untouched: YES**, **Restored SQLite Integrity: ok**, and **FK Errors: 0**.
5. For full disaster-recovery commands (replacing a damaged live DB or Vault from a verified backup), follow [`docs/RECOVERY_PROCEDURE.md`](RECOVERY_PROCEDURE.md).
