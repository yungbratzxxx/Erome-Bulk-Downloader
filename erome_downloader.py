import argparse
import os
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from rich.console import Console
from rich.progress import Progress, BarColumn, TextColumn, TimeElapsedColumn, TimeRemainingColumn

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
CHUNK_SIZE = 16 * 1024


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Download EroMe albums and collections in bulk.'
    )
    parser.add_argument('url', nargs='?', help='Album URL (https://www.erome.com/a/...) or collection URL (https://www.erome.com/c/...)')
    parser.add_argument('-o', '--output-dir', default='downloads', help='Directory to save downloaded images')
    parser.add_argument('--cookies-file', help='Path to a cookies file (Netscape or name=value lines or JSON)')
    parser.add_argument('--cookie', '--cookies', dest='cookie', action='append', default=[], help='Cookie string in NAME=VALUE or NAME=VALUE; NAME2=VALUE2 format. Can be repeated.')
    parser.add_argument('--skip-existing', action='store_true', help='Skip files that already exist')
    parser.add_argument('--delay', type=float, default=0.3, help='Delay between downloads in seconds')
    parser.add_argument('--user-agent', default=USER_AGENT, help='Custom User-Agent header')
    return parser.parse_args()


def create_session(args: argparse.Namespace) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        'User-Agent': args.user_agent,
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': 'https://www.erome.com/',
    })

    if args.cookies_file:
        load_cookies_file(session, args.cookies_file)
    if args.cookie:
        for cookie_string in args.cookie:
            for name, value in parse_cookie_string(cookie_string):
                session.cookies.set(name, value, domain='www.erome.com', path='/')
    return session


def parse_cookie_string(cookie_string: str) -> list[tuple[str, str]]:
    raw_parts = [part.strip() for part in cookie_string.split(';') if part.strip()]
    cookies = []
    for part in raw_parts:
        if '=' not in part:
            raise ValueError(f'Invalid cookie string part: {part}')
        name, value = part.split('=', 1)
        cookies.append((name.strip(), value.strip()))
    if not cookies:
        raise ValueError(f'Invalid cookie string: {cookie_string}')
    return cookies


def load_cookies_file(session: requests.Session, path: str) -> None:
    path_obj = Path(path)
    if not path_obj.exists():
        raise FileNotFoundError(path)

    text = path_obj.read_text(encoding='utf-8', errors='ignore')
    stripped = text.lstrip()
    if stripped.startswith('{'):
        import json

        data = json.loads(text)
        for name, value in data.items():
            session.cookies.set(name, str(value), domain='www.erome.com', path='/')
        return

    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith('#')]
    if lines and lines[0].startswith('# Netscape'):  # Netscape cookie file
        import http.cookiejar as cookiejar

        jar = cookiejar.MozillaCookieJar()
        jar.load(path, ignore_discard=True, ignore_expires=True)
        for cookie in jar:
            session.cookies.set(cookie.name, cookie.value, domain=cookie.domain or 'www.erome.com', path=cookie.path or '/')
        return

    cookies = {}
    for line in lines:
        if '\t' in line:
            parts = line.split('\t')
            if len(parts) >= 7:
                name = parts[5].strip()
                value = parts[6].strip()
                cookies[name] = value
                continue
        if '=' in line:
            name, value = line.split('=', 1)
            cookies[name.strip()] = value.strip()
    if not cookies:
        raise ValueError(f'No cookies parsed from file: {path}')
    for name, value in cookies.items():
        session.cookies.set(name, value, domain='www.erome.com', path='/')


def fetch_url(session: requests.Session, url: str, raise_for_status: bool = True) -> str:
    response = session.get(url, timeout=30)
    if raise_for_status:
        response.raise_for_status()
    response.encoding = response.apparent_encoding or 'utf-8'
    return response.text


def render_progress_bar(current: int, total: int, width: int = 30) -> str:
    if total <= 0:
        return '[' + '.' * width + ']'
    current = max(0, min(current, total))
    filled = int(width * current / total)
    return '[' + '#' * filled + '.' * (width - filled) + ']'


