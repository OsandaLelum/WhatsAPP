# whatsapp_dashboard_bot_single_scheduled.py
# Sends ONE dashboard screenshot as a DOCUMENT to THREE groups every hour at minute :25

import os
import sys
import io
import time
import random
import logging
from datetime import datetime, timedelta

from PIL import Image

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

DASHBOARD = {"name": "ST3_Curing", "url": "http://172.20.245.28/GRIO/new.php"}

GROUPS = [
    "ST3 Management Group",
    "GRI ST3 MANUFACTURING",
]
2
PORTAL_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

RUN_AT_MINUTE = 25  # execute every hour at :25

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
logger = logging.getLogger("whatsapp_dashboard_bot")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_dashboard_automation.log", encoding="utf-8")
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

console_handler = logging.StreamHandler(stream=sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# -------------------- Scheduling helpers --------------------
def sleep_interruptible(total_seconds: int):
    total_seconds = max(0, int(total_seconds))
    for _ in range(total_seconds):
        time.sleep(1)


def seconds_until_next_run(minute: int = RUN_AT_MINUTE, now: datetime | None = None) -> int:
    """
    Returns seconds until next time at HH:<minute>:00.
    Example: minute=25 => 00:25, 01:25, 02:25, ...
    """
    now = now or datetime.now()
    target = now.replace(minute=minute, second=0, microsecond=0)
    if now >= target:
        target = (target + timedelta(hours=1)).replace(minute=minute, second=0, microsecond=0)
    return max(0, int((target - now).total_seconds()))


# -------------------- WhatsApp helpers --------------------
def safe_input(prompt: str = "") -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def wait_for_whatsapp_ready(driver, timeout=180):
    candidates = [
        (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][role='textbox']"),
    ]
    end = time.time() + timeout
    last_err = None
    while time.time() < end:
        for by, sel in candidates:
            try:
                el = driver.find_element(by, sel)
                if el:
                    return True
            except Exception as e:
                last_err = e
        time.sleep(0.6)
    raise RuntimeError(f"WhatsApp Web did not become ready in time. Last error: {last_err}")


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
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            return True
        except Exception:
            continue
    return False


def click_document_option(driver) -> bool:
    candidates = [
        (By.XPATH, "//*[self::span or self::div][contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
        (By.XPATH, "//*[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
        (By.XPATH, "//li[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
        (By.XPATH, "//*[contains(@aria-label,'Document') or contains(@aria-label,'document')]"),
        (By.CSS_SELECTOR, "span[data-icon='document']"),
        (By.CSS_SELECTOR, "span[data-icon='attach-document']"),
        (By.XPATH, "//*[@data-icon='document']"),
        (By.XPATH, "//*[@data-icon='attach-document']"),
        (By.XPATH, "//*[contains(text(),'Document') or contains(text(),'document')]"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked 'Document' option from attach menu")
            return True
        except Exception:
            continue
    logger.warning("Could not find 'Document' option")
    return False


def get_document_file_input(driver):
    WebDriverWait(driver, 15).until(EC.presence_of_all_elements_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    visible = []
    for inp in inputs:
        try:
            if inp.is_displayed() and inp.is_enabled():
                visible.append(inp)
        except Exception:
            pass

    candidates = visible if visible else inputs

    def score(inp):
        acc = (inp.get_attribute("accept") or "").lower().strip()
        if acc in ("*", "*/*"):
            return 100
        if "application" in acc or "pdf" in acc or "text" in acc:
            return 80
        if "image" in acc or "video" in acc:
            return -100
        if acc == "":
            return 10
        return 0

    candidates.sort(key=score, reverse=True)
    return candidates[0] if candidates else None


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
            el = WebDriverWait(driver, 20).until(EC.element_to_be_clickable((by, sel)))
            if el:
                return el
        except Exception:
            continue
    return None


def wait_for_send_preview(driver, timeout=60) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if find_send_button(driver):
            return True
        time.sleep(0.4)
    return False


def send_text_message(driver, message: str):
    candidates = [
        (By.XPATH, "//footer//div[@contenteditable='true' and @role='textbox']"),
        (By.CSS_SELECTOR, "footer div[contenteditable='true'][role='textbox']"),
        (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
    ]

    box = None
    for by, sel in candidates:
        try:
            box = WebDriverWait(driver, 20).until(EC.presence_of_element_located((by, sel)))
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
class WhatsAppDashboardBot:
    def __init__(self):
        self.download_dir = DOWNLOAD_DIR
        self.driver = None
        self.whatsapp_tab = None
        self.dashboard_tab = None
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
            chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
            chrome_options.add_experimental_option("useAutomationExtension", False)

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            # Tab 1: WhatsApp
            self.driver.get("https://web.whatsapp.com")
            self.whatsapp_tab = self.driver.current_window_handle

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            wait_for_whatsapp_ready(self.driver, timeout=180)
            logger.info("WhatsApp Web loaded successfully.")

            # Tab 2: Dashboard
            self.driver.execute_script("window.open('about:blank','_blank');")
            self.dashboard_tab = self.driver.window_handles[-1]

            return True

        except Exception as e:
            logger.error(f"Error setting up browser: {e}", exc_info=True)
            return False

    def switch_to_whatsapp(self):
        self.driver.switch_to.window(self.whatsapp_tab)

    def switch_to_dashboard(self):
        self.driver.switch_to.window(self.dashboard_tab)

    def open_chat(self, contact_name: str):
        self.switch_to_whatsapp()
        logger.info(f"Opening chat: {contact_name}")

        search_candidates = [
            (By.XPATH, "//div[@contenteditable='true' and @role='textbox']"),
            (By.CSS_SELECTOR, "div[contenteditable='true'][role='textbox']"),
        ]

        search_box = None
        for by, sel in search_candidates:
            try:
                search_box = WebDriverWait(self.driver, 30).until(EC.presence_of_element_located((by, sel)))
                if search_box:
                    break
            except Exception:
                continue
        if not search_box:
            raise RuntimeError("Search box not found")

        search_box.click()
        time.sleep(0.2)
        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)

        search_box.send_keys(contact_name)
        time.sleep(1.2)

        x_exact = f"//span[@title={repr(contact_name)}]"
        x_contains = f"//span[contains(@title, {repr(contact_name)})]"

        contact = None
        for xp in (x_exact, x_contains):
            try:
                contact = WebDriverWait(self.driver, 10).until(EC.element_to_be_clickable((By.XPATH, xp)))
                if contact:
                    contact.click()
                    break
            except Exception:
                continue

        if not contact:
            raise RuntimeError(f"Could not find chat in search results: {contact_name}")

        time.sleep(0.8)

    def capture_dashboard_screenshot_jpg(self, dash_name: str, dash_url: str) -> str:
        self.switch_to_dashboard()
        logger.info(f"Opening dashboard: {dash_url}")
        self.driver.get(dash_url)

        WebDriverWait(self.driver, 25).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        time.sleep(3)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(self.download_dir, f"{dash_name}_{ts}.png")
        self.driver.save_screenshot(png_path)

        jpg_path = os.path.join(self.download_dir, f"{dash_name}_{ts}.jpg")
        Image.open(png_path).convert("RGB").save(jpg_path, quality=90)

        logger.info(f"Saved screenshot JPG: {jpg_path}")
        return jpg_path

    def send_file_as_document_and_message(self, contact_name: str, filepath: str):
        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        time.sleep(0.6)

        if not click_document_option(self.driver):
            raise RuntimeError("Could not click Document option")

        time.sleep(0.6)

        file_input_el = get_document_file_input(self.driver)
        if not file_input_el:
            raise RuntimeError("Document file input not found")

        file_input_el.send_keys(filepath)
        logger.info("Document attached (waiting for preview)...")

        if not wait_for_send_preview(self.driver, timeout=60):
            raise RuntimeError("Preview/send button did not appear (upload may have failed)")

        time.sleep(0.7)

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent DOCUMENT to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

        send_text_message(self.driver, PORTAL_MSG)
        logger.info(f"✅ Sent portal link message to '{contact_name}'")

        time.sleep(random.uniform(2.5, 5.0))

    def run_forever(self):
        print("\n" + "=" * 70)
        print("WhatsApp Single Dashboard Bot (Hourly at :25)")
        print("=" * 70)
        print(f"Dashboard: {DASHBOARD['name']} -> {DASHBOARD['url']}")
        print(f"Groups: {GROUPS}")
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d}")
        print("=" * 70)

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        try:
            # wait until next :25 before first run
            sleep_first = seconds_until_next_run(RUN_AT_MINUTE)
            next_run = datetime.now() + timedelta(seconds=sleep_first)
            logger.info(f"First run scheduled at {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
            sleep_interruptible(sleep_first)

            cycle = 0
            while True:
                cycle += 1
                logger.info(f"========== CYCLE #{cycle} ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')}) ==========")

                filepath = self.capture_dashboard_screenshot_jpg(DASHBOARD["name"], DASHBOARD["url"])

                for group in GROUPS:
                    try:
                        self.send_file_as_document_and_message(group, filepath)
                    except Exception as e:
                        logger.error(f"Failed sending to '{group}': {e}", exc_info=True)

                logger.info(f"✅ Cycle #{cycle} completed.")

                # sleep until next :25
                sleep_secs = seconds_until_next_run(RUN_AT_MINUTE)
                next_run = datetime.now() + timedelta(seconds=sleep_secs)
                logger.info(f"Next run scheduled at {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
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
    print("python -m pip install selenium webdriver-manager pillow\n")
    WhatsAppDashboardBot().run_forever()
