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
SCREENSHOT_INTERVAL = 1 * 60   # 2 hours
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
    for _ in range(int(total_seconds)):
        time.sleep(1)


def close_file_picker_if_open():
    """Close OS file picker (Windows/macOS/Linux)."""
    try:
        time.sleep(0.2)
        pyautogui.press("esc")
        time.sleep(0.15)
        if platform.system().lower() == "windows":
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
        (By.XPATH, "//button[contains(@aria-label,'Attach') or contains(@aria-label,'attach')]"),
        (By.XPATH, "//*[@title='Attach']"),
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


def wait_for_send_button(driver, timeout: int = 30) -> bool:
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
        (By.CSS_SELECTOR, "span[data-icon*='send']"),
        (By.XPATH, "//button[@aria-label='Send']"),
        (By.XPATH, "//button[contains(@aria-label,'Send')]"),
        (By.XPATH, "//div[@role='button' and (contains(@aria-label,'Send') or contains(@title,'Send'))]"),
    ]
    for by, sel in selectors:
        try:
            return WebDriverWait(driver, 8).until(EC.element_to_be_clickable((by, sel)))
        except Exception:
            continue
    return None


def find_document_file_input(driver):
    """
    The IMPORTANT part:
    Find the Document option container, then grab its associated <input type='file'>.
    This avoids accidentally using sticker/media file inputs.
    """
    # Try to locate the Document option/button in the attach menu
    doc_option_candidates = [
        # English + generic
        (By.XPATH, "//*[@role='button' and .//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]]"),
        (By.XPATH, "//*[@role='button' and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document')]"),
        # Some builds use aria-label
        (By.XPATH, "//*[@role='button' and (contains(@aria-label,'Document') or contains(@aria-label,'document'))]"),
    ]

    doc_el = None
    for by, sel in doc_option_candidates:
        try:
            doc_el = WebDriverWait(driver, 6).until(EC.presence_of_element_located((by, sel)))
            if doc_el:
                break
        except Exception:
            continue

    # If we found the Document option, try to locate a file input near it
    if doc_el:
        # Many times the input is inside the button or very close in the DOM
        near_input_candidates = [
            (By.XPATH, ".//input[@type='file']"),
            (By.XPATH, "./following::input[@type='file'][1]"),
            (By.XPATH, "./preceding::input[@type='file'][1]"),
        ]
        for by, rel in near_input_candidates:
            try:
                inp = doc_el.find_element(by, rel)
                if inp:
                    return inp
            except Exception:
                continue

    # Fallback: choose the best file input by accept attribute (DOCUMENT is usually */* or empty)
    inputs = driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
    if not inputs:
        return None

    def score(inp):
        acc = (inp.get_attribute("accept") or "").lower()
        s = 0
        if acc == "" or "*/*" in acc:
            s += 10
        if "image" in acc or "video" in acc:
            s -= 10
        return s

    inputs_sorted = sorted(inputs, key=score, reverse=True)
    return inputs_sorted[0] if inputs_sorted else None


def looks_like_document_preview(driver) -> bool:
    """
    Try to confirm we're in DOCUMENT preview (filename shown).
    Not perfect, but helps detect sticker/media flow.
    """
    checks = [
        (By.XPATH, "//*[contains(@title,'.png') or contains(@title,'.PNG')]"),
        (By.XPATH, "//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'.png')]"),
    ]
    for by, sel in checks:
        try:
            driver.find_element(by, sel)
            return True
        except Exception:
            pass
    return False


# -------------------- Bot --------------------
class WhatsAppScreenshotBot:
    def __init__(self):
        self.screenshots_dir = SCREENSHOTS_DIR
        self.contact_name = WHATSAPP_CONTACT
        self.driver = None

        os.makedirs(self.screenshots_dir, exist_ok=True)
        logger.info(f"Screenshots directory: {self.screenshots_dir}")

    def take_screenshot(self) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"novacura_screenshot_{ts}.png"
        filepath = os.path.join(self.screenshots_dir, filename)

        img = pyautogui.screenshot()
        img = img.convert("RGB")
        img.save(filepath, "PNG", optimize=True)

        logger.info(f"Screenshot saved: {filepath}")
        return filepath

    def setup_whatsapp(self) -> bool:
        try:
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

            self.driver.get("https://web.whatsapp.com")

            print("\n" + "=" * 70)
            print("If you see QR code: WhatsApp → Linked Devices → Link a Device")
            print("=" * 70 + "\n")

            WebDriverWait(self.driver, 180).until(
                EC.presence_of_element_located((By.XPATH, "//div[@contenteditable='true'][@data-tab='3']"))
            )
            logger.info("WhatsApp Web loaded successfully.")
            time.sleep(1.2)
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
        time.sleep(0.8)

    def send_png_as_document(self, filepath: str):
        try:
            logger.info(f"Sending PNG as DOCUMENT to: {self.contact_name}")
            self.open_chat()

            # Click attach
            if not click_attach_button(self.driver):
                raise RuntimeError("Attach button not found")

            # If OS picker opened, close it
            close_file_picker_if_open()
            time.sleep(0.6)

            # Find document-specific input
            doc_input = find_document_file_input(self.driver)
            if not doc_input:
                raise RuntimeError("Document file input not found (WhatsApp DOM changed)")

            # Upload file (should not open file manager)
            doc_input.send_keys(filepath)
            time.sleep(0.4)

            # If picker popped anyway, close it
            close_file_picker_if_open()

            # Wait for send UI
            if not wait_for_send_button(self.driver, timeout=35):
                logger.warning("Send button not detected fast; continuing anyway...")

            # Extra check: if it doesn't look like a document preview, it may still be using media/sticker flow
            if not looks_like_document_preview(self.driver):
                logger.warning("Preview doesn't look like document (.png filename not detected). Still trying to send...")

            send_btn = find_send_button(self.driver)
            if not send_btn:
                raise RuntimeError("Send button not found")

            send_btn.click()
            logger.info(f"Sent: {os.path.basename(filepath)} (DOCUMENT mode)")
            time.sleep(1.8)

        except Exception as e:
            logger.error(f"Failed to send PNG as document: {e}", exc_info=True)
            raise

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Screenshot Bot - ORIGINAL PNG AS DOCUMENT")
        print("=" * 70)
        print(f"Directory: {self.screenshots_dir}")
        print(f"Interval: {SCREENSHOT_INTERVAL // 3600} hours")
        print(f"Contact: {self.contact_name}")
        print("=" * 70)

        if not self.setup_whatsapp():
            safe_input("\nPress Enter to exit...")
            return

        count = 0
        try:
            while True:
                count += 1
                logger.info(f"[#{count}] Taking screenshot...")
                path = self.take_screenshot()
                self.send_png_as_document(path)

                next_time = datetime.fromtimestamp(time.time() + SCREENSHOT_INTERVAL).strftime("%Y-%m-%d %H:%M:%S")
                logger.info(f"Next screenshot at: {next_time}")
                sleep_interruptible(SCREENSHOT_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Stopped (Ctrl+C).")

        finally:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    pass
            safe_input("\nPress Enter to exit...")


if __name__ == "__main__":
    bot = WhatsAppScreenshotBot()
    bot.run()
