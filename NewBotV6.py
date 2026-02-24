r"""
WhatsApp Bot: Send Latest Saved Dashboard Images (Downloads) to Groups
- Uses WhatsApp Web + Selenium
- Runs every hour at :MM (configured)
- For each prefix, picks the latest matching image in the folder
- Sends it as a photo to each group with a caption
- Robust chat opening via search box
- Robust attach detection + upload
- Auto-restarts WebDriver once if ChromeDriver dies (WinError 10061 / connection refused)

Install:
  python -m pip install selenium webdriver-manager

Run:
  python .\NewBotV5.py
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

# Group/chat titles MUST match WhatsApp title exactly (including spaces/emojis)
GROUPS = [
    "MeeeeeOsanda",
]

# schedule: every hour at minute=18 (example from your log)
SCHEDULE_MINUTE = 35

# Supported image types
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

# Persistence to avoid re-sending same file
STATE_FILE = os.path.join(os.path.dirname(__file__), "bot_state.json")

WHATSAPP_URL = "https://web.whatsapp.com/"

# Wait timings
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
    """Safely embed any string into an XPath literal (handles quotes)."""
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


# -----------------------------
# STATE
# -----------------------------
@dataclass
class BotState:
    # last_sent[group][prefix] = {"path": "...", "mtime": 123.45}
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
    def __init__(
        self,
        watch_folder: str,
        prefixes: list[str],
        groups: list[str],
        schedule_minute: int,
        state_file: str,
    ):
        self.watch_folder = watch_folder
        self.prefixes = prefixes
        self.groups = groups
        self.schedule_minute = schedule_minute
        self.state_file = state_file
        self.state = BotState.load(state_file)

        self.driver: webdriver.Chrome | None = None
        self.wait: WebDriverWait | None = None

        log.info(f"Download directory: {DOWNLOAD_DIR}")

    # ------------- Selenium setup -------------
    def setup_driver(self) -> None:
        log.info("Setting up Chrome...")

        chrome_options = ChromeOptions()
        chrome_options.add_argument("--start-maximized")
        chrome_options.add_argument("--disable-notifications")

        # Persist session (scan QR once)
        profile_dir = os.path.join(os.path.dirname(__file__), "chrome_profile")
        chrome_options.add_argument(f"--user-data-dir={profile_dir}")

        service = ChromeService(ChromeDriverManager().install())

        self.driver = webdriver.Chrome(service=service, options=chrome_options)
        self.wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)

        self.driver.get(WHATSAPP_URL)

        print("\n" + "=" * 70)
        print("IMPORTANT: If you see a QR code, scan it with your phone now!")
        print("WhatsApp → Settings → Linked Devices → Link a Device")
        print("=" * 70 + "\n")

        self.wait_for_whatsapp_ready()

    def wait_for_whatsapp_ready(self) -> None:
        assert self.driver

        timeout = 180
        t0 = time.time()

        def is_logged_in() -> bool:
            selectors = [
                (By.ID, "pane-side"),
                (By.CSS_SELECTOR, "div#pane-side"),
                (By.XPATH, "//div[@id='side']"),
                (By.XPATH, "//footer"),
                (By.XPATH, "//div[@role='textbox']"),
            ]
            for by, sel in selectors:
                try:
                    el = self.driver.find_element(by, sel)
                    if el.is_displayed():
                        return True
                except Exception:
                    pass
            return False

        def qr_visible() -> bool:
            qr_selectors = [
                (By.TAG_NAME, "canvas"),
                (By.XPATH, "//*[contains(., 'Link a device')]"),
                (By.XPATH, "//*[contains(., 'Use WhatsApp')]"),
            ]
            for by, sel in qr_selectors:
                try:
                    el = self.driver.find_element(by, sel)
                    if el.is_displayed():
                        return True
                except Exception:
                    pass
            return False

        last_status = None
        while time.time() - t0 < timeout:
            if is_logged_in():
                log.info("WhatsApp Web loaded successfully.")
                return
            status = "QR/login screen detected" if qr_visible() else "Loading..."
            if status != last_status:
                log.info(status)
                last_status = status
            safe_sleep(1.0)

        # Debug screenshot
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            shot = os.path.join(os.path.dirname(__file__), f"wa_fail_{ts}.png")
            self.driver.save_screenshot(shot)
            log.error(f"Saved debug screenshot: {shot}")
            log.error(f"Current URL: {self.driver.current_url}")
            log.error(f"Page title: {self.driver.title}")
        except Exception:
            pass

        raise RuntimeError("WhatsApp Web did not load (chat list not detected).")

    # ------------- Core actions -------------
    def open_chat(self, chat_title: str) -> None:
        """
        Robustly open a chat by using the left search box then clicking exact title.
        """
        assert self.driver

        WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
            EC.presence_of_element_located((By.XPATH, "//div[@id='side'] | //div[@id='pane-side']"))
        )

        # Find search box (data-tab changes; try multiple)
        search_el = None
        search_selectors = [
            (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='3']"),
            (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='4']"),
            (By.XPATH, "//div[@id='side']//div[@contenteditable='true']"),
        ]
        last_err = None
        for sel in search_selectors:
            try:
                search_el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                if search_el and search_el.is_displayed():
                    break
            except Exception as e:
                last_err = e

        if not search_el:
            raise RuntimeError(f"Could not find WhatsApp search box. Last error: {last_err}")

        search_el.click()
        safe_sleep(0.1)
        search_el.send_keys(Keys.CONTROL, "a")
        search_el.send_keys(Keys.BACKSPACE)
        search_el.send_keys(chat_title)

        title_xpath = f"//span[@title={xpath_literal(chat_title)}]"
        chat_el = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
            EC.presence_of_element_located((By.XPATH, title_xpath))
        )
        self.driver.execute_script("arguments[0].click();", chat_el)

        try:
            search_el.send_keys(Keys.ESCAPE)
        except Exception:
            pass

    def click_attach(self) -> None:
        """
        Much more robust attach button click.
        Uses aria-label/title fallbacks + icon fallbacks + JS click.
        Saves a screenshot on failure.
        """
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)

        # Ensure we are in a chat (composer/footer exists)
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//footer | //div[@role='textbox'] | //div[contains(@aria-label,'Type a message')]")
            )
        )

        candidates = [
            # aria-label / title on a button
            (By.XPATH, "//footer//button[@aria-label='Attach']"),
            (By.XPATH, "//footer//*[@role='button' and @aria-label='Attach']"),
            (By.XPATH, "//*[@title='Attach']"),
            (By.XPATH, "//*[@role='button' and @title='Attach']"),

            # icon-based fallbacks (WhatsApp changes these names)
            (By.XPATH, "//footer//*[self::button or self::div][.//span[contains(@data-icon,'attach')]]"),
            (By.XPATH, "//footer//*[self::button or self::div][.//span[contains(@data-icon,'clip')]]"),
            (By.XPATH, "//footer//*[self::button or self::div][.//span[contains(@data-icon,'plus')]]"),
            (By.XPATH, "//*[self::button or self::div][.//span[contains(@data-icon,'attach')]]"),
            (By.XPATH, "//*[self::button or self::div][.//span[contains(@data-icon,'clip')]]"),
            (By.XPATH, "//*[self::button or self::div][.//span[contains(@data-icon,'plus')]]"),
        ]

        last_err = None
        for sel in candidates:
            try:
                el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                if not el.is_displayed():
                    continue
                self.driver.execute_script("arguments[0].click();", el)
                return
            except Exception as e:
                last_err = e

        # Debug screenshot
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            shot = os.path.join(os.path.dirname(__file__), f"attach_fail_{ts}.png")
            self.driver.save_screenshot(shot)
            log.error(f"Saved debug screenshot: {shot}")
        except Exception:
            pass

        raise RuntimeError(f"Could not find the Attach (paperclip/plus) button. Last error: {last_err}")

    def upload_photo(self, file_path: str) -> None:
        """
        After clicking attach, WhatsApp injects one or more <input type="file">.
        We choose the first enabled one.
        """
        assert self.driver
        wait = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS)

        inputs = wait.until(lambda d: d.find_elements(By.CSS_SELECTOR, "input[type='file']"))

        file_input = None
        for inp in inputs:
            try:
                if inp.is_enabled():
                    file_input = inp
                    break
            except Exception:
                continue

        if not file_input:
            raise RuntimeError("Could not find file input for upload (input[type='file']).")

        file_input.send_keys(file_path)

    def set_caption_if_any(self, caption: str | None) -> None:
        if not caption:
            return
        assert self.driver

        candidates = [
            (By.XPATH, "//div[@contenteditable='true' and @data-tab='10']"),
            (By.XPATH, "//div[@contenteditable='true' and @data-tab='8']"),
            (By.XPATH, "//footer//div[@contenteditable='true']"),
            (By.XPATH, "//div[@role='textbox' and @contenteditable='true']"),
        ]
        for sel in candidates:
            try:
                box = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                if not box.is_displayed():
                    continue
                box.click()
                box.send_keys(caption)
                return
            except Exception:
                continue
        log.warning("Caption box not found; sending without caption.")

    def click_send(self) -> None:
        assert self.driver

        candidates = [
            (By.CSS_SELECTOR, "span[data-icon='send']"),
            (By.XPATH, "//span[@data-icon='send']"),
            (By.XPATH, "//div[@role='button']//span[@data-icon='send']"),
            (By.XPATH, "//button//*[name()='svg' and @data-icon='send']"),
        ]
        last_err = None
        for sel in candidates:
            try:
                btn = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                if not btn.is_displayed():
                    continue
                self.driver.execute_script("arguments[0].click();", btn)
                return
            except Exception as e:
                last_err = e

        raise RuntimeError(f"Could not find Send button in preview. Last error: {last_err}")

    def send_file_as_photo(self, chat_title: str, file_path: str, caption: str | None = None) -> None:
        """
        Sends file; auto-restarts driver once if it dies (connection refused / invalid session).
        """
        for attempt in range(2):
            try:
                log.info(f"Opening chat: {chat_title}")
                self.open_chat(chat_title)

                self.click_attach()
                self.upload_photo(file_path)
                self.set_caption_if_any(caption)
                self.click_send()

                safe_sleep(1.0)
                return

            except (WebDriverException, RuntimeError) as e:
                msg = str(e).lower()
                if attempt == 0 and (
                    "connection refused" in msg
                    or "invalid session" in msg
                    or "session is" in msg
                    or "disconnected" in msg
                ):
                    log.error("WebDriver died. Restarting Chrome and retrying once...")
                    try:
                        if self.driver:
                            self.driver.quit()
                    except Exception:
                        pass
                    self.setup_driver()
                    continue
                raise

    # ------------- Business logic -------------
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

    def run_once_cycle(self, cycle_num: int) -> None:
        log.info(f"========== CYCLE #{cycle_num} ({now_str()}) ==========")

        for group in self.groups:
            log.info(f"----- Group cycle: {group} -----")

            for prefix in self.prefixes:
                label = prefix.rstrip("_")
                try:
                    matches = list_matching_files(self.watch_folder, prefix)
                    latest = latest_file(matches)

                    if not latest:
                        log.info(f"No files found for prefix '{label}'")
                        continue

                    mt = file_mtime(latest)
                    log.info(f"Latest for '{label}': {os.path.basename(latest)} ({pretty_file_time(mt)})")

                    if not self.should_send(group, prefix, latest):
                        log.info(f"Skip (already sent): '{label}' to '{group}'")
                        continue

                    caption = self.build_caption(prefix, latest)
                    self.send_file_as_photo(group, latest, caption=caption)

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

    # ------------- Scheduling -------------
    def next_run_time(self) -> datetime:
        now = datetime.now()
        target = now.replace(minute=self.schedule_minute, second=0, microsecond=0)
        if target <= now:
            target = target + timedelta(hours=1)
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
            seconds = max(0.0, (nr - datetime.now()).total_seconds())
            safe_sleep(seconds)
            self.run_once_cycle(cycle)


# -----------------------------
# MAIN
# -----------------------------
def main() -> int:
    bot = WhatsAppBot(
        watch_folder=WATCH_FOLDER,
        prefixes=FILE_PREFIXES,
        groups=GROUPS,
        schedule_minute=SCHEDULE_MINUTE,
        state_file=STATE_FILE,
    )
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