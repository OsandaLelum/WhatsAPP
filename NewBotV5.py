from __future__ import annotations

import os
import sys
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
DOWNLOAD_DIR = r"C:\\Users\\osanda\\Downloads"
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

# schedule: every hour at minute=45 (and second=0-ish)
SCHEDULE_MINUTE = 18

# Supported image types (WhatsApp accepts many, but keep common)
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")

# Persistence: keeps track of what was sent last so you don't spam duplicates
STATE_FILE = os.path.join(os.path.dirname(__file__), "bot_state.json")

# WhatsApp Web URL
WHATSAPP_URL = "https://web.whatsapp.com/"

# Wait timings
GLOBAL_WAIT_SECONDS = 45
SHORT_WAIT_SECONDS = 10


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
    """
    Safely embed any string into an XPath literal.
    Handles strings with single/double quotes.
    """
    if "'" not in s:
        return f"'{s}'"
    if '"' not in s:
        return f'"{s}"'
    parts = s.split("'")
    return "concat(" + ", \"'\", ".join([f"'{p}'" for p in parts]) + ")"


def list_matching_files(folder: str, prefix: str) -> list[str]:
    """
    Match any files that start with prefix, in folder, with supported image extensions.
    """
    results: list[str] = []
    for ext in IMAGE_EXTS:
        pattern = os.path.join(folder, f"{prefix}*{ext}")
        results.extend(glob.glob(pattern))
    # Also allow uppercase extensions
    for ext in [e.upper() for e in IMAGE_EXTS]:
        pattern = os.path.join(folder, f"{prefix}*{ext}")
        results.extend(glob.glob(pattern))
    # Deduplicate
    results = list(dict.fromkeys(results))
    return results


def latest_file(files: list[str]) -> str | None:
    if not files:
        return None
    files_sorted = sorted(files, key=lambda p: os.path.getmtime(p), reverse=True)
    return files_sorted[0]


def file_mtime(path: str) -> float:
    return os.path.getmtime(path)


