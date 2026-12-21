"""Capture README screenshots, an animated GIF tour and a short video of the hosted UI.

Usage (from the backend folder):

    set CAPTURE_USERNAME=<account>
    set CAPTURE_PASSWORD=<password>
    python -m scripts.capture_readme_media

Options: --base-url (default https://traffic-monitor-frontend.vercel.app),
--api-url (Render URL for the /docs screenshot), --out (default ../frontend/docs/media),
--backend-out (default docs/media), --no-video, --no-gif.

Credentials are read only from CAPTURE_USERNAME / CAPTURE_PASSWORD and are never
written anywhere. Requires Python Playwright with Chromium and Pillow; MP4
conversion uses ffmpeg from PATH or the imageio-ffmpeg package if installed,
otherwise the WebM recording is kept.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VIEWPORT = {'width': 1440, 'height': 900}
MAX_PNG_BYTES = 300_000

# (slug, route, title) in tour order.
PAGES = [
    ('dashboard', '/', 'Overview dashboard'),
    ('camera-map', '/camera-map', 'Camera map'),
    ('live-cameras', '/live', 'Live cameras'),
    ('analytics', '/analytics', 'Traffic analytics'),
    ('vehicle-tracking', '/vehicles?plate=UP16OF8031', 'Vehicle tracking and trajectory'),
    ('ocr-review', '/ocr-review', 'OCR review'),
    ('evidence', '/evidence', 'Evidence search'),
    ('alerts', '/alerts', 'Alerts'),
    ('watchlist', '/watchlist', 'Watchlist'),
    ('processing', '/processing', 'Processing queue'),
    ('video-analysis', '/video', 'Video analysis'),
    ('calibration', '/calibration', 'Calibration and counting lines'),
    ('reports', '/reports', 'Reports'),
    ('camera-health', '/cameras', 'Camera health'),
    ('ai-query', '/chat', 'AI query'),
    ('audit', '/audit', 'Access audit'),
    ('retention', '/retention', 'Evidence retention'),
]
GIF_PAGES = ['dashboard', 'camera-map', 'analytics', 'vehicle-tracking', 'ocr-review',
             'evidence', 'alerts', 'watchlist', 'calibration', 'reports']
VIDEO_PAGES = ['dashboard', 'camera-map', 'analytics', 'vehicle-tracking', 'ocr-review',
               'evidence', 'alerts', 'watchlist', 'reports']
BACKEND_SUBSET = ['dashboard', 'ocr-review', 'evidence', 'camera-map', 'alerts', 'api-docs']


def find_ffmpeg() -> str | None:
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def settle(page: Page, extra_ms: int = 1500) -> None:
    """Wait for network quiet and for visible loading markers to disappear."""
    try:
        page.wait_for_load_state('networkidle', timeout=45_000)
    except Exception:
        pass
    deadline = time.time() + 30
    while time.time() < deadline:
        busy = (page.locator('[aria-busy="true"]:visible').count()
                + page.get_by_text('Loading…').locator('visible=true').count())
        if busy == 0:
            break
        page.wait_for_timeout(500)
    page.wait_for_timeout(extra_ms)


def login(page: Page, base: str, username: str, password: str) -> None:
    page.goto(base + '/', wait_until='domcontentloaded', timeout=120_000)
    page.get_by_label('Username', exact=True).wait_for(timeout=60_000)
    page.get_by_label('Username', exact=True).fill(username)
    page.get_by_label('Password', exact=True).fill(password)
    page.get_by_role('button', name='Sign in').click()
    # Render free tier may cold start: allow ~150 s for the login to complete.
    page.get_by_role('button', name='User menu').wait_for(timeout=150_000)
    settle(page)


def show_content(page: Page, slug: str) -> None:
    """Read-only clicks for pages that start empty until the user asks for something."""
    if slug == 'reports':
        page.get_by_role('button', name='Generate Report').click()
    elif slug == 'ai-query':
        page.get_by_role('button', name='Search plate UP16').click()
    else:
        return
    page.wait_for_timeout(1000)
    settle(page)


def save_png(src: Path, dest: Path) -> None:
    img = Image.open(src).convert('RGB')
    for width in (img.width, 1280, 1120):
        im = img if width == img.width else img.resize((width, round(img.height * width / img.width)), Image.LANCZOS)
        q = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        q.save(dest, optimize=True)
        if dest.stat().st_size <= MAX_PNG_BYTES:
            return
    # Still too large (photo-heavy page such as map tiles): fewer colours.
    im.quantize(colors=96, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(dest, optimize=True)


def build_gif(frames: list[Path], dest: Path, width: int = 960, ms: int = 1400) -> None:
    images = []
    for f in frames:
        im = Image.open(f).convert('RGB')
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        images.append(im.quantize(colors=128, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE))
    images[0].save(dest, save_all=True, append_images=images[1:], duration=ms, loop=0, optimize=True, disposal=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--base-url', default='https://traffic-monitor-frontend.vercel.app')
    ap.add_argument('--api-url', default='https://traffic-monitor-api-gkbj.onrender.com')
    ap.add_argument('--out', default=str(ROOT.parent / 'frontend' / 'docs' / 'media'))
    ap.add_argument('--backend-out', default=str(ROOT / 'docs' / 'media'))
    ap.add_argument('--no-video', action='store_true')
    ap.add_argument('--no-gif', action='store_true')
    args = ap.parse_args()

    username = os.environ.get('CAPTURE_USERNAME')
    password = os.environ.get('CAPTURE_PASSWORD')
    if not username or not password:
        print('Set CAPTURE_USERNAME and CAPTURE_PASSWORD.', file=sys.stderr)
        return 2

    base = args.base_url.rstrip('/')
    out = Path(args.out)
    shots = out / 'screenshots'
    shots.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix='readme-media-'))
    gif_frames: list[Path] = []
    empty_notes: list[str] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport=VIEWPORT, device_scale_factor=1, color_scheme='dark')
        page = ctx.new_page()

        # Login page first (before signing in).
        page.goto(base + '/', wait_until='domcontentloaded', timeout=120_000)
        page.get_by_label('Username', exact=True).wait_for(timeout=60_000)
        page.wait_for_timeout(800)
        page.screenshot(path=str(tmp / 'login.png'))
        save_png(tmp / 'login.png', shots / 'login.png')

        login(page, base, username, password)
        state = ctx.storage_state()

        for slug, route, title in PAGES:
            page.goto(base + route, wait_until='domcontentloaded', timeout=90_000)
            settle(page, 2500 if slug in ('camera-map', 'live-cameras') else 1500)
            show_content(page, slug)
            raw = tmp / f'{slug}.png'
            page.screenshot(path=str(raw))
            save_png(raw, shots / f'{slug}.png')
            text = page.locator('main, body').first.inner_text()[:4000].lower()
            for marker in ('no data', 'no results', 'nothing to', 'failed to', 'error', 'empty'):
                if marker in text:
                    empty_notes.append(f'{route}: page text contains "{marker}"')
                    break
            if slug in GIF_PAGES:
                gif_frames.append(raw)
                page.mouse.wheel(0, 600)
                page.wait_for_timeout(700)
                scrolled = tmp / f'{slug}-scroll.png'
                page.screenshot(path=str(scrolled))
                # Only keep the scrolled frame if the page actually scrolled.
                if page.evaluate('() => (document.scrollingElement || document.body).scrollTop') > 50 or \
                        page.evaluate('() => [...document.querySelectorAll("main, .main-content, .content")].some(e => e.scrollTop > 50)'):
                    gif_frames.append(scrolled)
            print(f'captured {route} -> screenshots/{slug}.png ({(shots / f"{slug}.png").stat().st_size // 1024} KB)')

        # Interactive API reference served by the backend itself.
        try:
            page.goto(args.api_url.rstrip('/') + '/docs', wait_until='domcontentloaded', timeout=120_000)
            page.locator('.swagger-ui .opblock').first.wait_for(timeout=60_000)
            page.wait_for_timeout(1000)
            page.screenshot(path=str(tmp / 'api-docs.png'))
            save_png(tmp / 'api-docs.png', shots / 'api-docs.png')
            print('captured API /docs -> screenshots/api-docs.png')
        except Exception as exc:  # docs may be disabled in production
            print(f'API /docs not captured: {exc.__class__.__name__}')
        ctx.close()

        if not args.no_video:
            vdir = tmp / 'video'
            vctx = browser.new_context(viewport=VIEWPORT, color_scheme='dark', storage_state=state,
                                       record_video_dir=str(vdir), record_video_size=VIEWPORT)
            vpage = vctx.new_page()
            for slug in VIDEO_PAGES:
                route = next(r for s, r, _ in PAGES if s == slug)
                vpage.goto(base + route, wait_until='domcontentloaded', timeout=90_000)
                settle(vpage, 1200)
                show_content(vpage, slug)
                vpage.mouse.move(700, 450)
                for _ in range(3):
                    vpage.mouse.wheel(0, 250)
                    vpage.wait_for_timeout(350)
                vpage.wait_for_timeout(600)
            video_path = Path(vpage.video.path())
            vctx.close()
            webm = out / 'demo-tour.webm'
            shutil.copyfile(video_path, webm)
            ffmpeg = find_ffmpeg()
            if ffmpeg:
                mp4 = out / 'demo-tour.mp4'
                subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-i', str(webm),
                                '-vf', 'scale=1280:-2,fps=24', '-c:v', 'libx264', '-preset', 'slow',
                                '-crf', '30', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', '-an', str(mp4)],
                               check=True)
                webm.unlink()
                print(f'video -> demo-tour.mp4 ({mp4.stat().st_size // 1024} KB)')
            else:
                print(f'video -> demo-tour.webm ({webm.stat().st_size // 1024} KB); ffmpeg not found for MP4')
        browser.close()

    if not args.no_gif and gif_frames:
        gif = out / 'demo-tour.gif'
        build_gif(gif_frames, gif)
        print(f'gif -> demo-tour.gif ({gif.stat().st_size // 1024} KB, {len(gif_frames)} frames)')

    # Video thumbnail for README links.
    if (shots / 'dashboard.png').exists():
        thumb = Image.open(tmp / 'dashboard.png').convert('RGB').resize((960, 600), Image.LANCZOS)
        thumb.save(out / 'video-thumbnail.jpg', quality=82, optimize=True)

    bout = Path(args.backend_out)
    (bout / 'screenshots').mkdir(parents=True, exist_ok=True)
    for slug in BACKEND_SUBSET:
        src = shots / f'{slug}.png'
        if src.exists():
            shutil.copyfile(src, bout / 'screenshots' / f'{slug}.png')
    for name in ('demo-tour.gif', 'video-thumbnail.jpg'):
        if (out / name).exists():
            shutil.copyfile(out / name, bout / name)

    shutil.rmtree(tmp, ignore_errors=True)
    if empty_notes:
        print('Pages to check by eye:')
        for n in empty_notes:
            print('  ' + n)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
