import os
import io
import sys
import time
import glob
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


# ===================== CONFIG =====================
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads")

# Your dashboard download URLs (must return a file when ?download=1 is used)
REPORTS = [
    {
        "name": "ShipmentPriority_SKU_Report",
        "download_url": "http://172.20.245.28/grio/ShipCP2.php?download=1",
        "ext": "csv",   # change to "pdf" if you export PDF instead
    },
    # add more reports if you need:
    # {"name": "AnotherReport", "download_url": "http://.../page.php?download=1", "ext": "csv"},
]

GROUPS_ALL = [
    "MeeeeeOsanda",
    # "ST3 Management Group",
    # "GRI ST3 MANUFACTURING",
]

MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

RUN_AT_MINUTE = 42  # run every hour at :59
WAIT_LOGIN_SECONDS = 120


# ===================== UTF-8 console fix =====================
def force_utf8_console():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")


force_utf8_console()


# ===================== LOGGING =====================
logger = logging.getLogger("whatsapp_report_bot")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_report_automation.log", encoding="utf-8")
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

console_handler = logging.StreamHandler(stream=sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# ===================== HELPERS =====================
def seconds_until_next_run(minute: int = RUN_AT_MINUTE, now: datetime | None = None) -> int:
    now = now or datetime.now()
    target = now.replace(minute=minute, second=0, microsecond=0)
    if now >= target:
        target = (target + timedelta(hours=1)).replace(minute=minute, second=0, microsecond=0)
    return max(0, int((target - now).total_seconds()))


def sleep_interruptible(total_seconds: int):
    for _ in range(int(total_seconds)):
        time.sleep(1)


def safe_input(prompt: str = "") -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def list_files_with_ext(folder: str, ext: str) -> set[str]:
    pattern = os.path.join(folder, f"*.{ext}")
    return set(glob.glob(pattern))


def wait_for_new_download(download_dir: str, ext: str, before_set: set[str], timeout: int = 90) -> str:
    """
    Wait for a new file with extension ext to appear and finish downloading.
    """
    end = time.time() + timeout
    while time.time() < end:
        # ignore temporary chrome download files
        tmp = glob.glob(os.path.join(download_dir, "*.crdownload"))
        if tmp:
            time.sleep(0.5)
            continue

        current = set(glob.glob(os.path.join(download_dir, f"*.{ext}")))
        new_files = list(current - before_set)
        if new_files:
            newest = max(new_files, key=os.path.getmtime)
            # make sure it's not zero size
            if os.path.getsize(newest) > 0:
                return newest

        time.sleep(0.5)

    raise RuntimeError(f"Download did not complete for .{ext} within {timeout}s")


# ===================== WhatsApp UI helpers =====================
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


def click_document_menu_item(driver) -> bool:
    candidates = [
        (By.XPATH, "//*[self::div or self::span][normalize-space()='Document']"),
        (By.XPATH, "//*[@role='button' or self::li][normalize-space()='Document']"),
        (By.XPATH, "//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked attach menu item: Document")
            return True
        except Exception:
            continue
    logger.warning("Could not click 'Document' menu item")
    return False


def get_file_input(driver):
    WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None
    return inputs[-1]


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


# ===================== BOT =====================
class WhatsAppReportBot:
    def __init__(self):
        self.download_dir = DOWNLOAD_DIR
        self.driver = None
        self.whatsapp_tab = None
        self.report_tab = None

        os.makedirs(self.download_dir, exist_ok=True)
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

            # Auto-download to Downloads without prompt
            prefs = {
                "download.default_directory": self.download_dir,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True,
            }
            chrome_options.add_experimental_option("prefs", prefs)

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            # Tab 1: WhatsApp
            self.driver.get("https://web.whatsapp.com")
            self.whatsapp_tab = self.driver.current_window_handle

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            WebDriverWait(self.driver, WAIT_LOGIN_SECONDS).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            logger.info("WhatsApp Web loaded successfully.")

            # Tab 2: Report download tab
            self.driver.execute_script("window.open('about:blank','_blank');")
            self.report_tab = self.driver.window_handles[-1]
            return True

        except Exception as e:
            logger.error(f"Error setting up browser: {e}", exc_info=True)
            return False

    def switch_to_whatsapp(self):
        self.driver.switch_to.window(self.whatsapp_tab)

    def switch_to_report_tab(self):
        self.driver.switch_to.window(self.report_tab)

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
        time.sleep(1.0)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{contact_name}']"))
        )
        contact.click()
        time.sleep(0.8)

    def download_report(self, report_name: str, download_url: str, ext: str) -> str:
        """
        Opens download URL and waits for a new file (ext) in download_dir.
        """
        self.switch_to_report_tab()

        before = list_files_with_ext(self.download_dir, ext)
        logger.info(f"Downloading report '{report_name}' from: {download_url}")
        self.driver.get(download_url)

        file_path = wait_for_new_download(self.download_dir, ext, before_set=before, timeout=120)
        logger.info(f"✅ Downloaded: {file_path}")
        return file_path

    def send_document_and_portal_msg(self, contact_name: str, filepath: str):
        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        if not click_document_menu_item(self.driver):
            raise RuntimeError("Could not click Document")

        file_input = get_file_input(self.driver)
        if not file_input:
            raise RuntimeError("File input not found after clicking Document")

        file_input.send_keys(filepath)
        time.sleep(1.2)

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent DOCUMENT to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

        send_text_message(self.driver, MASTER_DATA_MSG)
        logger.info(f"✅ Sent portal link message to '{contact_name}'")

    def run_once(self):
        """
        One cycle: download all reports and send to all groups.
        """
        for rep in REPORTS:
            try:
                file_path = self.download_report(rep["name"], rep["download_url"], rep["ext"])
            except Exception as e:
                logger.error(f"❌ Report download failed ({rep['name']}): {e}", exc_info=True)
                continue

            for group in GROUPS_ALL:
                try:
                    self.send_document_and_portal_msg(group, file_path)
                except Exception as e:
                    logger.error(f"❌ Sending failed to '{group}' ({rep['name']}): {e}", exc_info=True)

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Report Sender Bot (Downloads report + sends as DOCUMENT)")
        print("=" * 70)
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d}")
        print(f"Groups: {GROUPS_ALL}")
        print(f"Reports: {[r['name'] for r in REPORTS]}")
        print("=" * 70)

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        sleep_first = seconds_until_next_run(RUN_AT_MINUTE)
        next_run = datetime.now() + timedelta(seconds=sleep_first)
        logger.info(f"First run scheduled at :{RUN_AT_MINUTE:02d} -> {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
        sleep_interruptible(sleep_first)

        cycle = 0
        try:
            while True:
                cycle += 1
                logger.info(f"========== CYCLE #{cycle} ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')}) ==========")

                self.run_once()

                sleep_secs = seconds_until_next_run(RUN_AT_MINUTE)
                next_run = datetime.now() + timedelta(seconds=sleep_secs)
                logger.info(f"Next run (at :{RUN_AT_MINUTE:02d}): {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
                sleep_interruptible(sleep_secs)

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
    bot = WhatsAppReportBot()
    bot.run()
