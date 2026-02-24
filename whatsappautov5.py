import os
import sys
import io
import time
import logging
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager


# -------------------- Configuration --------------------
# Every 1 minute (change to 2 * 60 * 60 for 2 hours)
SCREENSHOT_INTERVAL = 1 * 60

WHATSAPP_CONTACT = "MeeeeeOsanda"  # Change to your WhatsApp group/contact name
DASHBOARD_URL = "http://172.20.245.28/GRIO/new.php"

# Save screenshots here (Downloads by default)
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads")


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


def click_attach_button(driver) -> bool:
    """Try many selectors for WhatsApp attach button."""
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
            el = WebDriverWait(driver, 6).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            return True
        except Exception:
            continue

    try:
        footer = WebDriverWait(driver, 6).until(EC.presence_of_element_located((By.CSS_SELECTOR, "footer")))
        footer.click()
        time.sleep(0.4)
    except Exception:
        pass

    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((by, sel)))
            el.click()
            return True
        except Exception:
            continue

    return False


def click_document_option(driver) -> bool:
    """Click the 'Document' option from the attach menu."""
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
            el = WebDriverWait(driver, 5).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked 'Document' option from attach menu")
            return True
        except Exception:
            continue

    logger.warning("Could not find 'Document' option, will try generic file input")
    return False


