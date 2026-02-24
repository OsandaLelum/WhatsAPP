from __future__ import annotations

import os
import time
import glob
import json
import logging
import traceback
import tempfile
import shutil
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    TimeoutException,
    StaleElementReferenceException,
    WebDriverException,
    SessionNotCreatedException,
)

from webdriver_manager.chrome import ChromeDriverManager

from PIL import Image
import win32clipboard


# -----------------------------
# CONFIG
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

SCHEDULE_MINUTE = 35 # every hour at :46 (change as needed)

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
STATE_FILE = os.path.join(os.path.dirname(__file__), "bot_state.json")
WHATSAPP_URL = "https://web.whatsapp.com/"

GLOBAL_WAIT_SECONDS = 180
SHORT_WAIT_SECONDS = 12

# Reduce crash likelihood: small delays between heavy actions
DELAY_AFTER_OPEN_CHAT = 0.6
DELAY_AFTER_PASTE = 1.2
DELAY_BETWEEN_SENDS = 2.0

# If True, tries persistent login profile first. If it crashes, falls back to temp profile.
USE_PERSISTENT_PROFILE = True


# -----------------------------
# LOGGING
# -----------------------------
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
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
    """Copy image to clipboard as CF_DIB for Ctrl+V paste into WhatsApp Web."""
    img = Image.open(image_path)
    if img.mode != "RGB":
        img = img.convert("RGB")

    from io import BytesIO

    output = BytesIO()
    img.save(output, "BMP")
    data = output.getvalue()[14:]  # DIB
    output.close()

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
    finally:
        win32clipboard.CloseClipboard()


