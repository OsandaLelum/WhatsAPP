import os
import sys
import io
import time
import logging
from datetime import datetime
from pathlib import Path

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
WHATSAPP_CONTACT = "MeeeeeOsanda"  # Change to your WhatsApp group name

# IMPORTANT: Set your dashboard URL here
DASHBOARD_URL = "http://172.20.245.28/GRIO/new.php"

# Download folder (Chrome default)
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


def get_latest_download(download_dir: str, pattern: str = "ST3_Curing_*.png", timeout: int = 30) -> str:
    """
    Wait for and return the most recently downloaded file matching the pattern.
    """
    start_time = time.time()
    latest_file = None
    
    while time.time() - start_time < timeout:
        try:
            files = list(Path(download_dir).glob(pattern))
            if files:
                # Get the most recent file
                latest_file = max(files, key=lambda p: p.stat().st_mtime)
                
                # Check if file is fully downloaded (not .crdownload or .tmp)
                if latest_file.suffix.lower() == '.png':
                    # Wait a bit more to ensure download is complete
                    time.sleep(1)
                    return str(latest_file)
        except Exception as e:
            logger.debug(f"Waiting for download: {e}")
        
        time.sleep(0.5)
    
    if latest_file:
        return str(latest_file)
    
    raise TimeoutError(f"No file matching {pattern} found in {download_dir} after {timeout}s")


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
            el = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((by, sel)))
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
            el = WebDriverWait(driver, 8).until(EC.element_to_be_clickable((by, sel)))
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

    def click_dashboard_screenshot_button(self) -> str:
        """
        Navigate to dashboard and click the 'Download Screenshot' button.
        Returns the path to the downloaded file.
        """
        try:
            # Open dashboard in a new tab to keep WhatsApp tab alive
            logger.info(f"Opening new tab for dashboard: {self.dashboard_url}")
            
            # Store the original WhatsApp window handle
            whatsapp_window = self.driver.current_window_handle
            
            # Open new tab with JavaScript
            self.driver.execute_script("window.open('');")
            
            # Switch to the new tab
            all_windows = self.driver.window_handles
            dashboard_window = [w for w in all_windows if w != whatsapp_window][0]
            self.driver.switch_to.window(dashboard_window)
            
            # Load dashboard
            logger.info(f"Loading dashboard: {self.dashboard_url}")
            self.driver.get(self.dashboard_url)
            
            # Wait for page to load
            time.sleep(5)
            
            # Wait for the screenshot button to be present
            # The button has id="btnShot" in your PHP code
            logger.info("Looking for screenshot button...")
            screenshot_btn = WebDriverWait(self.driver, 15).until(
                EC.element_to_be_clickable((By.ID, "btnShot"))
            )
            
            logger.info("Clicking screenshot button...")
            screenshot_btn.click()
            
            # Wait a moment for the screenshot generation
            time.sleep(3)
            
            # Find the downloaded file
            logger.info("Waiting for download to complete...")
            downloaded_file = get_latest_download(
                self.download_dir, 
                pattern="ST3_Curing_*.png",
                timeout=30
            )
            
            logger.info(f"Screenshot downloaded: {downloaded_file}")
            
            # Close the dashboard tab
            self.driver.close()
            
            # Switch back to WhatsApp tab
            self.driver.switch_to.window(whatsapp_window)
            logger.info("Switched back to WhatsApp tab")
            
            return downloaded_file

        except Exception as e:
            logger.error(f"Error downloading dashboard screenshot: {e}", exc_info=True)
            # Try to switch back to WhatsApp tab on error
            try:
                whatsapp_windows = [w for w in self.driver.window_handles]
                if whatsapp_windows:
                    self.driver.switch_to.window(whatsapp_windows[0])
            except:
                pass
            raise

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
            
            # Set download directory
            prefs = {
                "download.default_directory": self.download_dir,
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True
            }
            chrome_options.add_experimental_option("prefs", prefs)
            chrome_options.add_experimental_option("excludeSwitches", ["enable-logging", "enable-automation"])
            chrome_options.add_experimental_option("useAutomationExtension", False)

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

        # Try to find the contact/group
        contact = WebDriverWait(self.driver, 25).until(
            EC.element_to_be_clickable((By.XPATH, f"//span[@title='{self.contact_name}']"))
        )
        contact.click()
        time.sleep(1.0)
        logger.info(f"Chat opened: {self.contact_name}")

    def send_file_as_document(self, filepath: str):
        """Send file as a DOCUMENT to WhatsApp."""
        try:
            logger.info(f"Sending file as DOCUMENT to: {self.contact_name}")
            self.open_chat()

            # Step 1: Click attach button
            if not click_attach_button(self.driver):
                raise RuntimeError("Attach button not found")

            time.sleep(0.8)

            # Step 2: Click "Document" option
            click_document_option(self.driver)
            time.sleep(0.6)

            # Step 3: Find file input and send file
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

            # Send the file path
            file_input_el.send_keys(filepath)
            logger.info("Document attached (waiting for preview)...")

            # Wait for preview/send button to appear
            if not wait_for_preview(self.driver, timeout=45):
                logger.warning("Preview not detected in time; attempting to find Send anyway...")

            time.sleep(1.0)

            # Step 4: Find and click Send button
            send_btn = find_send_button(self.driver)
            if not send_btn:
                try:
                    icons = self.driver.find_elements(By.CSS_SELECTOR, "span[data-icon]")
                    icon_list = sorted({i.get_attribute("data-icon") for i in icons if i.get_attribute("data-icon")})
                    logger.error("Send not found. data-icon list: " + ", ".join(icon_list))
                except Exception:
                    pass
                raise RuntimeError("Send button not found (UI changed).")

            send_btn.click()
            logger.info(f"File sent as DOCUMENT: {os.path.basename(filepath)}")
            time.sleep(2.0)

        except Exception as e:
            logger.error(f"Failed to send as document: {e}", exc_info=True)
            raise

    def run(self):
        print("\n" + "=" * 70)
        print("WhatsApp Dashboard Screenshot Bot")
        print("=" * 70)
        print(f"Dashboard URL: {self.dashboard_url}")
        print(f"Interval: Every {SCREENSHOT_INTERVAL//3600} hours")
        print(f"Target Contact/Group: {self.contact_name}")
        print("Using dashboard's built-in screenshot button")
        print("=" * 70)

        logger.info("Starting WhatsApp Dashboard Bot...")
        logger.info(f"Dashboard URL: {self.dashboard_url}")
        logger.info(f"Screenshots will be generated every {SCREENSHOT_INTERVAL//3600} hours.")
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
                    logger.info(f"[Screenshot #{screenshot_count}] Generating dashboard screenshot...")
                    
                    # Click the dashboard button to download screenshot
                    filepath = self.click_dashboard_screenshot_button()
                    
                    # Send it via WhatsApp
                    self.send_file_as_document(filepath)
                    
                    # Clean up the downloaded file (optional)
                    try:
                        os.remove(filepath)
                        logger.info(f"Cleaned up: {filepath}")
                    except:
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
                    time.sleep(300)  # Wait 5 minutes before retrying
                    
                    # Check if browser is still alive
                    try:
                        self.driver.current_url
                    except:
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
    print("This uses the dashboard's built-in screenshot button")
    print("\nInstall requirements:")
    print("python -m pip install selenium webdriver-manager")
    print("\nBefore running:")
    print("1. Edit DASHBOARD_URL in the script")
    print("2. Edit WHATSAPP_CONTACT to your group/contact name")
    print("=" * 70)

    bot = WhatsAppDashboardBot()
    bot.run()