def extract_image_urls(html: str, album_id: str | None = None) -> list[str]:
    urls = []
    soup = BeautifulSoup(html, 'html.parser')
    container = None
    if album_id:
        container = soup.find(id=f'album_{album_id}')
    if container is None:
        container = soup

    section_html = str(container)
    pattern = re.compile(
        r'https?://(?:s\d+\.erome\.com|img\d+\.erome\.com|avatar\.erome\.com|www\.erome\.com|v\d+\.erome\.com)/[^"\'<>\s]+\.(?:jpe?g|png|gif|mp4|webm)(?:\?[^"\'<>\s]*)?',
        re.IGNORECASE,
    )
    for match in pattern.findall(section_html):
        url = match.split('"')[0].split("'")[0]
        url = normalize_erome_media_url(url)
        if is_valid_media_url(url):
            urls.append(url)

    for tag in container.find_all(['img', 'video', 'source', 'a']):
        if tag.name == 'img':
            attrs = ['data-src', 'data-original', 'src', 'data-lazy', 'data-lazy-src']
        elif tag.name == 'video':
            attrs = ['src', 'poster']
        elif tag.name == 'source':
            attrs = ['src']
        else:
            attrs = ['href']

        for attr in attrs:
            candidate = tag.get(attr)
            if not candidate:
                continue
            if candidate.startswith('//'):
                candidate = 'https:' + candidate
            if candidate.startswith('/'):
                candidate = requests.compat.urljoin('https://www.erome.com', candidate)
            if not candidate.startswith('http'):
                continue
            candidate = normalize_erome_media_url(candidate)
            if is_valid_media_url(candidate):
                urls.append(candidate)

    seen = set()
    unique_urls = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            unique_urls.append(url)
    return unique_urls


def normalize_erome_media_url(url: str) -> str:
    if '/thumbs/' in url:
        url = url.replace('/thumbs/', '/')
    return url


def is_valid_media_url(url: str) -> bool:
    lower_url = url.lower()
    if 'erome.com' not in lower_url:
        return False
    if not re.search(r'\.(?:jpe?g|png|gif|mp4|webm)(?:\?.*)?$', lower_url):
        return False
    if '/img/' in lower_url and 's' not in lower_url:
        return False
    return True


def is_login_page(html: str) -> bool:
    login_markers = [
        '/user/login',
        '/login/google',
        '/login/reddit',
        '/login/twitter',
        'login with Google',
        'login with Reddit',
        'login with Twitter',
        'login with Email',
        'Please login',
        'Please sign in',
    ]
    lower_html = html.lower()
    return any(marker.lower() in lower_html for marker in login_markers)


