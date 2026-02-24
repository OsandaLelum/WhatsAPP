import os
import sys
import io
import time
import json
import glob
import logging
from datetime import datetime
from typing import Optional, List, Dict, Tuple

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager


# -------------------- Configuration --------------------
# Add one folder per dashboard.
# Each folder: only one dashboard's files are saved there (your requirement).
WATCHES = [
    {
        "name": "ShipCP2",
        "dir": r"C:\DashDownloads\ShipCP2",          # <-- change
        "patterns": ["ShipCP2_*.jpg", "ShipCP2_*.png"]
    },
    {
        "name": "TBM",
        "dir": r"C:\DashDownloads\TBM",             # <-- change
        "patterns": ["TBM_*.jpg", "TBM_*.png"]
    },
    {
        "name": "OtherReports",
        "dir": r"C:\DashDownloads\Reports",         # <-- change
        "patterns": ["*.pdf", "*.xlsx", "*.csv"]    # different types example
    },
]

# WhatsApp groups/chats
GROUPS_ALL = [
    "ST3 Management Group",
    "GRI ST3 MANUFACTURING",
]

# Optional follow-up message after sending each file
FOLLOWUP_TEXT = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

# How often to scan folders
CHECK_INTERVAL_SEC = 10

# File stability check (avoid sending partial download)
STABLE_SECONDS_REQUIRED = 3
STABLE_CHECK_INTERVAL = 0.5
STABLE_TIMEOUT = 180

# Persistent state file to prevent duplicates (even after restart)
STATE_FILE = os.path.join(os.path.dirname(__file__), "wa_sent_state.json")

# Chrome profile folder so WhatsApp stays logged in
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


# -------------------- Logging --------------------
logger = logging.getLogger("wa_multi_folder_sender")
logger.setLevel(logging.INFO)
logger.handlers.clear()

fh = logging.FileHandler("wa_multi_folder_sender.log", encoding="utf-8")
fh.setLevel(logging.INFO)
fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(fh)

ch = logging.StreamHandler(stream=sys.stdout)
ch.setLevel(logging.INFO)
ch.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(ch)


# -------------------- State --------------------
def load_state() -> dict:
    if not os.path.isfile(STATE_FILE):
        return {"sent": {}}  # key -> info
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"sent": {}}


def save_state(state: dict) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def file_key(path: str) -> str:
    """Dedup key using abs path + size + mtime"""
    st = os.stat(path)
    return f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"


# -------------------- File scanning --------------------
def list_matching_files(folder: str, patterns: List[str]) -> List[str]:
    files: List[str] = []
    for pat in patterns:
        files.extend(glob.glob(os.path.join(folder, pat)))
    # remove duplicates
    files = sorted(set(files))
    return files


def find_latest_file(folder: str, patterns: List[str]) -> Optional[str]:
    files = list_matching_files(folder, patterns)
    if not files:
        return None
    # latest by modification time
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return files[0]


def find_new_files_sorted(folder: str, patterns: List[str], state: dict) -> List[str]:
    """
    Return all files that are not yet sent, sorted oldest->newest
    (so sending happens in correct order).
    """
    files = list_matching_files(folder, patterns)
    unsent = []
    for f in files:
        try:
            k = file_key(f)
        except Exception:
            continue
        if k not in state.get("sent", {}):
            unsent.append(f)

    unsent.sort(key=lambda p: os.path.getmtime(p))  # oldest first
    return unsent


def wait_until_file_stable(path: str,
                           stable_seconds_required: float = STABLE_SECONDS_REQUIRED,
                           check_interval: float = STABLE_CHECK_INTERVAL,
                           timeout: float = STABLE_TIMEOUT) -> bool:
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


# -------------------- WhatsApp UI helpers --------------------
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
        (By.XPATH,
         "//*[self::div or self::span or self::li][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photos') "
         "and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'videos')]"),
        (By.CSS_SELECTOR, "span[data-icon='attach-image']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            el.click()
            return True
        except Exception:
            continue
    return False


def click_document_menu_item(driver) -> bool:
    candidates = [
        (By.XPATH, "//*[self::div or self::span][normalize-space()='Document']"),
        (By.XPATH,
         "//*[self::div or self::span or self::li][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
        (By.CSS_SELECTOR, "span[data-icon='attach-document']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            el.click()
            return True
        except Exception:
            continue
    return False


def get_file_input_any(driver):
    WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    return inputs[-1] if inputs else None


def wait_for_send_button(driver, timeout: int = 25):
    selectors = [
        (By.CSS_SELECTOR, "span[data-icon='send']"),
        (By.XPATH, "//button[@aria-label='Send']"),
        (By.XPATH, "//button[contains(@aria-label,'Send')]"),
        (By.XPATH, "//*[@data-icon='send']"),
    ]
    for by, sel in selectors:
        try:
            return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, sel)))
        except Exception:
            continue
    return None


def wait_for_caption_box(driver, timeout: int = 25) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            driver.find_element(By.XPATH, "//div[@contenteditable='true' and @role='textbox']")
            return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def send_text_message(driver, message: str):
    box = WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.XPATH, "//footer//div[@contenteditable='true' and @role='textbox']"))
    )
    box.click()
    time.sleep(0.2)
    for i, line in enumerate(message.split("\n")):
        if i > 0:
            box.send_keys(Keys.SHIFT, Keys.ENTER)
        box.send_keys(line)
    time.sleep(0.2)
    box.send_keys(Keys.ENTER)
    time.sleep(0.7)


