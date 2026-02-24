import os
import sys
import io
import time
import logging
import platform
from datetime import datetime

import pyautogui
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager


# -------------------- Configuration --------------------
SCREENSHOT_INTERVAL = 2 * 60 * 60  # 2 hours
SCREENSHOTS_DIR = os.path.join(os.path.expanduser("~"), "NovacuraScreenshots")
WHATSAPP_CONTACT = "MeeeeeOsanda"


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
logger = logging.getLogger("whatsapp_bot")
logger.setLevel(logging.INFO)
logger.handlers.clear()

file_handler = logging.FileHandler("whatsapp_automation.log", encoding="utf-8")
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


def close_file_picker_if_open():
    """
    If WhatsApp opens the OS file picker, close it.
    ESC usually closes it on Windows/macOS/Linux.
    Alt+F4 is an extra Windows fallback.
    """
    try:
        time.sleep(0.25)
        pyautogui.press("esc")
        time.sleep(0.15)

        if platform.system().lower() == "windows":
            # optional extra fallback
            pyautogui.hotkey("alt", "f4")
            time.sleep(0.15)
    except Exception:
        pass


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
            time.sleep(0.15)
            el.click()
            return True
        except Exception:
            continue

    return False


def wait_for_send_button(driver, timeout: int = 25) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            driver.find_element(By.CSS_SELECTOR, "span[data-icon*='send']")
            return True
        except Exception:
            pass
        try:
            driver.find_element(By.XPATH, "//*[contains(@aria-label,'Send') or contains(@title,'Send')]")
            return True
        except Exception:
            pass
        time.sleep(0.3)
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
            el = WebDriverWait(driver, 8).until(EC.element_to_be_clickable((by, sel)))
            if el:
                return el
        except Exception:
            continue
    return None


def pick_document_file_input(driver):
    """
    WhatsApp has multiple hidden input[type=file] elements:
    - media (image/video)
    - document (*/* or empty accept)
    We choose the most likely DOCUMENT input.
    """
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    def score(inp):
        acc = (inp.get_attribute("accept") or "").lower()
        multiple = bool(inp.get_attribute("multiple"))
        s = 0
        # Document inputs: accept empty or */*
        if acc == "" or "*/*" in acc:
            s += 10
        # Media inputs: image/video
        if "image" in acc or "video" in acc:
            s -= 10
        if multiple:
            s += 1
        return s

    inputs_sorted = sorted(inputs, key=score, reverse=True)
    return inputs_sorted[0] if inputs_sorted else None