def safe_rmtree(path: str) -> None:
    try:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def looks_like_driver_crash(err: Exception) -> bool:
    s = str(err).lower()
    crash_markers = [
        "connection refused",
        "connection aborted",
        "connectionreseterror",
        "forcibly closed",
        "invalid session",
        "disconnected",
        "max retries exceeded with url: /session",
        "devtoolsactiveport",
        "chrome failed to start",
    ]
    return any(m in s for m in crash_markers)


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
        self._temp_profile_dir: str | None = None

        log.info(f"Download directory: {DOWNLOAD_DIR}")

    # -------- Driver startup --------
    def _build_chrome_options(self, profile_dir: str, headless: bool = False) -> ChromeOptions:
        opts = ChromeOptions()

        # Stability flags
        opts.add_argument("--disable-notifications")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-gpu")
        opts.add_argument("--disable-features=Translate,BackForwardCache,AcceptCHFrame")
        opts.add_argument("--remote-allow-origins=*")

        # Less automation noise
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)

        # Profile dir (IMPORTANT)
        opts.add_argument(f"--user-data-dir={profile_dir}")

        if headless:
            opts.add_argument("--headless=new")
            opts.add_argument("--window-size=1366,900")
        else:
            opts.add_argument("--start-maximized")

        return opts

    def _start_driver_with_profile(self, profile_dir: str, headless: bool = False) -> webdriver.Chrome:
        service = ChromeService(ChromeDriverManager().install())
        options = self._build_chrome_options(profile_dir, headless=headless)
        return webdriver.Chrome(service=service, options=options)

    def _cleanup_driver(self) -> None:
        try:
            if self.driver:
                self.driver.quit()
        except Exception:
            pass
        self.driver = None

    def setup_driver(self) -> None:
        log.info("Setting up Chrome...")

        persistent_profile = os.path.join(os.path.dirname(__file__), "chrome_profile")
        self._temp_profile_dir = tempfile.mkdtemp(prefix="wa_chrome_profile_")

        attempts: list[tuple[str, bool, str]] = []
        if USE_PERSISTENT_PROFILE:
            attempts.append((persistent_profile, False, "persistent profile (headed)"))
        attempts.append((self._temp_profile_dir, False, "temp profile (headed)"))
        attempts.append((self._temp_profile_dir, True, "temp profile (headless fallback)"))

        last_err: Exception | None = None
        for profile_dir, headless, label in attempts:
            try:
                log.info(f"Starting Chrome using {label}: {profile_dir}")
                self.driver = self._start_driver_with_profile(profile_dir, headless=headless)
                self.driver.get(WHATSAPP_URL)

                print("\n" + "=" * 70)
                print("IMPORTANT: If you see a QR code, scan it with your phone now!")
                print("WhatsApp → Settings → Linked Devices → Link a Device")
                print("=" * 70 + "\n")

                self.wait_for_ready()
                return
            except (SessionNotCreatedException, WebDriverException) as e:
                last_err = e
                log.error(f"Chrome/WebDriver failed with {label}: {e}")
                self._cleanup_driver()
                continue
            except Exception as e:
                last_err = e
                log.error(f"Unexpected error with {label}: {e}")
                self._cleanup_driver()
                continue

        raise RuntimeError(f"Could not start Chrome successfully. Last error: {last_err}")

    def wait_for_ready(self) -> None:
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)
        wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='side'] | //div[@id='pane-side']")))
        log.info("WhatsApp Web loaded successfully.")

    # -------- WhatsApp actions --------
    def open_chat(self, chat_title: str) -> None:
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)
        wait.until(EC.presence_of_element_located((By.XPATH, "//div[@id='side'] | //div[@id='pane-side']")))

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

        title_xpath = f"//span[@title={xpath_literal(chat_title)}]"
        chat_el = wait.until(EC.presence_of_element_located((By.XPATH, title_xpath)))
        self.driver.execute_script("arguments[0].click();", chat_el)

        try:
            search_el.send_keys(Keys.ESCAPE)
        except Exception:
            pass

        safe_sleep(DELAY_AFTER_OPEN_CHAT)

    def _find_chat_message_box(self):
        """Normal message box inside chat."""
        assert self.driver
        candidates = [
            (By.XPATH, "//footer//div[@role='textbox']"),
            (By.XPATH, "//div[@role='textbox' and @contenteditable='true']"),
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
        raise RuntimeError(f"Could not find chat message box. Last: {last}")

    def _find_preview_caption_box(self):
        """
        Find caption box in media preview.
        We search broadly for any visible textbox and prefer caption-like aria-labels.
        """
        assert self.driver

        boxes = self.driver.find_elements(By.XPATH, "//div[@role='textbox' and @contenteditable='true']")
        visible = []
        for el in boxes:
            try:
                if el.is_displayed():
                    visible.append(el)
            except Exception:
                pass

        if not visible:
            return None

        def score(el) -> int:
            try:
                label = (el.get_attribute("aria-label") or "").lower()
            except Exception:
                label = ""
            s = 0
            if "caption" in label or "add a caption" in label:
                s += 100
            if "type a message" in label:
                s += 10
            return s

        visible.sort(key=score, reverse=True)
        return visible[0]

    def _click_preview_send(self) -> bool:
        """Click send button (usually in preview). Returns True if clicked."""
        assert self.driver
        candidates = [
            (By.XPATH, "//span[@data-icon='send']/ancestor::*[@role='button'][1]"),
            (By.XPATH, "//button[.//span[@data-icon='send']]"),
            (By.CSS_SELECTOR, "span[data-icon='send']"),
        ]
        for sel in candidates:
            try:
                el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(EC.presence_of_element_located(sel))
                if not el.is_displayed():
                    continue
                self.driver.execute_script("arguments[0].click();", el)
                return True
            except Exception:
                continue
        return False

    def _wait_for_preview_or_timeout(self, timeout: int = 20) -> None:
        """
        After Ctrl+V, WhatsApp may open a media preview.
        We wait for any visible send icon OR any caption-like textbox.
        """
        assert self.driver
        t0 = time.time()
        while time.time() - t0 < timeout:
            # visible send icon is a good signal the preview is ready
            try:
                send_icons = self.driver.find_elements(By.XPATH, "//span[@data-icon='send']")
                for ic in send_icons:
                    try:
                        if ic.is_displayed():
                            return
                    except Exception:
                        pass
            except Exception:
                pass

            cap = self._find_preview_caption_box()
            if cap is not None:
                return

            safe_sleep(0.3)

    def paste_image_and_send(self, image_path: str, caption: str | None) -> None:
        """
        Paste image via clipboard, wait for preview, type caption best-effort, click Send.
        """
        assert self.driver

        copy_image_to_clipboard_windows(image_path)

        # Focus message box and paste
        box = self._find_chat_message_box()
        box.click()
        safe_sleep(0.2)
        box.send_keys(Keys.CONTROL, "v")

        # Wait for preview UI
        safe_sleep(DELAY_AFTER_PASTE)
        self._wait_for_preview_or_timeout(timeout=25)

        # Caption best-effort
        if caption:
            try:
                cap = self._find_preview_caption_box()
                if cap is not None and cap.is_displayed():
                    cap.click()
                    safe_sleep(0.1)
                    cap.send_keys(Keys.CONTROL, "a")
                    cap.send_keys(Keys.BACKSPACE)
                    cap.send_keys(caption)
                else:
                    log.warning("Caption box not found (preview not detected); sending without caption.")
            except Exception:
                log.warning("Could not type caption; sending without caption.")

        # Send
        if not self._click_preview_send():
            # fallback: Enter
            try:
                box2 = self._find_chat_message_box()
                box2.send_keys(Keys.ENTER)
            except Exception:
                raise RuntimeError("Could not send (no send button, Enter failed).")

        safe_sleep(DELAY_BETWEEN_SENDS)

    # -------- business logic --------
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
        """Send one image; restart and retry once if driver crashes."""
        caption = self.build_caption(prefix, path)

        for attempt in range(2):
            try:
                log.info(f"Opening chat: {group}")
                self.open_chat(group)
                self.paste_image_and_send(path, caption)
                return
            except Exception as e:
                if attempt == 0 and looks_like_driver_crash(e):
                    log.error(f"Driver crashed mid-send. Restarting and retrying once... ({e})")
                    self._cleanup_driver()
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

                except TimeoutException:
                    log.error(f"Failed sending '{label}' to '{group}': TimeoutException")
                    log.error(traceback.format_exc())
                except (StaleElementReferenceException, WebDriverException) as e:
                    log.error(f"Failed sending '{label}' to '{group}': WebDriver error: {e}")
                    log.error(traceback.format_exc())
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

    def shutdown(self) -> None:
        self._cleanup_driver()
        if self._temp_profile_dir:
            safe_rmtree(self._temp_profile_dir)
            self._temp_profile_dir = None


# -----------------------------
# MAIN
# -----------------------------
def main() -> int:
    bot = WhatsAppBot()
    try:
        bot.run_forever()
        return 0
    except KeyboardInterrupt:
        log.info("Stopped by user (CTRL+C).")
        return 0
    except Exception as e:
        log.error(f"Fatal error: {e}")
        log.error(traceback.format_exc())
        return 1
    finally:
        bot.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())