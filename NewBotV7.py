r"""
WhatsApp Bot: Send Latest Saved Dashboard Images (Downloads) to Groups
ATTACH-FREE version (clipboard paste) - avoids WhatsApp Web attach button selector issues.

Install:
  python -m pip install selenium webdriver-manager pillow pywin32

Run:
  python .\NewBotV7.py
"""

from __future__ import annotations

import os
import time
import glob
import json
import logging
import traceback
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException, WebDriverException

from webdriver_manager.chrome import ChromeDriverManager

from PIL import Image
import win32clipboard


# -----------------------------
# CONFIG (edit these)
# -----------------------------
DOWNLOAD_DIR = r"C:\Users\osanda\Downloads"
WATCH_FOLDER = DOWNLOAD_DIR

FILE_PREFIXES = [
    "ShipCP2_",
    "ST3_TBM_SHIFT_",
    "ST3_Curing_",
]

GROUPS = [
    "MeeeeeOsanda",
]

SCHEDULE_MINUTE = 42 

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
STATE_FILE = os.path.join(os.path.dirname(__file__), "bot_state.json")
WHATSAPP_URL = "https://web.whatsapp.com/"

GLOBAL_WAIT_SECONDS = 180
SHORT_WAIT_SECONDS = 12


# -----------------------------
# LOGGING
# -----------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
log = logging.getLogger("WhatsAppBot")


# -----------------------------
# HELPERS
# -----------------------------
def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def xpath_literal(s: str) -> str:
    if "'" not in s:
        return f"'{s}'"
    if '"' not in s:
        return f'"{s}"'
    parts = s.split("'")
    return "concat(" + ", \"'\", ".join([f"'{p}'" for p in parts]) + ")"


def list_matching_files(folder: str, prefix: str) -> list[str]:
    results: list[str] = []
    for ext in IMAGE_EXTS:
        results.extend(glob.glob(os.path.join(folder, f"{prefix}*{ext}")))
        results.extend(glob.glob(os.path.join(folder, f"{prefix}*{ext.upper()}")))
    return list(dict.fromkeys(results))


def latest_file(files: list[str]) -> str | None:
    if not files:
        return None
    return sorted(files, key=lambda p: os.path.getmtime(p), reverse=True)[0]


def file_mtime(path: str) -> float:
    return os.path.getmtime(path)