# -------------------- Bot --------------------
class WhatsAppScreenshotBot:
    def __init__(self):
        self.screenshots_dir = SCREENSHOTS_DIR
        self.contact_name = WHATSAPP_CONTACT
        self.driver = None

        os.makedirs(self.screenshots_dir, exist_ok=True)
        logger.info(f"Screenshots directory: {self.screenshots_dir}")

    def take_screenshot(self) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"novacura_screenshot_{timestamp}.png"
        filepath = os.path.join(self.screenshots_dir, filename)

        shot = pyautogui.screenshot()
        shot = shot.convert("RGB")
        shot.save(filepath, "PNG", optimize=True)

        logger.info(f"Screenshot saved: {filepath}")
        return filepath

    def setup_whatsapp(self) -> bool:
        try:
            logger.info("Setting up Chrome...")

            user_data_dir = os.path.join(os.path.expanduser("~"), "whatsapp_chrome_data")
            os.makedirs(user_data_dir, exist_ok=True)

            chrome_options = Options()
            chrome_options.add_argument(f"--user-data-dir={user_data_dir}")
            chrome_options.add_argument("--start-maximized")
            chrome_options.add_argument("--disable-gpu")
            chrome_options.add_argument("--disable-extensions")
            chrome_options.add_experimental_option("excludeSwitches", ["enable-logging", "enable-automation"])
            chrome_options.add_experimental_option("useAutomationExtension", False)

            service = Service(ChromeDriverManager().install())
            self.driver = webdriver.Chrome(service=service, options=chrome_options)

            logger.info("Loading WhatsApp Web...")
            self.driver.get("https://web.whatsapp.com")

            print("\n" + "=" * 70)
            print("IMPORTANT: If you see a QR code, scan it with your phone now!")
            print("WhatsApp → Settings → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            # Search box appears after login
            WebDriverWait(self.driver, 180).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )

            logger.info("WhatsApp Web loaded successfully.")
            time.sleep(1.5)
            return True

        except Exception as e:
            logger.error(f"Error setting up WhatsApp: {e}", exc_info=True)
            return False

    def open_chat(self):
        search_box = WebDriverWait(self.driver, 30).until(
            EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
        )
        search_box.click()
        time.sleep(0.2)

        search_box.send_keys(Keys.CONTROL, "a")
        search_box.send_keys(Keys.BACKSPACE)
        time.sleep(0.1)

        search_box.send_keys(self.contact_name)
        time.sleep(0.9)

        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{self.contact_name}']"))
        )
        contact.click()
        time.sleep(0.9)

    def send_png_as_document(self, filepath: str):
        """
        Send PNG as DOCUMENT (original file).
        Avoid OS file picker by sending to hidden document file input.
        """
        try:
            logger.info(f"Sending PNG as DOCUMENT to: {self.contact_name}")
            self.open_chat()

            # Click attach
            if not click_attach_button(self.driver):
                raise RuntimeError("Attach button not found")

            # Sometimes clicking attach opens a picker — close it
            close_file_picker_if_open()

            # Give WhatsApp a moment to render inputs
            time.sleep(0.5)

            # Find the DOCUMENT file input
            file_input = pick_document_file_input(self.driver)
            if not file_input:
                raise RuntimeError("No file input found (WhatsApp DOM changed)")

            # Send file path (this should NOT open File Manager)
            file_input.send_keys(filepath)
            logger.info("File path sent to file input. Waiting for send button/preview...")

            # If WhatsApp still opened file manager, close it and continue
            close_file_picker_if_open()

            if not wait_for_send_button(self.driver, timeout=35):
                logger.warning("Send/preview not detected in time; trying to click Send anyway...")

            time.sleep(0.6)

            send_btn = find_send_button(self.driver)
            if not send_btn:
                raise RuntimeError("Send button not found (UI changed).")

            send_btn.click()
            logger.info(f"Sent as DOCUMENT: {os.path.basename(filepath)}")
            time.sleep(1.8)

        except Exception as e:
            logger.error(f"Failed to send PNG as document: {e}", exc_info=True)
            raise

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Screenshot Bot - SEND ORIGINAL PNG AS DOCUMENT")
        print("=" * 70)
        print(f"Screenshots Directory: {self.screenshots_dir}")
        print(f"Interval: Every {SCREENSHOT_INTERVAL // 3600} hours")
        print(f"Target Contact: {self.contact_name}")
        print("Mode: DOCUMENT (original PNG file)")
        print("=" * 70)

        if not self.setup_whatsapp():
            logger.error("Failed to setup WhatsApp. Exiting...")
            safe_input("\nPress Enter to exit...")
            return

        screenshot_count = 0
        try:
            while True:
                screenshot_count += 1
                logger.info(f"[Screenshot #{screenshot_count}] Taking screenshot...")
                path = self.take_screenshot()

                self.send_png_as_document(path)

                next_time = datetime.now().timestamp() + SCREENSHOT_INTERVAL
                next_time_str = datetime.fromtimestamp(next_time).strftime("%Y-%m-%d %H:%M:%S")
                logger.info(f"Next screenshot at: {next_time_str}")
                logger.info("Waiting...")
                sleep_interruptible(SCREENSHOT_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Bot stopped by user (Ctrl+C).")
            logger.info(f"Total screenshots taken: {screenshot_count}")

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
    print("WhatsApp Automated Screenshot Sender - ORIGINAL PNG DOCUMENT MODE")
    print("=" * 70)
    print("Install requirements:")
    print("python -m pip install pyautogui selenium webdriver-manager pillow")
    print("=" * 70)

    bot = WhatsAppScreenshotBot()
    bot.run()