def pretty_file_time(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def safe_sleep(seconds: float) -> None:
    # Use small sleeps so CTRL+C responds faster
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
        schedule_minute: int = 45,
        state_file: str = STATE_FILE,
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

        # Persist session so you only scan QR once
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
        assert self.driver and self.wait
        # We consider WhatsApp "ready" when the left pane is present
        try:
            self.wait.until(EC.presence_of_element_located((By.ID, "pane-side")))
            log.info("WhatsApp Web loaded successfully.")
        except TimeoutException:
            raise RuntimeError("WhatsApp Web did not load (pane-side not found).")

    # ------------- Core actions -------------
    def open_chat(self, chat_title: str) -> None:
        """
        Robustly open a chat by using the left search box then clicking exact title.
        This avoids failures when the chat is not visible in the list.
        """
        assert self.driver and self.wait
        # Ensure main UI is ready
        self.wait.until(EC.presence_of_element_located((By.ID, "pane-side")))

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
                continue

        if not search_el:
            raise RuntimeError(f"Could not find WhatsApp search box. Last error: {last_err}")

        # Clear and type name
        search_el.click()
        safe_sleep(0.1)
        search_el.send_keys(Keys.CONTROL, "a")
        search_el.send_keys(Keys.BACKSPACE)
        search_el.send_keys(chat_title)

        # Click exact match title
        title_xpath = f"//span[@title={xpath_literal(chat_title)}]"
        try:
            chat_el = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
                EC.presence_of_element_located((By.XPATH, title_xpath))
            )
            chat_el.click()
        except TimeoutException:
            # Optional fallback: contains (ONLY if you want)
            # contains_xpath = f"//span[contains(@title, {xpath_literal(chat_title)})]"
            # chat_el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(
            #     EC.presence_of_element_located((By.XPATH, contains_xpath))
            # )
            # chat_el.click()
            raise

        # Clear search (ESC often works)
        try:
            search_el.send_keys(Keys.ESCAPE)
        except Exception:
            pass

    def click_attach(self) -> None:
        assert self.driver
        # Attachment (paperclip) button can vary; try a few selectors
        candidates = [
            (By.CSS_SELECTOR, "span[data-icon='plus']"),
            (By.CSS_SELECTOR, "span[data-icon='clip']"),
            (By.XPATH, "//div[@title='Attach']"),
            (By.XPATH, "//span[@data-icon='clip']"),
        ]
        for sel in candidates:
            try:
                el = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(
                    EC.element_to_be_clickable(sel)
                )
                el.click()
                return
            except Exception:
                continue
        raise RuntimeError("Could not find the Attach (paperclip/plus) button.")

    def upload_photo(self, file_path: str) -> None:
        assert self.driver
        # The file input is typically <input type="file"> after clicking attach
        # We want "Photos & videos" input; usually the first visible file input works.
        candidates = [
            (By.CSS_SELECTOR, "input[type='file']"),
            (By.XPATH, "//input[@type='file']"),
        ]
        file_input = None
        for sel in candidates:
            try:
                file_input = WebDriverWait(self.driver, SHORT_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                break
            except Exception:
                continue

        if not file_input:
            raise RuntimeError("Could not find file input for upload.")

        # Send path to input
        file_input.send_keys(file_path)

    def set_caption_if_any(self, caption: str | None) -> None:
        if not caption:
            return
        assert self.driver
        # Caption box appears in preview; selectors vary
        candidates = [
            (By.XPATH, "//div[@contenteditable='true' and @data-tab='10']"),
            (By.XPATH, "//div[@contenteditable='true' and @data-tab='8']"),
            (By.XPATH, "//footer//div[@contenteditable='true']"),
        ]
        for sel in candidates:
            try:
                box = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
                    EC.presence_of_element_located(sel)
                )
                box.click()
                box.send_keys(caption)
                return
            except Exception:
                continue
        # If caption fails, don't crash; still send image
        log.warning("Caption box not found; sending without caption.")

    def click_send(self) -> None:
        assert self.driver
        # Send button in preview (paper plane icon)
        candidates = [
            (By.CSS_SELECTOR, "span[data-icon='send']"),
            (By.XPATH, "//span[@data-icon='send']"),
            (By.XPATH, "//div[@role='button']//span[@data-icon='send']"),
        ]
        for sel in candidates:
            try:
                btn = WebDriverWait(self.driver, GLOBAL_WAIT_SECONDS).until(
                    EC.element_to_be_clickable(sel)
                )
                btn.click()
                return
            except Exception:
                continue
        raise RuntimeError("Could not find Send button in preview.")

    def send_file_as_photo(self, chat_title: str, file_path: str, caption: str | None = None) -> None:
        assert self.driver and self.wait

        log.info(f"Opening chat: {chat_title}")
        self.open_chat(chat_title)

        # Attach → upload → caption → send
        self.click_attach()
        self.upload_photo(file_path)
        self.set_caption_if_any(caption)

        self.click_send()

        # Give WhatsApp a moment to complete send
        safe_sleep(1.0)

    # ------------- Business logic -------------
    def should_send(self, group: str, prefix: str, path: str) -> bool:
        """
        Avoid re-sending the same file (based on path + mtime).
        """
        mtime = file_mtime(path)
        last = self.state.last_sent.get(group, {}).get(prefix)
        if not last:
            return True
        # If the same path and same/older mtime, skip
        if last.get("path") == path and float(last.get("mtime", 0)) >= mtime:
            return False
        # If different path but mtime is not newer, also skip (optional)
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
        # Keep it simple; edit as needed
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
        """
        Next occurrence of current/next hour at minute=SCHEDULE_MINUTE.
        If now is past :45, schedule next hour.
        """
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
            # In your log you had :44:59 - you can keep that if you want; here we do :45:00
            log.info(f"Next run (at :{self.schedule_minute:02d}): {nr.strftime('%Y-%m-%d %H:%M:%S')}")
            # Sleep until next run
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