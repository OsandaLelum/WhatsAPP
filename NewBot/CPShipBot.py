"""
WhatsApp Latest-JPG Sender (no duplicates)

What it does
- Watches a download folder for the LATEST file matching PATTERN (e.g., ShipCP2_*.jpg)
- Sends that latest JPG to the configured WhatsApp groups using:
  Attach (clip/plus) -> Photos & videos -> Upload -> Preview -> Send
- Never sends the same file twice (even after restart) using a persistent state file
- Waits until the file is "stable" (size not changing) before sending (avoids half-downloaded files)

Requirements
  python -m pip install selenium webdriver-manager

Run
  python whatsapp_latest_jpg_sender.py
"""

import os
import sys
import io
import time
import json
import glob
import logging
from datetime import datetime
from typing import Optional, Tuple

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager


# -------------------- Configuration --------------------
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads")

# Pattern of files to watch (change if needed)
PATTERN = "ShipCP2_*.jpg"

# Groups/Chats to send to
GROUPS_ALL = [
    "MeeeeeOsanda",

]

# Optional follow-up text message after sending image
MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

# Poll interval for checking latest file (seconds)
CHECK_INTERVAL = 10

# File stability check (avoid sending partial downloads)
STABLE_SECONDS_REQUIRED = 3     # size unchanged for N seconds
STABLE_CHECK_INTERVAL = 0.5     # how often to check size

# Persistent state file to prevent duplicates across restarts
STATE_FILE = os.path.join(os.path.dirname(__file__), "wa_sent_state.json")

# Chrome profile folder so WhatsApp stays logged-in
CHROME_PROFILE_DIR = os.path.join(os.path.expanduser("~"), "whatsapp_chrome_data")


# -------------------- Console UTF-8 fix --------------------
def force_utf8_console():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


force_utf8_console()


# -------------------- Logging setup --------------------
logger = logging.getLogger("whatsapp_latest_jpg_sender")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_latest_jpg_sender.log", encoding="utf-8")
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

console_handler = logging.StreamHandler(stream=sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# -------------------- Helpers --------------------
def safe_input(prompt: str = "") -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def load_state() -> dict:
    if not os.path.isfile(STATE_FILE):
        return {"sent_files": {}}  # key -> info
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"sent_files": {}}


def save_state(state: dict) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def file_key(path: str) -> str:
    """
    Create a stable key for de-dup:
    Use absolute path + size + mtime (good enough for "don't resend same downloaded file").
    """
    st = os.stat(path)
    return f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"


def find_latest_file(download_dir: str, pattern: str) -> Optional[str]:
    search = os.path.join(download_dir, pattern)
    files = glob.glob(search)
    if not files:
        return None
    # Latest by modification time
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return files[0]


def wait_until_file_stable(path: str,
                           stable_seconds_required: float = STABLE_SECONDS_REQUIRED,
                           check_interval: float = STABLE_CHECK_INTERVAL,
                           timeout: float = 120.0) -> bool:
    """
    Returns True when file size stays unchanged for stable_seconds_required.
    Returns False if timeout reached.
    """
    start = time.time()
    last_size = -1
    stable_for = 0.0

    while time.time() - start < timeout:
        try:
            size = os.path.getsize(path)
        except Exception:
            time.sleep(check_interval)
            continue

        if size == last_size and size > 0:
            stable_for += check_interval
            if stable_for >= stable_seconds_required:
                return True
        else:
            stable_for = 0.0
            last_size = size

        time.sleep(check_interval)

    return False


