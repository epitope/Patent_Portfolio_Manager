# Patent Portfolio Manager

Local-first patent portfolio management workbench built for macOS (Apple Silicon). Manage patent families, priority/PCT/national-phase lineage, jurisdiction deadline rules with source citations, inventors/owners/outside counsel history, multi-currency financial ledgers settled in USD, SHA-256 verified document vaults (PDF, `.docx`, `.xlsx`, `.png`, `.jpg`), local Apple Vision OCR, verified backups, optional local LM Studio extraction, and optional privacy-filtered Google Calendar reminders.

### Dashboard
![Dashboard](dashboard.png)

## Documentation
- **[User Guide](docs/USER_GUIDE.md)** — initial setup, law firms/attorneys, verifying statutory deadline rules, importing patent family folders, optional local AI review, and backups.
- **[Backup Verification & Recovery](docs/RECOVERY_PROCEDURE.md)** — archive verification and manual recovery instructions.

## Key Architecture & Privacy Guarantees
- **Local-only database on internal Mac SSD:** Live SQLite database uses WAL mode on `~/Library/Application Support/PatentPortfolioManager/db/patents.db` (external `/Volumes/...` database paths are rejected so WAL integrity is preserved).
- **Separated Document Vault & Backups:** Large source documents and verified `.zip` + `.sha256` backups live in configurable Vault and Backup folders (neutral defaults under `~/PatentPortfolioManager/`, or on an external SSD via environment variables or the UI).
- **Zero telemetry & zero cloud AI:** Strict loopback server (`127.0.0.1`), local Apple Vision OCR (`swiftc`-compiled helper), and optional local LM Studio on `http://127.0.0.1:1234/v1` via guarded `httpx`.
- **Google Calendar disabled by default:** Disabled with zero tokens until you explicitly supply your own Desktop OAuth Client ID and authorize consent.

---

## Requirements

- **OS:** macOS 13.0 or later (Apple Silicon recommended)
- **Python:** Python 3.12 (`>=3.12,<3.13`), plus `uv` or standard `venv` + `pip`
- **Node.js:** Node.js 20+ and `npm` (to build the React/Vite frontend bundle)
- **Apple Xcode Command Line Tools:** Provides `swiftc` to compile the local Apple Vision OCR helper (`xcode-select --install`)
- **Optional — Rust toolchain (`rustup`, `cargo`):** Needed only if building the native macOS Tauri 2 `.app` desktop wrapper
- **Optional — LM Studio:** For local-only quotation/deadline extraction on `http://127.0.0.1:1234/v1`

---

## First-Time Setup

1. **Clone the repository** and enter the project directory:
   ```zsh
   git clone <your-fork-or-repo-url> patent-portfolio-manager
   cd patent-portfolio-manager
   ```

2. **(Optional) Source the toolchain environment helper** so Python/Node/Rust caches and temporary directories stay inside `<repo>/.toolchains` (or your custom `PPM_TOOLCHAINS_DIR`):
   ```zsh
   source ./scripts/env.sh
   ```

3. **Create the Python 3.12 virtual environment and install backend dependencies:**
   ```zsh
   cd backend
   python3.12 -m venv .venv
   ./.venv/bin/pip install --upgrade pip
   ./.venv/bin/pip install -e ".[dev]"
   ```
   *(Or with `uv`: `uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"`.)*

4. **Compile the local Apple Vision OCR helper** (run from the repo root):
   ```zsh
   swiftc -O backend/app/tools/vision_ocr.swift -o backend/app/tools/vision_ocr
   ```

5. **Install frontend dependencies and build the static UI bundle:**
   ```zsh
   cd frontend
   npm ci
   npm run build
   cd ..
   ```

6. **Database & clean start:**
   - Alembic migrations (`backend/alembic`) run automatically when the server starts via `scripts/run_app.sh` or the desktop app.
   - To initialize a clean live database and seeded jurisdiction rules manually before first launch:
     ```zsh
     cd backend
     ./.venv/bin/python -c "from app.core.migrations import run_migrations; run_migrations()"
     ```
   - All seeded jurisdiction deadline rules start in `draft` status — verify each rule against its official patent office source in **Deadlines & Rules** before relying on it.

