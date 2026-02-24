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
    """Click the 'Document' option from the attach menu - MUST click to send as document not image."""
    # Wait a bit for the menu to fully appear
    time.sleep(0.5)
    
    # Try different selectors - WhatsApp changes UI frequently
    candidates = [
        # Icon-based (most reliable)
        (By.CSS_SELECTOR, "span[data-icon='document']"),
        (By.CSS_SELECTOR, "span[data-icon='attach-document']"),
        (By.XPATH, "//*[@data-icon='document']"),
        (By.XPATH, "//*[@data-icon='attach-document']"),
        (By.XPATH, "//button[.//span[@data-icon='document']]"),
        (By.XPATH, "//li[.//span[@data-icon='document']]"),
        
        # Text-based (language dependent but still try)
        (By.XPATH, "//*[contains(text(),'Document')]"),
        (By.XPATH, "//*[contains(text(),'document')]"),
        (By.XPATH, "//span[text()='Document']"),
        (By.XPATH, "//li//span[contains(text(),'Document')]"),
        
        # Aria label
        (By.XPATH, "//*[contains(@aria-label,'Document')]"),
        (By.XPATH, "//*[contains(@aria-label,'document')]"),
        
        # Role + text combination
        (By.XPATH, "//*[@role='button'][contains(.,'Document')]"),
        (By.XPATH, "//li[@role='button'][contains(.,'Document')]"),
    ]

    for by, sel in candidates:
        try:
            el = WebDriverWait(driver, 4).until(EC.element_to_be_clickable((by, sel)))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.3)
            
            # Try JavaScript click first (more reliable)
            try:
                driver.execute_script("arguments[0].click();", el)
                logger.info("✓ Clicked 'Document' option (JS click)")
                time.sleep(0.5)
                return True
            except:
                # Fallback to regular click
                el.click()
                logger.info("✓ Clicked 'Document' option (regular click)")
                time.sleep(0.5)
                return True
        except Exception as e:
            logger.debug(f"Selector failed: {by} = {sel}")
            continue
    
    logger.error("❌ Could not find 'Document' option - file may be sent as image!")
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
            
            # Maximize window to ensure all elements are visible
            self.driver.maximize_window()
            time.sleep(0.5)
            
            # Load dashboard
            logger.info(f"Loading dashboard: {self.dashboard_url}")
            self.driver.get(self.dashboard_url)
            
            # Wait for page to load
            time.sleep(5)
            
            # Wait for the screenshot button to be present
            # The button has id="btnShot" in your PHP code
            logger.info("Looking for screenshot button...")
            screenshot_btn = WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.ID, "btnShot"))
            )
            
            # Scroll the button into view (centered)
            logger.info("Scrolling to screenshot button...")
            self.driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", screenshot_btn)
            time.sleep(1)
            
            # Try multiple click methods
            logger.info("Clicking screenshot button...")
            click_successful = False
            
            try:
                # Method 1: JavaScript click (most reliable, bypasses overlays)
                logger.info("Attempting JavaScript click...")
                self.driver.execute_script("arguments[0].click();", screenshot_btn)
                click_successful = True
                logger.info("JavaScript click successful")
            except Exception as e1:
                logger.warning(f"JavaScript click failed: {e1}")
                try:
                    # Method 2: Regular click
                    logger.info("Attempting regular click...")
                    screenshot_btn.click()
                    click_successful = True
                    logger.info("Regular click successful")
                except Exception as e2:
                    logger.warning(f"Regular click failed: {e2}")
                    try:
                        # Method 3: ActionChains
                        logger.info("Attempting ActionChains click...")
                        from selenium.webdriver.common.action_chains import ActionChains
                        actions = ActionChains(self.driver)
                        actions.move_to_element(screenshot_btn).click().perform()
                        click_successful = True
                        logger.info("ActionChains click successful")
                    except Exception as e3:
                        logger.warning(f"ActionChains click failed: {e3}")
                        # Method 4: Trigger the html2canvas screenshot directly via JavaScript
                        logger.info("All click methods failed. Triggering screenshot via JavaScript...")
                        self.driver.execute_script("""
                            // Trigger the screenshot function directly
                            const shotArea = document.getElementById('shotArea') || document.body;
                            html2canvas(shotArea, { backgroundColor:'#2f2f2f', scale:2, useCORS:true }).then(canvas => {
                                const link = document.createElement('a');
                                const t = new Date();
                                const yyyy = t.getFullYear();
                                const mm = String(t.getMonth()+1).padStart(2,'0');
                                const dd = String(t.getDate()).padStart(2,'0');
                                const hh = String(t.getHours()).padStart(2,'0');
                                const mi = String(t.getMinutes()).padStart(2,'0');
                                link.download = `ST3_Curing_${yyyy}${mm}${dd}_${hh}${mi}.png`;
                                link.href = canvas.toDataURL('image/png');
                                link.click();
                            });
                        """)
                        click_successful = True
                        logger.info("JavaScript screenshot trigger successful")
            
            if not click_successful:
                raise RuntimeError("All click methods failed")
            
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
            
            # Create directory if it doesn't exist
            os.makedirs(user_data_dir, exist_ok=True)
            
            # Check if Chrome is already running with this profile
            # If so, try a different profile name
            import random
            profile_suffix = ""
            max_attempts = 3
            
            for attempt in range(max_attempts):
                try:
                    current_user_data = user_data_dir + profile_suffix
                    
                    chrome_options = Options()
                    chrome_options.add_argument(f"--user-data-dir={current_user_data}")
                    chrome_options.add_argument("--start-maximized")
                    chrome_options.add_argument("--disable-gpu")
                    chrome_options.add_argument("--disable-extensions")
                    chrome_options.add_argument("--no-sandbox")
                    chrome_options.add_argument("--disable-dev-shm-usage")
                    chrome_options.add_argument("--disable-software-rasterizer")
                    chrome_options.add_argument("--remote-debugging-port=9222")
                    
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

                    logger.info(f"Starting Chrome browser (attempt {attempt + 1}/{max_attempts})...")
                    self.driver = webdriver.Chrome(service=service, options=chrome_options)
                    
                    # If we get here, Chrome started successfully
                    break
                    
                except Exception as e:
                    logger.warning(f"Attempt {attempt + 1} failed: {e}")
                    if attempt < max_attempts - 1:
                        profile_suffix = f"_session_{random.randint(1000, 9999)}"
                        logger.info(f"Trying with profile: {current_user_data}")
                        time.sleep(2)
                    else:
                        raise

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
        """Send file as a DOCUMENT to WhatsApp - NOT as image/sticker."""
        try:
            logger.info(f"Sending file as DOCUMENT to: {self.contact_name}")
            self.open_chat()

            # Step 1: Click attach button (paperclip)
            logger.info("Step 1: Clicking attach button...")
            if not click_attach_button(self.driver):
                raise RuntimeError("❌ Attach button not found")
            
            logger.info("✓ Attach menu opened")
            time.sleep(1.0)  # Wait for menu to fully appear

            # Step 2: Click "Document" option - THIS IS CRITICAL!
            logger.info("Step 2: Clicking 'Document' option (CRITICAL)...")
            document_clicked = click_document_option(self.driver)
            
            if not document_clicked:
                logger.error("⚠️ WARNING: Document option not clicked!")
                logger.error("⚠️ File may be sent as image instead of document!")
                # Still try to continue, but warn user
            
            time.sleep(1.0)  # Wait for file picker to appear

            # Step 3: Find file input and upload
            logger.info("Step 3: Looking for file input...")
            file_input_el = None
            
            # Try multiple methods to find file input
            input_selectors = [
                (By.CSS_SELECTOR, "input[type='file'][accept*='*']"),  # Document input accepts all files
                (By.CSS_SELECTOR, "input[type='file']"),
                (By.XPATH, "//input[@type='file']"),
                (By.XPATH, "//input[@type='file' and not(contains(@accept, 'image'))]"),  # Avoid image-only inputs
            ]
            
            for by, selector in input_selectors:
                try:
                    file_input_el = WebDriverWait(self.driver, 5).until(
                        EC.presence_of_element_located((by, selector))
                    )
                    if file_input_el:
                        logger.info(f"✓ Found file input: {selector}")
                        break
                except:
                    continue
            
            if not file_input_el:
                # Last resort: find ANY file input
                try:
                    file_inputs = self.driver.find_elements(By.CSS_SELECTOR, "input[type='file']")
                    if file_inputs:
                        # Use the last one (usually document input comes after image input)
                        file_input_el = file_inputs[-1]
                        logger.info(f"✓ Using fallback file input (found {len(file_inputs)} inputs)")
                except:
                    pass
            
            if not file_input_el:
                raise RuntimeError("❌ File input not found after clicking Document")

            # Step 4: Upload the file
            logger.info(f"Step 4: Uploading file: {os.path.basename(filepath)}")
            file_input_el.send_keys(filepath)
            logger.info("✓ File uploaded, waiting for preview...")

            # Wait for preview/send button to appear
            if not wait_for_preview(self.driver, timeout=45):
                logger.warning("⚠️ Preview not detected in time; attempting to find Send anyway...")

            time.sleep(1.5)

            # Step 5: Find and click Send button
            logger.info("Step 5: Looking for Send button...")
            send_btn = find_send_button(self.driver)
            if not send_btn:
                # Debug: list available icons
                try:
                    icons = self.driver.find_elements(By.CSS_SELECTOR, "span[data-icon]")
                    icon_list = sorted({i.get_attribute("data-icon") for i in icons if i.get_attribute("data-icon")})
                    logger.error(f"❌ Send not found. Available icons: {', '.join(icon_list)}")
                except Exception:
                    pass
                raise RuntimeError("❌ Send button not found (UI may have changed)")

            logger.info("Step 6: Clicking Send button...")
            send_btn.click()
            time.sleep(2.5)
            
            logger.info(f"✅ File sent as DOCUMENT: {os.path.basename(filepath)}")

        except Exception as e:
            logger.error(f"❌ Failed to send as document: {e}", exc_info=True)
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