def pretty_file_time(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def safe_sleep(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        time.sleep(min(0.2, end - time.time()))


def copy_image_to_clipboard_windows(image_path: str) -> None:
    """
    Copies an image to Windows clipboard as DIB (CF_DIB).
    WhatsApp Web paste expects image data in clipboard.
    """
    img = Image.open(image_path)

    # Convert to RGB (required for DIB)
    if img.mode != "RGB":
        img = img.convert("RGB")

    from io import BytesIO
    output = BytesIO()
    img.save(output, "BMP")
    data = output.getvalue()[14:]  # strip BMP header, keep DIB

    output.close()

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
    finally:
        win32clipboard.CloseClipboard()


# -----------------------------
# STATE
# -----------------------------
@dataclass
class BotState:
    last_sent: dict

    @staticmethod
    def load(path: str) -> "BotState":
        if not os.path.exists(path):
            return BotState(last_sent={})
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return BotState(last_sent=data.get("last_sent", {}) or {})
        except Exception:
            log.warning("State file could not be read; starting fresh.")
            return BotState(last_sent={})

    def save(self, path: str) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)


# -----------------------------
# BOT
# -----------------------------
class WhatsAppBot:
    def __init__(self):
        self.watch_folder = WATCH_FOLDER
        self.prefixes = FILE_PREFIXES
        self.groups = GROUPS
        self.schedule_minute = SCHEDULE_MINUTE
        self.state_file = STATE_FILE
        self.state = BotState.load(self.state_file)

        self.driver: webdriver.Chrome | None = None

        log.info(f"Download directory: {DOWNLOAD_DIR}")

    def setup_driver(self) -> None:
        log.info("Setting up Chrome...")

        chrome_options = ChromeOptions()
        chrome_options.add_argument("--start-maximized")
        chrome_options.add_argument("--disable-notifications")

        # Persist session
        profile_dir = os.path.join(os.path.dirname(__file__), "chrome_profile")
        chrome_options.add_argument(f"--user-data-dir={profile_dir}")

        service = ChromeService(ChromeDriverManager().install())
        self.driver = webdriver.Chrome(service=service, options=chrome_options)
        self.driver.get(WHATSAPP_URL)

        print("\n" + "=" * 70)
        print("IMPORTANT: If you see a QR code, scan it with your phone now!")
        print("WhatsApp → Settings → Linked Devices → Link a Device")
        print("=" * 70 + "\n")

        self.wait_for_ready()

    def wait_for_ready(self) -> None:
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)
        wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='side'] | //div[@id='pane-side']")))
        log.info("WhatsApp Web loaded successfully.")

    def open_chat(self, chat_title: str) -> None:
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)

        wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='side'] | //div[@id='pane-side']")))

        # Search box
        search_el = None
        for sel in [
            (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='3']"),
            (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='4']"),
            (By.XPATH, "//div[@id='side']//div[@contenteditable='true']"),
        ]:
            try:
                search_el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(EC.presence_of_element_located(sel))
                if search_el.is_displayed():
                    break
            except Exception:
                pass

        if not search_el:
            raise RuntimeError("Could not find WhatsApp search box.")

        search_el.click()
        safe_sleep(0.1)
        search_el.send_keys(Keys.CONTROL, "a")
        search_el.send_keys(Keys.BACKSPACE)
        search_el.send_keys(chat_title)

        # Click exact title
        title_xpath = f"//span[@title={xpath_literal(chat_title)}]"
        chat_el = wait.until(EC.presence_of_element_located((By.XPATH, title_xpath)))
        self.driver.execute_script("arguments[0].click();", chat_el)

        try:
            search_el.send_keys(Keys.ESCAPE)
        except Exception:
            pass

    def find_message_box(self):
        """
        Find the message composer box reliably.
        """
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)

        candidates = [
            (By.XPATH, "//footer//div[@role='textbox']"),
            (By.XPATH, "//div[@role='textbox' and @contenteditable='true']"),
            (By.XPATH, "//footer//p[@class]"),
            (By.XPATH, "//div[contains(@aria-label,'Type a message')]"),
        ]
        last = None
        for sel in candidates:
            try:
                el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(EC.presence_of_element_located(sel))
                if el.is_displayed():
                    return el
            except Exception as e:
                last = e
        raise RuntimeError(f"Could not find message box. Last: {last}")

    def paste_image_and_send(self, image_path: str, caption: str | None) -> None:
        assert self.driver

        # Copy image to clipboard
        copy_image_to_clipboard_windows(image_path)

        # Focus message box and paste
        box = self.find_message_box()
        box.click()
        safe_sleep(0.2)
        box.send_keys(Keys.CONTROL, "v")

        # Wait for preview to appear (give it time)
        safe_sleep(1.5)

        # Type caption in the same box (usually caption field is focused)
        if caption:
            try:
                box2 = self.find_message_box()
                box2.click()
                box2.send_keys(caption)
            except Exception:
                # Not fatal
                log.warning("Could not type caption; sending without caption.")

        # Send (Enter)
        safe_sleep(0.3)
        box3 = self.find_message_box()
        box3.send_keys(Keys.ENTER)

        safe_sleep(1.0)

    def should_send(self, group: str, prefix: str, path: str) -> bool:
        mtime = file_mtime(path)
        last = self.state.last_sent.get(group, {}).get(prefix)
        if not last:
            return True
        if last.get("path") == path and float(last.get("mtime", 0)) >= mtime:
            return False
        if float(last.get("mtime", 0)) >= mtime:
            return False
        return True

    def mark_sent(self, group: str, prefix: str, path: str) -> None:
        mtime = file_mtime(path)
        self.state.last_sent.setdefault(group, {})
        self.state.last_sent[group][prefix] = {"path": path, "mtime": mtime}
        self.state.save(self.state_file)

    def build_caption(self, prefix: str, path: str) -> str:
        ts = pretty_file_time(file_mtime(path))
        name = os.path.basename(path)
        return f"{prefix.rstrip('_')} | {name}\nUpdated: {ts}"

    def send_one(self, group: str, prefix: str, path: str) -> None:
        assert self.driver
        caption = self.build_caption(prefix, path)

        # Restart-once behavior
        for attempt in range(2):
            try:
                log.info(f"Opening chat: {group}")
                self.open_chat(group)
                self.paste_image_and_send(path, caption)
                return
            except (WebDriverException, RuntimeError) as e:
                msg = str(e).lower()
                if attempt == 0 and ("connection refused" in msg or "invalid session" in msg or "disconnected" in msg):
                    log.error("WebDriver died. Restarting Chrome and retrying once...")
                    try:
                        self.driver.quit()
                    except Exception:
                        pass
                    self.setup_driver()
                    continue
                raise

    def run_once_cycle(self, cycle_num: int) -> None:
        log.info(f"========== CYCLE #{cycle_num} ({now_str()}) ==========")

        for group in self.groups:
            log.info(f"----- Group cycle: {group} -----")
            for prefix in self.prefixes:
                label = prefix.rstrip("_")
                try:
                    files = list_matching_files(self.watch_folder, prefix)
                    latest = latest_file(files)
                    if not latest:
                        log.info(f"No files found for prefix '{label}'")
                        continue

                    mt = file_mtime(latest)
                    log.info(f"Latest for '{label}': {os.path.basename(latest)} ({pretty_file_time(mt)})")

                    if not self.should_send(group, prefix, latest):
                        log.info(f"Skip (already sent): '{label}' to '{group}'")
                        continue

                    self.send_one(group, prefix, latest)
                    self.mark_sent(group, prefix, latest)
                    log.info(f"✅ Sent '{label}' to '{group}'")

                except Exception as e:
                    log.error(f"Failed sending '{label}' to '{group}': {e}")
                    log.error(traceback.format_exc())

        log.info(f"✅ Cycle #{cycle_num} completed.")

    def next_run_time(self) -> datetime:
        now = datetime.now()
        target = now.replace(minute=self.schedule_minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(hours=1)
        return target

    def run_forever(self) -> None:
        print("\n" + "=" * 70)
        print("WhatsApp Bot: Send Latest Saved Dashboard Images (Downloads) to Groups")
        print("=" * 70)
        print(f"Schedule: every hour at :{self.schedule_minute:02d}")
        print(f"Watching folder: {self.watch_folder}")
        print(f"File prefixes: {self.prefixes}")
        print(f"Groups: {self.groups}")
        print("=" * 70)

        self.setup_driver()

        cycle = 0
        while True:
            cycle += 1
            nr = self.next_run_time()
            log.info(f"Next run (at :{self.schedule_minute:02d}): {nr.strftime('%Y-%m-%d %H:%M:%S')}")
            safe_sleep(max(0.0, (nr - datetime.now()).total_seconds()))
            self.run_once_cycle(cycle)


def main() -> int:
    bot = WhatsAppBot()
    try:
        bot.run_forever()
    except KeyboardInterrupt:
        log.info("Stopped by user (CTRL+C).")
        return 0
    except Exception as e:
        log.error(f"Fatal error: {e}")
        log.error(traceback.format_exc())
        return 1
    finally:
        try:
            if bot.driver:
                bot.driver.quit()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())