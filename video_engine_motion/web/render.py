"""v4: render frame demi frame dengan Chrome (Playwright) -> ffmpeg. Teknik yang sama dengan Remotion/HyperFrames (HTML + timeline per frame)."""
import asyncio, subprocess, os, sys, time
from playwright.async_api import async_playwright

async def _open(web_dir, pw):
    b = await pw.chromium.launch(args=['--disable-gpu', '--font-render-hinting=none'])
    pg = await b.new_page(viewport={'width': 1080, 'height': 1920})
    msgs = []
    pg.on('console', lambda m: msgs.append(m.text)); pg.on('pageerror', lambda e: msgs.append('ERROR ' + str(e)))
    await pg.goto(__import__('pathlib').Path(os.path.abspath(web_dir), 'renderer.html').as_uri())
    await pg.evaluate('window.ready()')
    return b, pg, msgs

async def _preview(web_dir, times, out_png):
    import cv2, numpy as np
    async with async_playwright() as pw:
        b, pg, msgs = await _open(web_dir, pw); tiles = []
        for t in times:
            await pg.evaluate(f'window.frame({t})'); png = await pg.screenshot(type='png')
            im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR); tiles.append(cv2.resize(im, (360, 640), interpolation=cv2.INTER_AREA))
        await b.close()
    cv2.imwrite(out_png, np.hstack(tiles)); [print(m) for m in msgs if 'ERROR' in m]

async def _video(web_dir, total, fps, out_mp4, crf):
    """Tahap 1: Chrome menyimpan frame JPG (cepat, tanpa rebutan CPU). Tahap 2: ffmpeg meng-encode."""
    import glob
    n = int(total * fps); fd = os.path.join(web_dir, 'frames'); os.makedirs(fd, exist_ok=True)
    done = len(glob.glob(fd + '/f*.jpg')); t0 = time.time()
    async with async_playwright() as pw:
        b, pg, msgs = await _open(web_dir, pw)
        for f in range(max(0, done - 1), n):       # lanjut bila proses sebelumnya terputus
            await pg.evaluate(f'window.frame({f / fps})')
            open(f'{fd}/f{f:05d}.jpg', 'wb').write(await pg.screenshot(type='jpeg', quality=97))
            if f % 100 == 0: print('frame', f, '/', n, f'({time.time() - t0:.0f}s)', flush=True)
        await b.close()
    [print(m) for m in msgs if 'ERROR' in m]
    print('encode...', flush=True)
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(fps), '-i', fd + '/f%05d.jpg', '-c:v', 'libx264', '-preset', os.environ.get('V3_PRESET', 'veryfast'),
                    '-crf', str(crf), '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-level', '4.2', '-movflags', '+faststart', '-an', out_mp4], check=True)
    print('video ok')

def preview(web_dir, times, out_png): asyncio.run(_preview(web_dir, times, out_png))
def video(web_dir, total, fps, out_mp4, crf=18): asyncio.run(_video(web_dir, total, fps, out_mp4, crf))
