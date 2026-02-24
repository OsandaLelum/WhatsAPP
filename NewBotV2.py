import os
import io
import sys
import time
import math
import logging
from datetime import datetime, timedelta

from PIL import Image, ImageOps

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

DASHBOARDS = [
    {"name": "ST3_Curing", "url": "http://172.20.245.28/GRIO/new.php"},
    {"name": "ST3_TBM",    "url": "http://172.20.245.28/GRIO/tbm.php"},
    {"name": "Shp_SKU",    "url": "http://172.20.245.28/grio/ShipCP2.php"},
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

RUN_AT_MINUTE = 8
WAIT_LOGIN_SECONDS = 120

# Screenshot quality settings (tune if needed)
VIEWPORT_W = 2200
VIEWPORT_H = 1100
ZOOM = 1.35          # bigger text in capture
JPG_QUALITY = 92     # 85-95 recommended
PAGE_LOAD_WAIT = 3   # seconds after page load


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
logger = logging.getLogger("whatsapp_fullpage_jpg_bot")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_fullpage_jpg_bot.log", encoding="utf-8")
file_handler.setLevel(logging.INFO)
file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

console_handler = logging.StreamHandler(stream=sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# ===================== HELPERS =====================
def safe_input(prompt: str = "") -> str:
    try:
        return input(prompt)
    except EOFError:
        return ""


def sleep_interruptible(total_seconds: int):
    for _ in range(int(total_seconds)):
        time.sleep(1)


def seconds_until_next_run(minute: int = RUN_AT_MINUTE, now: datetime | None = None) -> int:
    now = now or datetime.now()
    target = now.replace(minute=minute, second=0, microsecond=0)
    if now >= target:
        target = (target + timedelta(hours=1)).replace(minute=minute, second=0, microsecond=0)
    return max(0, int((target - now).total_seconds()))


def capture_fullpage_jpg_stitch(
    driver,
    url: str,
    out_jpg_path: str,
    viewport_w: int = 1920,
    viewport_h: int = 1080,
    zoom: float = 1.25,
    quality: int = 92,
    wait_after_load: int = 3,
):
    """
    Full page capture by scrolling and stitching into ONE tall JPG.
    Best for WhatsApp zoom/readability.
    """
    driver.get(url)
    WebDriverWait(driver, 30).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    time.sleep(wait_after_load)

    # apply zoom for bigger text
    try:
        driver.execute_script(f"document.body.style.zoom='{zoom}';")
        time.sleep(0.5)
    except Exception:
        pass

    driver.set_window_size(viewport_w, viewport_h)
    time.sleep(0.6)

    total_height = driver.execute_script(
        "return Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);"
    )
    total_height = int(total_height)

    steps = int(math.ceil(total_height / viewport_h))
    images = []

    for i in range(steps):
        y = i * viewport_h
        driver.execute_script(f"window.scrollTo(0, {y});")
        time.sleep(0.25)
        png = driver.get_screenshot_as_png()
        im = Image.open(io.BytesIO(png))
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        images.append(im)

    stitched = Image.new("RGB", (viewport_w, steps * viewport_h), (255, 255, 255))
    y_offset = 0
    for im in images:
        stitched.paste(im, (0, y_offset))
        y_offset += viewport_h

    stitched = stitched.crop((0, 0, viewport_w, total_height))
    stitched.save(out_jpg_path, "JPEG", quality=quality, optimize=True)
    return out_jpg_path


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
        (By.XPATH, "//button[@aria-label='Send']"),
        (By.XPATH, "//button[contains(@aria-label,'Send')]"),
        (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Send') or contains(@title,'Send'))]"),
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
class WhatsAppFullPageJpgBot:
    def __init__(self):
        self.download_dir = DOWNLOAD_DIR
        self.driver = None
        self.whatsapp_tab = None
        self.dashboard_tab = None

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
        time.sleep(1.0)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{contact_name}']"))
        )
        contact.click()
        time.sleep(0.8)

    def capture_dashboard_full_jpg(self, dash_name: str, dash_url: str) -> str:
        self.switch_to_dashboard()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_jpg = os.path.join(self.download_dir, f"{dash_name}_{ts}.jpg")

        capture_fullpage_jpg_stitch(
            driver=self.driver,
            url=dash_url,
            out_jpg_path=out_jpg,
            viewport_w=VIEWPORT_W,
            viewport_h=VIEWPORT_H,
            zoom=ZOOM,
            quality=JPG_QUALITY,
            wait_after_load=PAGE_LOAD_WAIT,
        )

        logger.info(f"Saved FULL JPG: {out_jpg}")
        return out_jpg

    def send_document_and_messages(self, contact_name: str, filepath: str, caption: str):
        """
        Send JPG as DOCUMENT for best quality (no WhatsApp compression).
        Then send caption + portal link.
        """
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
        logger.info(f"✅ Sent JPG DOCUMENT to '{contact_name}': {os.path.basename(filepath)}")
        time.sleep(1.6)

        send_text_message(self.driver, caption)
        time.sleep(0.4)

        send_text_message(self.driver, MASTER_DATA_MSG)
        logger.info(f"✅ Sent portal link message to '{contact_name}'")

    def run_once(self):
        for d in DASHBOARDS:
            try:
                jpg_path = self.capture_dashboard_full_jpg(d["name"], d["url"])
            except Exception as e:
                logger.error(f"❌ Capture failed for {d['name']}: {e}", exc_info=True)
                continue

            caption = f"📊 {d['name']} Dashboard - {datetime.now().strftime('%Y-%m-%d %H:%M')}"
            for group in GROUPS_ALL:
                try:
                    self.send_document_and_messages(group, jpg_path, caption)
                except Exception as e:
                    logger.error(f"❌ Send failed to '{group}' ({d['name']}): {e}", exc_info=True)

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Full Dashboard Bot (Full Height JPG via Stitch + Send as Document)")
        print("=" * 70)
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d}")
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
    print("python -m pip install selenium webdriver-manager pillow\n")
    bot = WhatsAppFullPageJpgBot()
    bot.run()