def wait_for_preview(driver, timeout: int = 35) -> bool:
    """Wait for media preview to appear after selecting a file."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            driver.find_element(By.CSS_SELECTOR, "span[data-icon*='send']")
            return True
        except Exception:
            pass
        try:
            driver.find_element(By.XPATH, "//*[contains(@aria-label,'Send')]")
            return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def find_send_button(driver):
    """Find a clickable Send button."""
    selectors = [
        (By.CSS_SELECTOR, "span[data-icon='send']"),
        (By.CSS_SELECTOR, "span[data-icon='send-light']"),
        (By.CSS_SELECTOR, "span[data-icon='send-filled']"),
        (By.CSS_SELECTOR, "span[data-icon*='send']"),
        (By.XPATH, "//button[@aria-label='Send']"),
        (By.XPATH, "//button[contains(@aria-label,'Send')]"),
        (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Send') or contains(@title,'Send'))]"),
        (By.XPATH, "//*[@data-icon='send']"),
        (By.XPATH, "//*[contains(@data-icon,'send')]"),
    ]

    for by, sel in selectors:
        try:
            el = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((by, sel)))
            if el:
                return el
        except Exception:
            continue

    try:
        icons = driver.find_elements(By.CSS_SELECTOR, "span[data-icon]")
        for icon in icons:
            di = (icon.get_attribute("data-icon") or "").lower()
            if "send" in di:
                try:
                    icon.click()
                    return icon
                except Exception:
                    continue
    except Exception:
        pass

    return None


# -------------------- Bot --------------------
class WhatsAppDashboardBot:
    def __init__(self):
        self.contact_name = WHATSAPP_CONTACT
        self.dashboard_url = DASHBOARD_URL
        self.download_dir = DOWNLOAD_DIR
        self.driver = None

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

            logger.info("Installing/updating ChromeDriver...")
            service = Service(ChromeDriverManager().install())

            logger.info("Starting Chrome browser...")
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            logger.info("Loading WhatsApp Web...")
            self.driver.get("https://web.whatsapp.com")

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            WebDriverWait(self.driver, 120).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )

            logger.info("WhatsApp Web loaded successfully.")
            time.sleep(2)
            return True

        except Exception as e:
            logger.error(f"Error setting up browser: {e}", exc_info=True)
            return False

    def open_chat(self):
        """Open the WhatsApp chat/group."""
        logger.info(f"Opening chat: {self.contact_name}")

        search_box = WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
        )
        search_box.click()
        time.sleep(0.3)

        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)

        search_box.send_keys(self.contact_name)
        time.sleep(1.5)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{self.contact_name}']"))
        )
        contact.click()
        time.sleep(1.0)

        logger.info(f"Chat opened: {self.contact_name}")

    def capture_dashboard_screenshot_local(self) -> str:
        """
        Open dashboard in the SAME tab, take screenshot, save locally.
        """
        logger.info(f"Opening dashboard (same tab): {self.dashboard_url}")
        self.driver.get(self.dashboard_url)

        WebDriverWait(self.driver, 20).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )
        time.sleep(2)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"ST3_Curing_{ts}.png"
        filepath = os.path.join(self.download_dir, filename)

        self.driver.save_screenshot(filepath)
        logger.info(f"Dashboard screenshot saved locally: {filepath}")

        return filepath

    def send_file_as_document(self, filepath: str):
        """Send file as a DOCUMENT to WhatsApp."""
        try:
            logger.info(f"Sending file as DOCUMENT to: {self.contact_name}")
            self.open_chat()

            if not click_attach_button(self.driver):
                raise RuntimeError("Attach button not found")

            time.sleep(0.8)

            click_document_option(self.driver)
            time.sleep(0.6)

            file_input_el = None
            try:
                file_input_el = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']"))
                )
            except Exception:
                pass

            if not file_input_el:
                try:
                    file_input_el = WebDriverWait(self.driver, 5).until(
                        EC.presence_of_element_located((By.XPATH, "//input[@type='file']"))
                    )
                except Exception:
                    pass

            if not file_input_el:
                raise RuntimeError("File input not found after clicking Document")

            file_input_el.send_keys(filepath)
            logger.info("Document attached (waiting for preview)...")

            if not wait_for_preview(self.driver, timeout=45):
                logger.warning("Preview not detected in time; attempting to find Send anyway...")

            time.sleep(1.0)

            send_btn = find_send_button(self.driver)
            if not send_btn:
                raise RuntimeError("Send button not found (UI changed).")

            send_btn.click()
            logger.info(f"File sent as DOCUMENT: {os.path.basename(filepath)}")
            time.sleep(2.0)

        except Exception as e:
            logger.error(f"Failed to send as document: {e}", exc_info=True)
            raise

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Dashboard Screenshot Bot (Local Screenshot + Send)")
        print("=" * 70)
        print(f"Dashboard URL: {self.dashboard_url}")
        print(f"Interval: Every {SCREENSHOT_INTERVAL} seconds")
        print(f"Target Contact/Group: {self.contact_name}")
        print(f"Save folder: {self.download_dir}")
        print("=" * 70)

        logger.info("Starting WhatsApp Dashboard Bot...")
        logger.info(f"Dashboard URL: {self.dashboard_url}")
        logger.info(f"Interval: {SCREENSHOT_INTERVAL} seconds.")
        logger.info(f"Target contact/group: {self.contact_name}")

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        screenshot_count = 0
        try:
            while True:
                try:
                    screenshot_count += 1
                    logger.info(f"[Screenshot #{screenshot_count}] Capturing dashboard screenshot...")

                    # 1) Open dashboard and save screenshot locally
                    filepath = self.capture_dashboard_screenshot_local()

                    # 2) Go back to WhatsApp and send ASAP
                    logger.info("Returning to WhatsApp Web...")
                    self.driver.get("https://web.whatsapp.com")

                    WebDriverWait(self.driver, 120).until(
                        EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
                    )

                    self.send_file_as_document(filepath)

                    # Optional cleanup
                    try:
                        os.remove(filepath)
                        logger.info(f"Cleaned up: {filepath}")
                    except Exception:
                        pass

                    next_time = datetime.now().timestamp() + SCREENSHOT_INTERVAL
                    next_time_str = datetime.fromtimestamp(next_time).strftime("%Y-%m-%d %H:%M:%S")
                    logger.info(f"✅ Screenshot #{screenshot_count} sent successfully!")
                    logger.info(f"Next screenshot at: {next_time_str}")
                    logger.info("Waiting...")
                    sleep_interruptible(SCREENSHOT_INTERVAL)

                except Exception as e:
                    logger.error(f"Error in screenshot cycle: {e}", exc_info=True)
                    logger.info("Will retry in 5 minutes...")
                    time.sleep(300)

                    # If browser died, reconnect
                    try:
                        _ = self.driver.current_url
                    except Exception:
                        logger.warning("Browser connection lost. Reconnecting...")
                        if not self.setup_browser():
                            logger.error("Failed to reconnect browser. Exiting...")
                            break

        except KeyboardInterrupt:
            logger.info("Bot stopped by user (Ctrl+C).")
            logger.info(f"Total screenshots sent: {screenshot_count}")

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
    print("\n" + "=" * 70)
    print("WhatsApp Dashboard Screenshot Automation")
    print("=" * 70)
    print("This captures a local screenshot (no dashboard download button) and sends via WhatsApp")
    print("\nInstall requirements:")
    print("python -m pip install selenium webdriver-manager")
    print("\nBefore running:")
    print("1. Edit DASHBOARD_URL in the script")
    print("2. Edit WHATSAPP_CONTACT to your group/contact name")
    print("3. Set SCREENSHOT_INTERVAL as needed")
    print("=" * 70)

    bot = WhatsAppDashboardBot()
    bot.run()
