"""
Kassets PirateShip Label Bot
============================
A Flask API server + Selenium bot that creates shipping label drafts
on PirateShip automatically from Kassets.

Usage:
  1. pip install -r requirements.txt
  2. Edit config.json (set bot_secret to match Kassets settings)
  3. python bot.py
  4. Log into PirateShip in the browser window that opens
  5. The bot is ready — Kassets will send label requests automatically

The bot fills out shipping labels as DRAFTS only — you review and
finalize on PirateShip yourself.
"""

import json
import os
import sys
import time
import threading
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# ========== CONFIG ==========
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')

def load_config():
    with open(CONFIG_FILE, 'r') as f:
        return json.load(f)

config = load_config()

# ========== LOGGING ==========
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bot.log'))
    ]
)
log = logging.getLogger('pirateship-bot')

# ========== SELENIUM BROWSER ==========
driver = None
driver_lock = threading.Lock()

def init_browser():
    """Initialize Chrome with a persistent profile so PirateShip stays logged in."""
    global driver
    profile_dir = os.path.abspath(config.get('chrome_profile_dir', './chrome-profile'))
    os.makedirs(profile_dir, exist_ok=True)

    options = Options()
    options.add_argument(f'--user-data-dir={profile_dir}')
    options.add_argument('--no-first-run')
    options.add_argument('--no-default-browser-check')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_experimental_option('excludeSwitches', ['enable-automation'])
    options.add_experimental_option('useAutomationExtension', False)

    if config.get('headless'):
        options.add_argument('--headless=new')

    try:
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=options)
        driver.set_window_size(1400, 900)
        log.info('Chrome browser initialized')

        # Navigate to PirateShip
        driver.get('https://ship.pirateship.com/ship')
        log.info('Navigated to PirateShip — checking login...')
        time.sleep(3)

        # Auto-login if credentials are saved
        try:
            config = load_config()  # Reload in case settings changed
            ps_email = config.get('pirateship_email', '')
            ps_pass = config.get('pirateship_password', '')

            # Check if we need to login by looking for login form elements
            needs_login = False
            try:
                driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
                needs_login = True
            except:
                pass

            if not needs_login:
                try:
                    page_text = driver.page_source.lower()
                    if 'log me in' in page_text or 'log in' in page_text or 'sign in' in page_text or 'create a free account' in page_text:
                        needs_login = True
                except:
                    pass

            if needs_login and ps_email and ps_pass:
                log.info('Login page detected - auto-logging in...')
                try:
                    # Try email field
                    email_fields = driver.find_elements(By.CSS_SELECTOR, 'input[type="email"], input[type="text"]')
                    for ef in email_fields:
                        if ef.is_displayed():
                            safe_clear_and_type(ef, ps_email)
                            break
                    time.sleep(0.5)

                    # Password field
                    pass_fields = driver.find_elements(By.CSS_SELECTOR, 'input[type="password"]')
                    for pf in pass_fields:
                        if pf.is_displayed():
                            safe_clear_and_type(pf, ps_pass)
                            break
                    time.sleep(0.5)

                    # Check "Stay signed in"
                    try:
                        checkboxes = driver.find_elements(By.CSS_SELECTOR, 'input[type="checkbox"]')
                        for cb in checkboxes:
                            if not cb.is_selected():
                                cb.click()
                                log.info('Checked "Stay signed in"')
                                break
                    except:
                        pass
                    time.sleep(0.3)

                    # Find and click login button ("Yarrrr, log me in")
                    buttons = driver.find_elements(By.CSS_SELECTOR, 'button, input[type="submit"], a')
                    for btn in buttons:
                        btn_text = btn.text.lower()
                        if 'log' in btn_text or 'sign' in btn_text or 'yarr' in btn_text:
                            btn.click()
                            break

                    time.sleep(5)
                    log.info('Auto-login submitted - checking result...')

                    # Verify login worked
                    try:
                        driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
                        log.warning('Still on login page - credentials may be wrong')
                    except:
                        log.info('Login successful!')

                except Exception as le:
                    log.warning(f'Auto-login failed - log in manually: {le}')
            elif needs_login:
                log.info('Login page detected but no credentials saved - log in manually')
                log.info('Set PirateShip email/password in Settings tab')
            else:
                log.info('Already logged into PirateShip')
        except Exception as e:
            log.warning(f'Login check error: {e}')

        return True
    except Exception as e:
        log.error(f'Failed to init browser: {e}')
        return False