def extract_album_urls(html: str, base_url: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    soup = BeautifulSoup(html, 'html.parser')

    def normalize_album_url(raw: str) -> str | None:
        raw = raw.strip()
        if raw.startswith('/a/'):
            return requests.compat.urljoin(base_url, raw).split('?')[0].rstrip('/')
        if re.match(r'https?://(?:www\.)?erome\.com/a/[A-Za-z0-9_\-]+', raw):
            return raw.split('?')[0].rstrip('/')
        if re.match(r'https?://erome\.com/a/[A-Za-z0-9_\-]+', raw):
            return raw.split('?')[0].rstrip('/')
        return None

    def add_candidate(raw: str) -> None:
        candidate = normalize_album_url(raw)
        if candidate and candidate not in seen:
            seen.add(candidate)
            urls.append(candidate)

    for link in soup.find_all('a', href=True):
        add_candidate(link['href'])

    for tag in soup.find_all(attrs=True):
        for attr_value in tag.attrs.values():
            if isinstance(attr_value, str):
                add_candidate(attr_value)
            elif isinstance(attr_value, (list, tuple)):
                for entry in attr_value:
                    if isinstance(entry, str):
                        add_candidate(entry)

    for raw in re.findall(r'https?://(?:www\.)?erome\.com/a/[A-Za-z0-9_\-]+', html):
        add_candidate(raw)
    for raw in re.findall(r'(?<![A-Za-z0-9_/\-])(/a/[A-Za-z0-9_\-]+)', html):
        add_candidate(raw)

    return urls


def download_file(session: requests.Session, url: str, dest_path: Path, skip_existing: bool) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if skip_existing and dest_path.exists():
        return False
    response = session.get(url, stream=True, timeout=30)
    response.raise_for_status()
    with dest_path.open('wb') as f:
        for chunk in response.iter_content(CHUNK_SIZE):
            if chunk:
                f.write(chunk)
    return True


def sanitize_folder_name(value: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', '_', value).strip(' .')


def get_album_id(url: str) -> str:
    return url.rstrip('/').split('/')[-1]


def download_album(session: requests.Session, album_url: str, output_dir: Path, args: argparse.Namespace, album_index: int | None = None, progress: Progress | None = None, overall_task_id: int | None = None, console: Console | None = None) -> None:
    album_id = get_album_id(album_url)
    folder_name = sanitize_folder_name(f'{album_index:02d}-{album_id}' if album_index is not None else album_id)
    album_dir = output_dir / folder_name
    if console is None:
        console = Console()
    console.print(f"\n[bold]Album:[/bold] {album_url}")
    console.print(f"Saving to: {album_dir}\n")
    html = fetch_url(session, album_url)
    image_urls = extract_image_urls(html, album_id=album_id)
    if not image_urls:
        raise RuntimeError('Could not find any media URLs in album page. Make sure the page is accessible and that login cookies are provided if needed.')
    total_files = len(image_urls)

    # Ensure album directory exists and detect already-downloaded files
    album_dir.mkdir(parents=True, exist_ok=True)
    existing = {p.name for p in album_dir.iterdir() if p.is_file()}

    if progress is None:
        console.print(f'Found {total_files} media file(s)')
        for index, image_url in enumerate(image_urls, start=1):
            filename = image_url.split('?')[0].split('/')[-1] or f'media-{index}.bin'
            dest_path = album_dir / filename
            if args.skip_existing and dest_path.exists():
                console.print(f'SKIP {filename} (already exists)')
            else:
                downloaded = download_file(session, image_url, dest_path, args.skip_existing)
            time.sleep(args.delay)
    else:
        album_task = progress.add_task(f"Album {album_index or album_id}", total=total_files)
        # advance progress for already existing files
        for index, image_url in enumerate(image_urls, start=1):
            filename = image_url.split('?')[0].split('/')[-1] or f'media-{index}.bin'
            dest_path = album_dir / filename
            if args.skip_existing and dest_path.exists():
                progress.update(album_task, advance=1)
            else:
                downloaded = download_file(session, image_url, dest_path, args.skip_existing)
                if downloaded:
                    progress.update(album_task, advance=1)
            time.sleep(args.delay)

        # mark overall progress as one album completed
        if overall_task_id is not None:
            progress.update(overall_task_id, advance=1)


def download_collection(session: requests.Session, collection_url: str, output_dir: Path, args: argparse.Namespace) -> None:
    console = Console()
    console.print(f"\n[bold]Collection:[/bold] {collection_url}\n")
    html = fetch_url(session, collection_url)
    if is_login_page(html):
        raise RuntimeError(
            'Collection page appears to require login. Provide valid cookies using --cookies-file or --cookie NAME=VALUE.'
        )
    album_urls = extract_album_urls(html, collection_url)
    if not album_urls:
        raise RuntimeError(
            'No albums found in collection page. Ensure your cookies are valid and that you are signed in before fetching the collection.'
        )
    total_albums = len(album_urls)
    console.print(f'Found {total_albums} album(s) in collection')
    collection_id = get_album_id(collection_url)
    collection_dir = output_dir / sanitize_folder_name(collection_id)
    collection_dir.mkdir(parents=True, exist_ok=True)

    # Use rich Progress to show overall + per-album progress
    progress = Progress(
        TextColumn('[progress.description]{task.description}'),
        BarColumn(),
        TextColumn('{task.percentage:>3.0f}%'),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
    )

    with progress:
        overall_task = progress.add_task('Overall Progress', total=total_albums)
        for index, album_url in enumerate(album_urls, start=1):
            # Check if album folder already exists and all files present
            album_id = get_album_id(album_url)
            folder_name = sanitize_folder_name(f'{index:02d}-{album_id}')
            album_dir = collection_dir / folder_name

            # fetch album page to know total files
            html_album = fetch_url(session, album_url)
            image_urls = extract_image_urls(html_album, album_id=album_id)
            total_files = len(image_urls)

            if album_dir.exists():
                existing = {p.name for p in album_dir.iterdir() if p.is_file()}
                if total_files > 0 and len(existing) >= total_files:
                    # already completed
                    progress.update(overall_task, advance=1)
                    continue

            # Download album with progress object
            download_album(session, album_url, collection_dir, args, album_index=index, progress=progress, overall_task_id=overall_task, console=console)


def prompt_for_url() -> str:
    try:
        return input('Enter EroMe album or collection URL: ').strip()
    except EOFError:
        raise ValueError('No URL provided.')


def main() -> int:
    args = parse_args()
    if not args.url:
        args.url = prompt_for_url()
    session = create_session(args)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if '/a/' in args.url:
        download_album(session, args.url, output_dir, args)
    elif '/c/' in args.url:
        download_collection(session, args.url, output_dir, args)
    else:
        raise ValueError('URL must point to an album (/a/) or collection (/c/)')

    print('\nDone.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