def is_image_file(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    return ext in [".jpg", ".jpeg", ".png", ".webp"]


# -------------------- Bot --------------------
class WhatsAppMultiFolderSender:
    def __init__(self):
        self.driver = None
        self.whatsapp_tab = None
        self.state = load_state()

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

            self.driver.get("https://web.whatsapp.com")
            self.whatsapp_tab = self.driver.current_window_handle

            print("\n" + "=" * 70)
            print("If you see QR code: scan it (WhatsApp → Linked Devices).")
            print("=" * 70 + "\n")

            WebDriverWait(self.driver, 120).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            logger.info("WhatsApp Web ready.")
            return True
        except Exception as e:
            logger.error(f"Browser setup failed: {e}", exc_info=True)
            return False

    def switch_to_whatsapp(self):
        self.driver.switch_to.window(self.whatsapp_tab)

    def open_chat(self, name: str):
        self.switch_to_whatsapp()
        search_box = WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
        )
        search_box.click()
        time.sleep(0.2)
        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)
        search_box.send_keys(name)
        time.sleep(1.0)

        chat = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{name}']"))
        )
        chat.click()
        time.sleep(0.6)

    def send_file(self, chat_name: str, path: str):
        """
        Image -> Photos & videos
        Other -> Document
        """
        self.open_chat(chat_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        if is_image_file(path):
            if not click_photos_videos_menu_item(self.driver):
                raise RuntimeError("Photos & videos menu not found")
        else:
            if not click_document_menu_item(self.driver):
                raise RuntimeError("Document menu not found")

        inp = get_file_input_any(self.driver)
        if not inp:
            raise RuntimeError("File input not found")

        inp.send_keys(path)

        # For images WhatsApp shows preview; for documents it may not.
        if is_image_file(path):
            wait_for_caption_box(self.driver, timeout=30)

        send_btn = wait_for_send_button(self.driver, timeout=35)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent to '{chat_name}': {os.path.basename(path)}")
        time.sleep(1.5)

        if FOLLOWUP_TEXT.strip():
            send_text_message(self.driver, FOLLOWUP_TEXT)

    def mark_sent(self, path: str, watch_name: str):
        k = file_key(path)
        self.state.setdefault("sent", {})[k] = {
            "watch": watch_name,
            "path": os.path.abspath(path),
            "filename": os.path.basename(path),
            "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "size": os.path.getsize(path),
            "mtime": int(os.path.getmtime(path)),
        }
        # keep state small
        sent = self.state["sent"]
        if len(sent) > 500:
            items = sorted(sent.items(), key=lambda kv: kv[1].get("sent_at", ""))
            for old_k, _ in items[: len(sent) - 500]:
                sent.pop(old_k, None)
        save_state(self.state)

    def run_once_scan_and_send(self):
        for w in WATCHES:
            name = w["name"]
            folder = w["dir"]
            patterns = w["patterns"]

            if not os.path.isdir(folder):
                logger.warning(f"[{name}] folder missing: {folder}")
                continue

            new_files = find_new_files_sorted(folder, patterns, self.state)
            if not new_files:
                logger.info(f"[{name}] no new files.")
                continue

            logger.info(f"[{name}] new files found: {len(new_files)}")

            for f in new_files:
                try:
                    logger.info(f"[{name}] waiting stable: {os.path.basename(f)}")
                    if not wait_until_file_stable(f):
                        logger.warning(f"[{name}] not stable yet (skip now): {f}")
                        continue

                    # send file to all groups
                    for g in GROUPS_ALL:
                        self.send_file(g, f)

                    self.mark_sent(f, name)
                    logger.info(f"[{name}] ✅ marked sent: {os.path.basename(f)}")

                except Exception as e:
                    logger.error(f"[{name}] send failed for {f}: {e}", exc_info=True)

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Multi-Folder Sender (NO DUPLICATES)")
        print("=" * 70)
        print("Watching folders:")
        for w in WATCHES:
            print(f" - {w['name']}: {w['dir']}  patterns={w['patterns']}")
        print("Groups:", GROUPS_ALL)
        print("=" * 70)

        if not self.setup_browser():
            return

        try:
            while True:
                self.run_once_scan_and_send()
                time.sleep(CHECK_INTERVAL_SEC)
        except KeyboardInterrupt:
            logger.info("Stopped by user.")
        finally:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    pass


if __name__ == "__main__":
    bot = WhatsAppMultiFolderSender()
    bot.run()