def click_attach_button(driver) -> bool:
    candidates = [
        (By.CSS_SELECTOR, "span[data-icon='clip']"),
        (By.CSS_SELECTOR, "span[data-icon='plus']"),
        (By.XPATH, "//button[.//span[@data-icon='clip']]"),
        (By.XPATH, "//div[@role='button'][.//span[@data-icon='clip']]"),
        (By.XPATH, "//div[@role='button'][.//span[@data-icon='plus']]"),
        (By.CSS_SELECTOR, "button[aria-label*='Attach']"),
        (By.XPATH, "//button[contains(@aria-label,'Attach') or contains(@aria-label,'attach')]"),
        (By.XPATH, "//*[@title='Attach']"),
        (By.XPATH, "//*[@title='Attach file']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 12).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            return True
        except Exception:
            continue
    return False


def click_photos_videos_menu_item(driver) -> bool:
    candidates = [
        (By.XPATH, "//*[self::div or self::span][normalize-space()='Photos & videos']"),
        (By.XPATH, "//*[@role='button' or self::li][normalize-space()='Photos & videos']"),
        (By.XPATH,
         "//*[self::div or self::span or self::li][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photos') "
         "and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'videos')]"),
        (By.CSS_SELECTOR, "span[data-icon='attach-image']"),
        (By.CSS_SELECTOR, "span[data-icon='image']"),
        (By.CSS_SELECTOR, "span[data-icon='photo-video']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked attach menu item: Photos & videos")
            return True
        except Exception:
            continue

    logger.warning("Could not click 'Photos & videos' menu item")
    return False


def get_media_file_input(driver):
    WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    # Best: accept has image+video
    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc and "video" in acc:
            return inp

    # Next: accept has image
    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc:
            return inp

    return inputs[-1]


def wait_for_media_preview(driver, timeout: int = 25) -> bool:
    end = time.time() + timeout
    candidates = [
        (By.XPATH, "//*[@contenteditable='true' and (@aria-label='Add a caption' or contains(@aria-label,'caption'))]"),
        (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
    ]
    while time.time() < end:
        for by, sel in candidates:
            try:
                driver.find_element(by, sel)
                return True
            except Exception:
                pass
        time.sleep(0.25)
    return False


def type_caption_in_preview(driver, caption: str):
    candidates = [
        (By.XPATH, "//*[@contenteditable='true' and (@aria-label='Add a caption' or contains(@aria-label,'caption'))]"),
        (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
    ]
    for by, sel in candidates:
        try:
            box = driver.find_element(by, sel)
            box.click()
            time.sleep(0.15)
            box.send_keys(caption)
            time.sleep(0.15)
            return
        except Exception:
            continue


def find_send_button(driver):
    selectors = [
        (By.CSS_SELECTOR, "span[data-icon='send']"),
        (By.CSS_SELECTOR, "span[data-icon*='send']"),
        (By.XPATH, "//button[@aria-label='Send']"),
        (By.XPATH, "//button[contains(@aria-label,'Send')]"),
        (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Send') or contains(@title,'Send'))]"),
        (By.XPATH, "//*[@data-icon='send']"),
        (By.XPATH, "//*[contains(@data-icon,'send')]"),
    ]
    for by, sel in selectors:
        try:
            el = WebDriverWait(driver, 15).until(EC.element_to_be_clickable((by, sel)))
            if el:
                return el
        except Exception:
            continue
    return None


def send_text_message(driver, message: str):
    candidates = [
        (By.XPATH, "//footer//div[@contenteditable='true' and @role='textbox']"),
        (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
    ]

    box = None
    for by, sel in candidates:
        try:
            box = WebDriverWait(driver, 15).until(EC.presence_of_element_located((by, sel)))
            if box:
                break
        except Exception:
            continue

    if not box:
        raise RuntimeError("Message input box not found")

    box.click()
    time.sleep(0.2)

    box.send_keys(Keys.CONTROL, "a")
    box.send_keys(Keys.BACKSPACE)
    time.sleep(0.1)

    for i, line in enumerate(message.split("\n")):
        if i > 0:
            box.send_keys(Keys.SHIFT, Keys.ENTER)
        box.send_keys(line)

    time.sleep(0.2)
    box.send_keys(Keys.ENTER)
    time.sleep(0.8)


# -------------------- Bot --------------------
class WhatsAppLatestJpgSender:
    def __init__(self):
        self.download_dir = DOWNLOAD_DIR
        self.driver = None
        self.whatsapp_tab = None
        self.state = load_state()
        logger.info(f"Download directory: {self.download_dir}")
        logger.info(f"Watch pattern: {PATTERN}")
        logger.info(f"State file: {STATE_FILE}")

    def setup_browser(self) -> bool:
        try:
            logger.info("Setting up Chrome...")

            os.makedirs(CHROME_PROFILE_DIR, exist_ok=True)

            chrome_options = Options()
            chrome_options.add_argument(f"--user-data-dir={CHROME_PROFILE_DIR}")
            chrome_options.add_argument("--start-maximized")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--disable-extensions")

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            # WhatsApp
            self.driver.get("https://web.whatsapp.com")
            self.whatsapp_tab = self.driver.current_window_handle

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            # Wait for WhatsApp search box
            WebDriverWait(self.driver, 120).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            logger.info("WhatsApp Web loaded successfully.")
            return True

        except Exception as e:
            logger.error(f"Error setting up browser: {e}", exc_info=True)
            return False

    def switch_to_whatsapp(self):
        self.driver.switch_to.window(self.whatsapp_tab)

    def open_chat(self, contact_name: str):
        self.switch_to_whatsapp()
        logger.info(f"Opening chat: {contact_name}")

        search_box = WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
        )
        search_box.click()
        time.sleep(0.3)

        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)

        search_box.send_keys(contact_name)
        time.sleep(1.1)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{contact_name}']"))
        )
        contact.click()
        time.sleep(0.8)

    def send_file_as_photo_and_message(self, contact_name: str, filepath: str):
        if not filepath.lower().endswith((".jpg", ".jpeg")):
            raise RuntimeError(f"Not a JPEG: {filepath}")

        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        if not click_photos_videos_menu_item(self.driver):
            raise RuntimeError("Could not click Photos & videos")

        media_input = get_media_file_input(self.driver)
        if not media_input:
            raise RuntimeError("Media file input not found after clicking Photos & videos")

        media_input.send_keys(filepath)
        logger.info("Selected image (waiting for media preview)...")

        if not wait_for_media_preview(self.driver, timeout=30):
            raise RuntimeError("Media preview did not appear (upload may not have started)")

        # Caption = filename (helps confirm correct image)
        type_caption_in_preview(self.driver, os.path.basename(filepath))

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent PHOTO to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

        if MASTER_DATA_MSG.strip():
            send_text_message(self.driver, MASTER_DATA_MSG)
            logger.info(f"✅ Sent follow-up message to '{contact_name}'")

    def already_sent(self, path: str) -> bool:
        k = file_key(path)
        return k in self.state.get("sent_files", {})

    def mark_sent(self, path: str):
        k = file_key(path)
        info = {
            "path": os.path.abspath(path),
            "filename": os.path.basename(path),
            "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "size": os.path.getsize(path),
            "mtime": int(os.path.getmtime(path)),
        }
        self.state.setdefault("sent_files", {})[k] = info
        # Optional: keep state from growing forever (keep last 200)
        sf = self.state["sent_files"]
        if len(sf) > 200:
            # remove oldest by sent_at
            items = sorted(sf.items(), key=lambda kv: kv[1].get("sent_at", ""))
            for old_k, _ in items[: len(sf) - 200]:
                sf.pop(old_k, None)
        save_state(self.state)

    def process_latest_file_once(self) -> Tuple[bool, Optional[str]]:
        """
        Checks latest file and sends if new.
        Returns (sent?, path)
        """
        latest = find_latest_file(self.download_dir, PATTERN)
        if not latest:
            logger.info("No matching files found yet.")
            return False, None

        # Avoid duplicates
        if self.already_sent(latest):
            logger.info(f"Latest file already sent (skip): {os.path.basename(latest)}")
            return False, latest

        # Wait until file is stable (finished downloading)
        logger.info(f"Found new latest file: {latest}")
        if not wait_until_file_stable(latest):
            logger.warning(f"File not stable yet (skip this round): {latest}")
            return False, latest

        # Send to all groups
        for group in GROUPS_ALL:
            self.send_file_as_photo_and_message(group, latest)

        # Mark sent after successful send to all groups
        self.mark_sent(latest)
        logger.info(f"✅ Marked as sent (no duplicates): {os.path.basename(latest)}")
        return True, latest

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Latest-JPG Sender (NO DUPLICATES)")
        print("=" * 70)
        print(f"Watching: {os.path.join(DOWNLOAD_DIR, PATTERN)}")
        print(f"Groups: {GROUPS_ALL}")
        print(f"Check interval: {CHECK_INTERVAL}s")
        print("=" * 70)

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        logger.info("Started watch loop.")
        try:
            while True:
                try:
                    sent, path = self.process_latest_file_once()
                    if sent:
                        logger.info(f"Cycle done. Sent: {os.path.basename(path) if path else ''}")
                except Exception as e:
                    logger.error(f"Error during processing: {e}", exc_info=True)

                time.sleep(CHECK_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Stopped by user (Ctrl+C).")

        finally:
            if self.driver:
                logger.info("Closing browser...")
                try:
                    self.driver.quit()
                except Exception:
                    pass
                logger.info("Browser closed.")
            safe_input("\nPress Enter to exit...")


if __name__ == "__main__":
    bot = WhatsAppLatestJpgSender()
    bot.run()