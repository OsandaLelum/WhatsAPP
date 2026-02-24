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

DASHBOARDS = [
    {"name": "ST3_Curing", "url": "http://172.20.245.28/GRIO/new.php"},
    {"name": "ST3_TBM",    "url": "http://172.20.245.28/GRIO/tbm.php"},
]

GROUPS_ALL = [
    "MeeeeeOsanda",
]

MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

RUN_AT_MINUTE = 35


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
            el = WebDriverWait(driver, 8).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            return True
        except Exception:
            continue
    return False


def click_photos_videos_option(driver) -> bool:
    """
    Click Photos & videos (not Document). This is required to send as normal photo.
    """
    candidates = [
        # Text labels
        (By.XPATH, "//*[@role='button' or self::li or self::div or self::span][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photos') and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'videos')]"),
        (By.XPATH, "//*[@role='button' or self::li][contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photo') and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'video')]"),

        # Icon-based fallbacks (varies by WhatsApp build)
        (By.CSS_SELECTOR, "span[data-icon='attach-image']"),
        (By.CSS_SELECTOR, "span[data-icon='image']"),
        (By.CSS_SELECTOR, "span[data-icon='photo-video']"),
    ]
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 8).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.2)
            el.click()
            logger.info("Clicked 'Photos & videos' option from attach menu")
            return True
        except Exception:
            continue
    logger.warning("Could not find 'Photos & videos' option")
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
            el = WebDriverWait(driver, 12).until(EC.element_to_be_clickable((by, sel)))
            if el:
                return el
        except Exception:
            continue
    return None


def get_image_file_input(driver):
    """
    Pick the <input type=file> that is for image upload.
    """
    WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']")))
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    # Prefer accept that contains image
    for inp in inputs:
        acc = (inp.get_attribute("accept") or "").lower()
        if "image" in acc:
            return inp

    return inputs[-1]


def wait_for_photo_preview_caption_box(driver, timeout: int = 25) -> bool:
    """
    Photo preview typically has a caption textbox (contenteditable role=textbox).
    Stickers usually don't show caption box.
    """
    end = time.time() + timeout
    while time.time() < end:
        try:
            driver.find_element(By.XPATH, "//div[@contenteditable='true' and @role='textbox']")
            return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def type_caption_in_preview(driver, caption: str):
    boxes = driver.find_elements(By.XPATH, "//div[@contenteditable='true' and @role='textbox']")
    if not boxes:
        return
    box = boxes[-1]
    box.click()
    time.sleep(0.2)
    box.send_keys(caption)
    time.sleep(0.2)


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
        Selenium screenshot -> SAFE JPEG (RGB, larger size). Avoids sticker-like behavior.
        """
        self.switch_to_dashboard()
        logger.info(f"Opening dashboard: {dash_url}")
        self.driver.get(dash_url)

        WebDriverWait(self.driver, 25).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        time.sleep(3)

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        png_path = os.path.join(self.download_dir, f"{dash_name}_{ts}.png")
        jpg_path = os.path.join(self.download_dir, f"{dash_name}_{ts}.jpg")

        self.driver.save_screenshot(png_path)

        im = Image.open(png_path)
        if im.mode != "RGB":
            im = im.convert("RGB")

        # Ensure it isn't tiny
        min_w, min_h = 900, 900
        if im.size[0] < min_w or im.size[1] < min_h:
            scale = max(min_w / im.size[0], min_h / im.size[1])
            new_size = (int(im.size[0] * scale), int(im.size[1] * scale))
            im = im.resize(new_size)

        im.save(jpg_path, "JPEG", quality=92, optimize=True)

        try:
            os.remove(png_path)
        except Exception:
            pass

        logger.info(f"Saved screenshot as JPEG: {jpg_path}")
        return jpg_path

    def send_file_as_photo_and_message(self, contact_name: str, filepath: str):
        """
        Sends JPEG as a normal WhatsApp PHOTO (inline preview + caption box), then sends portal link message.
        """
        # Safety: ensure it is .jpg
        if not filepath.lower().endswith((".jpg", ".jpeg")):
            raise RuntimeError(f"File is not JPG/JPEG: {filepath}")

        self.open_chat(contact_name)

        if not click_attach_button(self.driver):
            raise RuntimeError("Attach button not found")

        time.sleep(0.6)

        if not click_photos_videos_option(self.driver):
            raise RuntimeError("Could not click Photos & videos option")

        time.sleep(0.6)

        file_input_el = get_image_file_input(self.driver)
        if not file_input_el:
            raise RuntimeError("Image file input not found")

        file_input_el.send_keys(filepath)
        logger.info("Image selected (waiting for PHOTO preview)...")

        # If this fails, WhatsApp likely routed to sticker flow
        if not wait_for_photo_preview_caption_box(self.driver, timeout=25):
            raise RuntimeError("Photo preview not detected (it may be going through sticker flow).")

        # Caption helps enforce photo mode (stickers can't have captions)
        type_caption_in_preview(self.driver, f"{os.path.basename(filepath)}")

        send_btn = find_send_button(self.driver)
        if not send_btn:
            raise RuntimeError("Send button not found")

        send_btn.click()
        logger.info(f"✅ Sent PHOTO to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(2.0)

        send_text_message(self.driver, MASTER_DATA_MSG)
        logger.info(f"✅ Sent portal link message to '{contact_name}'")

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Multi-Dashboard Screenshot Bot (Send as PHOTO) + Portal Message")
        print("=" * 70)
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d} (e.g., 00:{RUN_AT_MINUTE:02d}, 01:{RUN_AT_MINUTE:02d}, ...)")
        print(f"Dashboards: {[d['name'] for d in DASHBOARDS]}")
        print(f"Groups: {GROUPS_ALL}")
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

                for d in DASHBOARDS:
                    dash_name = d["name"]
                    dash_url = d["url"]

                    filepath = self.capture_dashboard_screenshot(dash_name, dash_url)

                    for group in GROUPS_ALL:
                        try:
                            self.send_file_as_photo_and_message(group, filepath)
                        except Exception as e:
                            logger.error(f"Failed sending '{dash_name}' to '{group}': {e}", exc_info=True)

                logger.info(f"✅ Cycle #{cycle} completed.")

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
