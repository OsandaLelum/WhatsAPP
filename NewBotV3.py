# whatsapp_dashboard_sender.py
# Sends the latest already-saved dashboard images from Downloads to WhatsApp Web groups
# Schedule: every 25 minutes (:00, :25, :50)

import os
import sys
import io
import time
import logging
from datetime import datetime, timedelta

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

# These must match your saved filenames (prefixes) in Downloads:
# Example files:
#   ShipCP2_20260219_1543.png
#   ST3_TBM_SHIFT_20260219_1543.png
#   ST3_Curing_20260219_1543.png
FILE_JOBS = [
    {"name": "ShipCP2",        "prefix": "ShipCP2_"},
    {"name": "ST3_TBM_SHIFT",  "prefix": "ST3_TBM_SHIFT_"},
    {"name": "ST3_Curing",     "prefix": "ST3_Curing_"},
]

GROUPS_ALL = [
    "ST3 Management Group",
    "GRI ST3 MANUFACTURING",
]

# Optional: send this once per group per cycle (not after every image)
MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

# If True: only send portal link once per group each cycle
SEND_MASTER_DATA_ONCE_PER_GROUP = True

# Check the clock frequently so we don't miss the minute
TICK_SECONDS = 5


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
logger = logging.getLogger("whatsapp_dashboard_sender")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_dashboard_sender.log", encoding="utf-8")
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


def sleep_interruptible(total_seconds: int):
    total_seconds = int(total_seconds)
    for _ in range(total_seconds):
        time.sleep(1)