def wait_and_find(by, value, timeout=10):
    """Wait for element and return it."""
    return WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((by, value))
    )


def safe_clear_and_type(element, text):
    """Clear a field and type new text."""
    element.click()
    element.send_keys(Keys.CONTROL + 'a')
    element.send_keys(Keys.DELETE)
    time.sleep(0.1)
    element.send_keys(str(text))


def create_label_draft(ship_to, package):
    """
    Navigate to PirateShip, create a single label, fill in all fields,
    and leave it as a draft for manual review.

    Args:
        ship_to: dict with name, company, address, address2, city, state, zipcode, country, phone, email
        package: dict with length, width, height, weight_lbs, weight_oz
    """
    global driver

    with driver_lock:
        try:
            log.info(f'Creating label draft for: {ship_to.get("name")} in {ship_to.get("city")}, {ship_to.get("state")}')

            # Navigate to ship page
            driver.get('https://ship.pirateship.com/ship')
            time.sleep(2)

            # Click "Create a Single Label"
            try:
                create_btn = WebDriverWait(driver, 10).until(
                    EC.element_to_be_clickable((By.XPATH, "//span[contains(text(),'Create a Single Label')] | //a[contains(text(),'Create a Single Label')] | //div[contains(text(),'Create a Single Label')]"))
                )
                create_btn.click()
                time.sleep(2)
                log.info('Clicked Create a Single Label')
            except Exception as e:
                log.warning(f'Could not find Create a Single Label button: {e}')
                # May already be on the create page — try using Paste Address instead

            # Try using Paste Address
            try:
                paste_link = WebDriverWait(driver, 5).until(
                    EC.element_to_be_clickable((By.XPATH, "//a[contains(text(),'Paste Address')] | //span[contains(text(),'Paste Address')] | //button[contains(text(),'Paste Address')]"))
                )
                paste_link.click()
                time.sleep(1)

                # Format address for pasting
                addr_lines = [ship_to.get('name', '')]
                if ship_to.get('company'):
                    addr_lines.append(ship_to['company'])
                addr_lines.append(ship_to.get('address', ''))
                if ship_to.get('address2'):
                    addr_lines.append(ship_to['address2'])
                addr_lines.append(f"{ship_to.get('city', '')}, {ship_to.get('state', '')} {ship_to.get('zipcode', '')}")

                addr_text = '\n'.join(addr_lines)

                # Find the paste textarea and paste the address
                paste_box = WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.XPATH, "//textarea[contains(@placeholder,'Paste')] | //textarea[@name='paste'] | //textarea"))
                )
                paste_box.clear()
                paste_box.send_keys(addr_text)
                time.sleep(1)

                # Submit / apply the pasted address
                try:
                    apply_btn = driver.find_element(By.XPATH, "//button[contains(text(),'Apply')] | //button[contains(text(),'Done')] | //button[contains(text(),'OK')]")
                    apply_btn.click()
                    time.sleep(1)
                except:
                    paste_box.send_keys(Keys.RETURN)
                    time.sleep(1)

                log.info('Pasted address via Paste Address feature')

            except Exception as e:
                log.warning(f'Paste Address not available, trying direct field fill: {e}')
                # Fall back to filling fields directly
                try:
                    fill_field_by_placeholder(driver, 'Name', ship_to.get('name', ''))
                    fill_field_by_placeholder(driver, 'Company', ship_to.get('company', ''))
                    fill_field_by_placeholder(driver, 'Address', ship_to.get('address', ''))
                    fill_field_by_placeholder(driver, 'Apt', ship_to.get('address2', ''))
                    fill_field_by_placeholder(driver, 'City', ship_to.get('city', ''))
                    fill_field_by_placeholder(driver, 'State', ship_to.get('state', ''))
                    fill_field_by_placeholder(driver, 'Zip', ship_to.get('zipcode', ''))
                except Exception as e2:
                    log.error(f'Failed to fill address fields: {e2}')

            # Fill phone if available
            if ship_to.get('phone'):
                try:
                    fill_field_by_placeholder(driver, 'Phone', ship_to['phone'])
                except:
                    pass

            # Fill email if available
            if ship_to.get('email'):
                try:
                    fill_field_by_placeholder(driver, 'Email', ship_to['email'])
                except:
                    pass

            # Fill package dimensions if provided
            if package:
                time.sleep(1)
                try:
                    if package.get('length'):
                        fill_field_by_placeholder(driver, 'Length', package['length'])
                    if package.get('width'):
                        fill_field_by_placeholder(driver, 'Width', package['width'])
                    if package.get('height'):
                        fill_field_by_placeholder(driver, 'Height', package['height'])

                    # Weight
                    total_oz = (int(package.get('weight_lbs', 0)) * 16) + int(package.get('weight_oz', 0))
                    if total_oz > 0:
                        # Try pounds field
                        try:
                            fill_field_by_placeholder(driver, 'Pounds', package.get('weight_lbs', 0))
                        except:
                            pass
                        try:
                            fill_field_by_placeholder(driver, 'Ounces', package.get('weight_oz', 0))
                        except:
                            pass
                    log.info(f'Filled package dimensions: {package}')
                except Exception as e:
                    log.warning(f'Could not fill package dimensions: {e}')

            log.info('Label draft created successfully — ready for review on PirateShip')
            return {'success': True, 'message': 'Label draft created on PirateShip. Review and finalize it there.'}

        except Exception as e:
            log.error(f'Error creating label: {e}')
            return {'success': False, 'error': str(e)}


