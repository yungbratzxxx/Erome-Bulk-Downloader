**EroMe Bulk Downloader**

A small Python CLI tool to bulk-download albums and collections from EroMe (https://www.erome.com). The downloader supports cookie-based authentication, resumes partially completed downloads by detecting existing files, and displays a Rich-powered progress UI (overall collection + per-album bars).

**Features**
- Download a single album (`/a/..`) or an entire collection (`/c/..`).
- Cookie-based authentication via `--cookie` and `--cookies-file` (Netscape/JSON/simple name=value lines).
- Resumable downloads: when re-running the same collection, already-downloaded albums (and files) are skipped.
- Terminal progress UI using `rich` showing overall collection progress and per-album bars.
- Skip existing files with `--skip-existing` to avoid re-downloading.

**Files**
- Main script: [erome_downloader.py](erome_downloader.py)
- Requirements: [requirements.txt](requirements.txt)

**Requirements**
- Python 3.8+ recommended (3.11 used during development)
- Install dependencies:

```bash
pip install -r requirements.txt
```

**Quick usage**

Download a single album:

```bash
python erome_downloader.py https://www.erome.com/a/CHOFX8RY --cookie 'NAME=VALUE'
```

Download a collection (interactive URL or positional):

```bash
python erome_downloader.py https://www.erome.com/c/NNnKA072Ad --cookie 'NAME=VALUE'
```

Common options
- `--output-dir` : destination folder (default `downloads`)
- `--cookie` / `--cookies` : pass cookie strings (`NAME=VALUE; NAME2=VALUE2`) and can be repeated
- `--cookies-file` : path to a cookies file (Netscape or JSON or NAME=VALUE lines)
- `--skip-existing` : skip files that already exist on disk
- `--delay` : delay in seconds between downloads (default `0.3`)

Examples
- Download a collection and save into the default `downloads/` directory:

```bash
python erome_downloader.py https://www.erome.com/c/NNnKA072Ad --cookie 'erome_session=....'
```

- If the process is interrupted, re-run the same command; the script will:
  - detect albums whose album folder already contains the expected number of files and skip those albums entirely
  - for albums partially downloaded, resume by skipping already-present files and downloading missing ones

How resume/skip detection works
- For each album the script fetches the album page to enumerate media filenames.
- It then creates a folder named `{index:02d}-{album_id}` under the collection output dir.
- Files already present in that folder are considered downloaded. When `--skip-existing` is used, those files are skipped and the album progress bar is advanced accordingly.
- If filenames on disk match the remote filenames, resume is reliable. If remote filenames change or are generated dynamically, the script may re-download.

Progress UI
- The script uses `rich` to render an overall collection progress bar and a per-album progress bar (similar to the screenshot in project notes). Run one downloader instance per terminal to avoid interleaved terminal output.

Running parallel downloads
- You can run multiple instances of the script in separate terminals to download multiple collections simultaneously. Make sure they use different output directories or different collection URLs to avoid overlapping writes.

Security and cookies
- The script uses the provided cookies to access pages that require authentication. Keep your cookies safe and avoid sharing them.
- Use `--cookies-file` for convenience, or supply `--cookie 'name=value'` pairs on the command line. Note that putting secrets on the command line may be visible in process lists on some systems.

Troubleshooting
- If the script reports "No albums found in collection page" — ensure:
  - your cookies are valid and not expired
  - you can access the collection page in a browser with the same cookies
- If media files are missing after resume, check that the remote filenames match the local ones.
- If progress display appears corrupted when running multiple instances, run each instance in its own terminal.

Development notes
- Primary downloader: [erome_downloader.py](erome_downloader.py)
  - Key functions: `extract_album_urls()`, `extract_image_urls()`, `download_album()`, `download_collection()`
- Requirements: [requirements.txt](requirements.txt)

License
- No license specified — treat this as a personal utility unless you add a license.

Contributing
- Open an issue or send a PR if you add features (parallel album downloads, better resume heuristics, persistent DB of download state).

Contact
- No maintainer listed. Use the project folder locally and modify scripts as needed.