def seconds_until_next_25min(now: datetime | None = None) -> int:
    """
    Returns seconds until the next 25-minute boundary: :00, :25, :50
    """
    now = now or datetime.now()
    m = now.minute

    next_m = ((m // 25) + 1) * 25
    target = now.replace(second=0, microsecond=0)

    if next_m >= 60:
        target = (target.replace(minute=0) + timedelta(hours=1))
    else:
        target = target.replace(minute=next_m)

    return max(0, int((target - now).total_seconds()))


def latest_file_by_prefix(folder: str, prefix: str, exts=(".png", ".jpg", ".jpeg")) -> str | None:
    """
    Pick newest (by modified time) file in folder that starts with prefix and ends with allowed extensions.
    """
    try:
        files = os.listdir(folder)
    except Exception as e:
        logger.error(f"Cannot list folder '{folder}': {e}")
        return None

    candidates = []
    for fn in files:
        if not fn.startswith(prefix):
            continue
        if not fn.lower().endswith(exts):
            continue
        full = os.path.join(folder, fn)
        if os.path.isfile(full):
            candidates.append(full)

    if not candidates:
        return None

    candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return candidates[0]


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
    """
    Click the "Photos & videos" item in WhatsApp attach menu.
    """
    candidates = [
        (By.XPATH, "//*[self::div or self::span][normalize-space()='Photos & videos']"),
        (By.XPATH, "//*[@role='button' or self::li][normalize-space()='Photos & videos']"),
        (By.XPATH, "//*[self::div or self::span or self::li][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photos') and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'videos')]"),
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
    """
    After clicking Photos & videos, WhatsApp creates an <input type=file>.
    Choose best by accept attr.
    """
    WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc and "video" in acc:
            return inp

    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc:
            return inp

    return inputs[-1]


def wait_for_media_preview(driver, timeout: int = 25) -> bool:
    """
    Wait for caption box to appear => media preview opened.
    """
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
    time.sleep(0.6)


# -------------------- Bot --------------------
class WhatsAppDashboardSender:
    def __init__(self):
        self.download_dir = DOWNLOAD_DIR
        self.driver = None
        self.whatsapp_tab = None
        logger.info(f"Download directory: {self.download_dir}")

    def setup_browser(self) -> bool:
        try:
            logger.info("Setting up Chrome...")

            user_data_dir = os.path.join(os.path.expanduser("~"), "whatsapp_chrome_data")
            os.makedirs(user_data_dir, exist_ok=True)

            chrome_options = Options()
            chrome_options.add_argument(f"--user-data-dir={user_data_dir}")
            chrome_options.add_argument("--start-maximized")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--disable-extensions")

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            self.driver.get("https://web.whatsapp.com")
            self.whatsapp_tab = self.driver.current_window_handle

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            WebDriverWait(self.driver, 120).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            logger.info("WhatsApp Web loaded successfully.")
            return True

        except Exception as e:
            logger.error(f"Error setting up browser: {e}", exc_info=True)
            return False

    def open_chat(self, contact_name: str):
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

    def send_file_as_photo(self, contact_name: str, filepath: str, caption: str | None = None):
        """
        paperclip -> Photos & videos -> upload -> preview -> send
        """
        if not os.path.isfile(filepath):
            raise RuntimeError(f"File not found: {filepath}")

        if not filepath.lower().endswith((".png", ".jpg", ".jpeg")):
            raise RuntimeError(f"Not an image file: {filepath}")

        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        if not click_photos_videos_menu_item(self.driver):
            raise RuntimeError("Could not click Photos & videos")

        media_input = get_media_file_input(self.driver)
        if not media_input:
            raise RuntimeError("Media file input not found after clicking Photos & videos")

        media_input.send_keys(filepath)
        logger.info(f"Selected image: {os.path.basename(filepath)} (waiting for preview)")

        if not wait_for_media_preview(self.driver, timeout=30):
            raise RuntimeError("Media preview did not appear (upload may not have started)")

        if caption:
            type_caption_in_preview(self.driver, caption)

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent image to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

    def run_once_cycle(self):
        """
        One cycle = for each group:
          - send latest image for each FILE_JOB
          - optionally send MASTER_DATA_MSG once
        """
        for group in GROUPS_ALL:
            logger.info(f"----- Group cycle: {group} -----")

            any_sent = False

            for job in FILE_JOBS:
                fp = latest_file_by_prefix(self.download_dir, job["prefix"])
                if not fp:
                    logger.warning(f"❌ No file found for prefix '{job['prefix']}' in {self.download_dir}")
                    continue

                # caption helps confirm correct image in WA preview (optional)
                caption = os.path.basename(fp)

                try:
                    self.send_file_as_photo(group, fp, caption=caption)
                    any_sent = True
                except Exception as e:
                    logger.error(f"Failed sending '{job['name']}' to '{group}': {e}", exc_info=True)

            if SEND_MASTER_DATA_ONCE_PER_GROUP and any_sent:
                try:
                    send_text_message(self.driver, MASTER_DATA_MSG)
                    logger.info(f"✅ Sent portal link message to '{group}'")
                except Exception as e:
                    logger.error(f"Failed sending portal message to '{group}': {e}", exc_info=True)

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Bot: Send Latest Saved Dashboard Images (Downloads) to Groups")
        print("=" * 70)
        print("Schedule: every 25 minutes (:00, :25, :50)")
        print(f"Watching folder: {self.download_dir}")
        print(f"File prefixes: {[j['prefix'] for j in FILE_JOBS]}")
        print(f"Groups: {GROUPS_ALL}")
        print("=" * 70)

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        # First run aligned to next 25-min mark
        sleep_first = seconds_until_next_25min()
        next_run = datetime.now() + timedelta(seconds=sleep_first)
        logger.info(f"First run at {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
        sleep_interruptible(sleep_first)

        cycle = 0
        last_run_key = None

        try:
            while True:
                now = datetime.now()
                key = now.strftime("%Y-%m-%d %H:%M")

                # Only run on the exact boundary minute and only once per minute
                if now.minute % 25 == 0 and last_run_key != key:
                    last_run_key = key
                    cycle += 1
                    logger.info(f"========== CYCLE #{cycle} ({now.strftime('%Y-%m-%d %H:%M:%S')}) ==========")
                    self.run_once_cycle()
                    logger.info(f"✅ Cycle #{cycle} completed.")

                time.sleep(TICK_SECONDS)

        except KeyboardInterrupt:
            logger.info("Bot stopped by user (Ctrl+C).")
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
    print("\nInstall requirements:")
    print("python -m pip install selenium webdriver-manager\n")
    bot = WhatsAppDashboardSender()
    bot.run()