def fill_field_by_placeholder(drv, placeholder_text, value):
    """Find an input by partial placeholder match and fill it."""
    if not value:
        return
    inputs = drv.find_elements(By.TAG_NAME, 'input')
    for inp in inputs:
        ph = inp.get_attribute('placeholder') or ''
        label_for = inp.get_attribute('name') or ''
        if placeholder_text.lower() in ph.lower() or placeholder_text.lower() in label_for.lower():
            safe_clear_and_type(inp, value)
            return
    log.warning(f'Could not find field with placeholder containing "{placeholder_text}"')


# ========== FLASK API ==========
app = Flask(__name__)
CORS(app)


@app.before_request
def check_auth():
    """Verify the bot secret on every request."""
    if request.method == 'OPTIONS':
        return  # Allow CORS preflight
    if request.path == '/health':
        return  # Health check doesn't need auth
    secret = request.headers.get('X-Bot-Secret') or request.args.get('secret')
    if secret != config.get('bot_secret'):
        return jsonify({'error': 'Unauthorized'}), 401


@app.route('/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'running',
        'browser': driver is not None and driver.service.is_connectable(),
        'version': '1.0.0'
    })


@app.route('/create-label', methods=['POST'])
def api_create_label():
    """
    Create a label draft on PirateShip.

    POST body:
    {
        "ship_to": { "name", "company", "address", "address2", "city", "state", "zipcode", "country", "phone", "email" },
        "package": { "length", "width", "height", "weight_lbs", "weight_oz" }
    }
    """
    data = request.json
    if not data or not data.get('ship_to'):
        return jsonify({'error': 'ship_to is required'}), 400

    ship_to = data['ship_to']
    package = data.get('package', {})

    result = create_label_draft(ship_to, package)

    if result.get('success'):
        return jsonify(result)
    else:
        return jsonify(result), 500


@app.route('/status', methods=['GET'])
def status():
    """Check if the browser is on PirateShip and logged in."""
    try:
        current_url = driver.current_url if driver else 'No browser'
        return jsonify({
            'status': 'connected',
            'current_url': current_url,
            'logged_in': 'pirateship.com' in (current_url or '')
        })
    except:
        return jsonify({'status': 'disconnected'}), 500


# ========== MAIN ==========
if __name__ == '__main__':
    print("""
 =============================================
   Kassets PirateShip Label Bot v1.0
 =============================================
   1. Chrome will open - log into PirateShip
   2. Keep this running - Kassets sends labels
   3. Labels are saved as DRAFTS for review
 =============================================
    """)

    if not init_browser():
        print('ERROR: Could not start Chrome. Make sure Chrome is installed.')
        sys.exit(1)

    port = config.get('bot_port', 5555)
    print(f'\n[*] Bot API running on http://localhost:{port}')
    print(f'[*] Secret: {config.get("bot_secret")}')
    print(f'\nSet this URL and secret in Kassets Settings to connect.\n')

    app.run(host='0.0.0.0', port=port, debug=False)