---

## Launching the App

### Option A: Browser Workbench (Local Loopback Server)
Double-click `Launch_Patent_Portfolio_Manager.command` in Finder, or run:
```zsh
./scripts/run_app.sh
```
This starts the FastAPI backend on `http://127.0.0.1:8765` and opens your default browser.

### Option B: Native macOS Desktop App (Tauri 2)
Build the lightweight `.app` wrapper (uses `CARGO_TARGET_DIR` from `scripts/env.sh`):
```zsh
./scripts/build_desktop_app.sh
```
Install into `~/Applications/Patent Portfolio Manager.app`:
```zsh
./scripts/install_desktop_app.sh
```
If an external drive holding your Vault or backend checkout is disconnected at launch, the desktop wrapper displays a safe local status screen confirming your internal-SSD database is intact and provides a **Retry Connection** button.

---

## Configuring Storage & External-Drive Paths

By default (when no `config.json` exists yet and no path overrides are set), storage resolves to neutral local directories. You can point the **Document Vault**, **Verified Backups**, or toolchains to an external SSD (for example `/Volumes/MyExternalSSD`) or custom location using environment variables or via **Storage & Backups** inside the app.

| Variable | Default Value | Purpose |
| :--- | :--- | :--- |
| `PPM_DATA_ROOT` | `~/PatentPortfolioManager` | Base directory used to derive `Patent_Vault` and `Patent_Backups` when `PPM_VAULT_PATH` / `PPM_BACKUP_DIR` are unset |
| `PPM_VAULT_PATH` | `${PPM_DATA_ROOT}/Patent_Vault` | Overrides Document Vault directory on first run |
| `PPM_BACKUP_DIR` | `${PPM_DATA_ROOT}/Patent_Backups` | Overrides Verified Backups directory on first run |
| `PPM_DB_PATH` | `~/Library/Application Support/PatentPortfolioManager/db/patents.db` | Live SQLite database path (must remain on the internal Mac SSD unless `PPM_ALLOW_EXTERNAL_DB_FOR_TESTS=1`) |
| `PPM_CONFIG_PATH` | `~/Library/Application Support/PatentPortfolioManager/config.json` | JSON configuration file storing active paths and expected database identity |
| `PPM_SNAPSHOTS_DIR` | `~/Library/Application Support/PatentPortfolioManager/snapshots` | Pre-migration SQLite snapshot folder |
| `PPM_PROJECT_ROOT` | Auto-detected from `scripts/env.sh` | Checkout root directory used by helper scripts and Tauri fallback runtime lookup |
| `PPM_BACKEND_DIR` | `~/Library/Application Support/PatentPortfolioManager/runtime/backend` or build-time checkout path | Explicit backend directory containing `.venv/bin/uvicorn` for the Tauri desktop app |
| `PPM_TOOLCHAINS_DIR` | `${PPM_PROJECT_ROOT}/.toolchains` | Directory for Python/Node/Rust caches and temporary files when sourcing `scripts/env.sh` |
| `PPM_APP_PORT` | `8765` | Localhost port for the backend server (`8765` is expected by Google Calendar OAuth redirect URI) |

### Example: Storing Vault, Backups & Caches on an External SSD
Add to your shell startup file (`~/.zshrc`) or launch environment before first run:
```zsh
export PPM_DATA_ROOT="/Volumes/MyExternalSSD"
export PPM_PROJECT_ROOT="/Volumes/MyExternalSSD/Patent_Portfolio_Manager"
```
Once `config.json` has been created, changing `PPM_VAULT_PATH` / `PPM_BACKUP_DIR` alone does not silently rewrite an existing `config.json` — use the **Storage & Backups** page in the UI to reconnect or relocate your Vault or update the Backup folder safely.

---

## Running Tests & Verification

```zsh
source ./scripts/env.sh

# Backend pytest suite
cd backend
./.venv/bin/pytest -v

# Rust Tauri wrapper tests
cargo test --manifest-path ../src-tauri/Cargo.toml

# Frontend TypeScript check + production build
cd ../frontend
npm run build
```

---

## License

Released under the [MIT License](LICENSE).
