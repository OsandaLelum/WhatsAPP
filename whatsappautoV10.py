import os
import sys
import io
import time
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

# DASHBOARDS: add as many as you want
DASHBOARDS = [
    {"name": "ST3_Curing", "url": "http://172.20.245.28/GRIO/new.php"},
    {"name": "ST3_TBM",    "url": "http://172.20.245.28/GRIO/tbm.php"},
]

# Send ALL dashboards to ALL groups
GROUPS_ALL = [
    "MeeeeeOsanda",
    "GRI ST3 MANUFACTURING",
    "ST3 Management Group",
]

# After each picture send, also send this normal message
MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

# Run schedule: every hour at :23 (00:23, 01:23, 02:23, ...)
RUN_AT_MINUTE = 10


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
            el = WebDriverWait(driver, 6).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            return True
        except Exception:
            continue
    return False


def click_photo_video_option(driver) -> bool:
    """
    Click the Photo/Video option so WhatsApp sends the file as an inline picture (not document).
    """
    candidates = [
        (By.XPATH, "//*[self::span or self::div][contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photo')]"),
        (By.XPATH, "//*[self::span or self::div][contains(translate(text(),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'video')]"),
        (By.XPATH, "//*[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photo')]"),
        (By.XPATH, "//*[@role='button'][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'video')]"),
        (By.XPATH, "//li[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photo')]"),
        (By.XPATH, "//li[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'video')]"),
        (By.CSS_SELECTOR, "span[data-icon='attach-image']"),
        (By.CSS_SELECTOR, "span[data-icon='image']"),
        (By.CSS_SELECTOR, "span[data-icon='photo-video']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 7).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked 'Photo/Video' option from attach menu")
            return True
        except Exception:
            continue
    logger.warning("Could not find 'Photo/Video' option")
    return False


def wait_for_preview(driver, timeout: int = 35) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        # send icon appears on preview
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
    return None


def get_image_file_input(driver):
    WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    # Prefer inputs that accept images
    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc:
            return inp

    # fallback
    return inputs[-1]


def send_text_message(driver, message: str):
    """
    Send a normal text message in the currently opened WhatsApp chat.
    """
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

    # Clear draft
    box.send_keys(Keys.CONTROL, "a")
    box.send_keys(Keys.BACKSPACE)
    time.sleep(0.1)

    # Multi-line type
    for i, line in enumerate(message.split("\n")):
        if i > 0:
            box.send_keys(Keys.SHIFT, Keys.ENTER)
        box.send_keys(line)

    time.sleep(0.2)
    box.send_keys(Keys.ENTER)
    time.sleep(0.6)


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

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            # Tab 1: WhatsApp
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

        search_box = WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
        )
        search_box.click()
        time.sleep(0.3)

        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.2)

        search_box.send_keys(contact_name)
        time.sleep(1.3)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{contact_name}']"))
        )
        contact.click()
        time.sleep(0.8)

    def capture_dashboard_screenshot(self, dash_name: str, dash_url: str) -> str:
        """
        Selenium saves PNG; we convert to JPG so WhatsApp can send as inline photo.
        """
        self.switch_to_dashboard()
        logger.info(f"Opening dashboard: {dash_url}")
        self.driver.get(dash_url)

        WebDriverWait(self.driver, 25).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        time.sleep(3)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_name = f"{dash_name}_{ts}.png"
        jpg_name = f"{dash_name}_{ts}.jpg"

        png_path = os.path.join(self.download_dir, png_name)
        jpg_path = os.path.join(self.download_dir, jpg_name)

        self.driver.save_screenshot(png_path)

        # Convert PNG -> JPG (white background)
        im = Image.open(png_path).convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        bg.save(jpg_path, "JPEG", quality=90, optimize=True)

        try:
            os.remove(png_path)
        except Exception:
            pass

        logger.info(f"Saved screenshot as JPEG: {jpg_path}")
        return jpg_path

    def send_file_as_picture_and_message(self, contact_name: str, filepath: str):
        """
        Sends the JPG as a Photo/Video (inline picture), then sends the portal link message.
        """
        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        time.sleep(0.6)

        if not click_photo_video_option(self.driver):
            raise RuntimeError("Could not click Photo/Video option")

        time.sleep(0.6)

        file_input_el = get_image_file_input(self.driver)
        if not file_input_el:
            raise RuntimeError("Image file input not found")

        file_input_el.send_keys(filepath)
        logger.info("Image attached (waiting for preview)...")

        wait_for_preview(self.driver, timeout=45)
        time.sleep(0.7)

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent PICTURE to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

        send_text_message(self.driver, MASTER_DATA_MSG)
        logger.info(f"✅ Sent portal link message to '{contact_name}'")

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Multi-Dashboard Screenshot Bot (Send as PICTURE) + Portal Message")
        print("=" * 70)
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d} (e.g., 00:{RUN_AT_MINUTE:02d}, 01:{RUN_AT_MINUTE:02d}, ...)")
        print(f"Dashboards: {[d['name'] for d in DASHBOARDS]}")
        print(f"Groups: {GROUPS_ALL}")
        print("=" * 70)

        if not self.setup_browser():
            logger.error("Failed to setup browser. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        # OPTIONAL: wait until next HH:RUN_AT_MINUTE before first run
        sleep_first = seconds_until_next_run(RUN_AT_MINUTE)
        next_run = datetime.now() + timedelta(seconds=sleep_first)
        logger.info(f"First run scheduled at :{RUN_AT_MINUTE:02d} -> {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
        sleep_interruptible(sleep_first)

        cycle = 0
        try:
            while True:
                cycle += 1
                logger.info(f"========== CYCLE #{cycle} ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')}) ==========")

                for d in DASHBOARDS:
                    dash_name = d["name"]
                    dash_url = d["url"]

                    # 1) screenshot once (JPG)
                    filepath = self.capture_dashboard_screenshot(dash_name, dash_url)

                    # 2) send to all groups as PICTURE + message
                    for group in GROUPS_ALL:
                        try:
                            self.send_file_as_picture_and_message(group, filepath)
                        except Exception as e:
                            logger.error(f"Failed sending '{dash_name}' to '{group}': {e}", exc_info=True)

                logger.info(f"✅ Cycle #{cycle} completed.")

                # Sleep until next HH:RUN_AT_MINUTE:00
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
    print("python -m pip install selenium webdriver-manager pillow\n")
    bot = WhatsAppDashboardBot()
    bot.run()
