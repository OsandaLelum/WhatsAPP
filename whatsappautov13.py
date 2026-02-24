import os
import sys
import io
import time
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


# -------------------- Configuration --------------------
DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads")

DASHBOARDS = [
    {"name": "ST3_Curing", "url": "http://172.20.245.28/GRIO/new.php"},
    {"name": "ST3_TBM",    "url": "http://172.20.245.28/GRIO/tbm.php"},
    {"name": "Shp_SKU",  "url": "http://172.20.245.28/grio/ShipCP.php"},
]

GROUPS_ALL = [
   
    # "ST3 Management Group",
     #"GRI ST3 MANUFACTURING", 
]

MASTER_DATA_MSG = (
    "To view master data visit Novacura portal:\n"
    "https://globalrubber-portal2.novacuracloud.net"
)

RUN_AT_MINUTE = 59

# Force WhatsApp “portrait photo” look
PORTRAIT_MODE = "crop"     # "crop" or "pad"
PORTRAIT_MAX_HEIGHT = 1600 # change if you want (e.g., 1920)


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
    now = now or datetime.now()
    target = now.replace(minute=minute, second=0, microsecond=0)
    if now >= target:
        target = (target + timedelta(hours=1)).replace(minute=minute, second=0, microsecond=0)
    return max(0, int((target - now).total_seconds()))


def force_portrait_ratio_3_4(
    src_path: str,
    out_jpg_path: str,
    rotate_if_landscape: bool = True,
    mode: str = "crop",          # "crop" or "pad"
    max_height: int | None = 1600,
    quality: int = 92,
):
    """
    Output a portrait JPEG with aspect ratio 3:4 (W:H).
    - mode="crop": center-crop to fill 3:4 (no borders)
    - mode="pad" : pad with white borders to reach 3:4 (no cropping)
    - max_height: scale down if taller than this (keeps ratio)
    """
    im = Image.open(src_path)
    im = ImageOps.exif_transpose(im)

    if im.mode != "RGB":
        im = im.convert("RGB")

    w, h = im.size

    # Rotate to portrait if landscape
    if rotate_if_landscape and w > h:
        im = im.rotate(90, expand=True)
        w, h = im.size

    target_ratio = 3 / 4  # W/H

    if mode.lower() == "crop":
        # Make image exactly 3:4 by center-cropping
        cur_ratio = w / h

        if cur_ratio > target_ratio:
            # too wide -> crop width
            new_w = int(h * target_ratio)
            left = (w - new_w) // 2
            im = im.crop((left, 0, left + new_w, h))
        else:
            # too tall -> crop height
            new_h = int(w / target_ratio)
            top = (h - new_h) // 2
            im = im.crop((0, top, w, top + new_h))

    else:  # mode == "pad"
        # Pad to 3:4 with white borders
        w, h = im.size
        desired_h = int(w * 4 / 3)
        desired_w = int(h * 3 / 4)

        if h < desired_h:
            # pad top/bottom
            pad_total = desired_h - h
            pad_top = pad_total // 2
            pad_bottom = pad_total - pad_top
            im = ImageOps.expand(im, border=(0, pad_top, 0, pad_bottom), fill=(255, 255, 255))
        elif w < desired_w:
            # pad left/right
            pad_total = desired_w - w
            pad_left = pad_total // 2
            pad_right = pad_total - pad_left
            im = ImageOps.expand(im, border=(pad_left, 0, pad_right, 0), fill=(255, 255, 255))

    # Scale down to max height if needed
    if max_height is not None:
        w, h = im.size
        if h > max_height:
            scale = max_height / h
            im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

    im.save(out_jpg_path, "JPEG", quality=quality, optimize=True)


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
    Click the exact menu item "Photos & videos".
    """
    candidates = [
        (By.XPATH, "//*[self::div or self::span][normalize-space()='Photos & videos']"),
        (By.XPATH, "//*[@role='button' or self::li][normalize-space()='Photos & videos']"),
        (By.XPATH, "//*[self::div or self::span or self::li]"
                   "[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'photos') and "
                   " contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'videos')]"),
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
    After clicking Photos & videos, WhatsApp creates/activates an <input type=file>.
    We select the best one by accept='image/*,video/*' or includes image.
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
    Wait for media preview (caption box).
    If caption appears => it's photo/video preview (not document).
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
        time.sleep(1.1)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{contact_name}']"))
        )
        contact.click()
        time.sleep(0.8)

    def capture_dashboard_screenshot(self, dash_name: str, dash_url: str) -> str:
        """
        Selenium creates PNG. Convert to portrait JPEG (3:4 aspect ratio).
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

        # Force portrait 3:4
        force_portrait_ratio_3_4(
            src_path=png_path,
            out_jpg_path=jpg_path,
            rotate_if_landscape=True,
            mode=PORTRAIT_MODE,
            max_height=PORTRAIT_MAX_HEIGHT,
            quality=92,
        )

        try:
            os.remove(png_path)
        except Exception:
            pass

        logger.info(f"Saved portrait JPEG (3:4): {jpg_path}")
        return jpg_path

    def send_file_as_photo_and_message(self, contact_name: str, filepath: str):
        """
        paperclip -> click Photos & videos -> upload -> preview -> send
        """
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

        type_caption_in_preview(self.driver, os.path.basename(filepath))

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
        print("WhatsApp Multi-Dashboard Screenshot Bot (Photos & videos) + Portal Message")
        print("=" * 70)
        print(f"Schedule: Every hour at :{RUN_AT_MINUTE:02d}")
        print(f"Dashboards: {[d['name'] for d in DASHBOARDS]}")
        print(f"Groups: {GROUPS_ALL}")
        print(f"Portrait: 3:4, mode={PORTRAIT_MODE}, max_height={PORTRAIT_MAX_HEIGHT}")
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
                    filepath = self.capture_dashboard_screenshot(d["name"], d["url"])

                    for group in GROUPS_ALL:
                        try:
                            self.send_file_as_photo_and_message(group, filepath)
                        except Exception as e:
                            logger.error(f"Failed sending '{d['name']}' to '{group}': {e}", exc_info=True)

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
