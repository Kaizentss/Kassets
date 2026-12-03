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

BOT_VERSION = '2.9.0'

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
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--disable-extensions')
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_experimental_option('excludeSwitches', ['enable-automation'])
    options.add_experimental_option('useAutomationExtension', False)

    if config.get('headless'):
        options.add_argument('--headless=new')

    # Kill any leftover chromedriver/chrome processes from previous bot runs
    try:
        import subprocess as _sp
        _sp.run(['taskkill', '/f', '/im', 'chromedriver.exe'], capture_output=True)
        time.sleep(1)
    except:
        pass

    # Try up to 3 times — Chrome often fails first attempt due to locked profile
    last_err = None
    for browser_attempt in range(3):
        try:
            service = Service(ChromeDriverManager().install())
            driver = webdriver.Chrome(service=service, options=options)
            driver.set_window_size(1400, 900)
            log.info('Chrome browser initialized')
            last_err = None
            break
        except Exception as e:
            last_err = e
            log.warning(f'Chrome start attempt {browser_attempt + 1} failed: {str(e).split(chr(10))[0]}')
            # Clean up before retry
            try:
                _sp.run(['taskkill', '/f', '/im', 'chromedriver.exe'], capture_output=True)
            except:
                pass
            time.sleep(2)

    if last_err:
        log.error(f'Failed to init browser after 3 attempts: {str(last_err).split(chr(10))[0]}')
        return False

    # Navigate to PirateShip
    try:
        driver.get('https://ship.pirateship.com/ship')
        log.info('Navigated to PirateShip — checking login...')
        time.sleep(3)

        # Auto-login if credentials are saved
        fresh_config = load_config()
        ps_email = fresh_config.get('pirateship_email', '')
        ps_pass = fresh_config.get('pirateship_password', '')

        needs_login = False
        try:
            driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
            needs_login = True
            log.info('Password field found - login page detected')
        except:
            pass

        if needs_login and ps_email and ps_pass:
            log.info(f'Auto-logging in with email: {ps_email}')
            try:
                email_field = WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="email"]'))
                )
                safe_clear_and_type(email_field, ps_email)
                time.sleep(0.5)
                pass_field = driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
                safe_clear_and_type(pass_field, ps_pass)
                time.sleep(0.5)
                try:
                    checkbox = driver.find_element(By.CSS_SELECTOR, 'input[type="checkbox"]')
                    if not checkbox.is_selected():
                        checkbox.click()
                except:
                    pass
                time.sleep(0.3)
                submit_btn = driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
                submit_btn.click()
                time.sleep(5)
                try:
                    driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
                    log.warning('Still on login page - check your email/password in Settings')
                except:
                    log.info('Login successful!')
            except Exception as le:
                log.warning(f'Auto-login failed - log in manually: {le}')
        elif needs_login:
            log.info('Login page detected but no credentials saved')
        else:
            log.info('Already logged into PirateShip')
    except Exception as e:
        log.warning(f'Navigation/login error: {e}')

    return True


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
        for attempt in range(2):
            try:
                if attempt > 0:
                    log.info(f'Retry attempt {attempt + 1}...')

                log.info(f'Creating label draft for: {ship_to.get("name")} in {ship_to.get("city")}, {ship_to.get("state")}')

                # Check if browser session is still valid, reinit if needed
                try:
                    driver.current_url
                except Exception:
                    log.warning('Browser session invalid - reinitializing...')
                    init_browser()
                    if not driver:
                        return {'success': False, 'error': 'Could not restart browser. Restart the bot.'}

                # Navigate directly to single-label form
                driver.get('https://ship.pirateship.com/ship/single')
                time.sleep(3)
                log.info('Navigated to single label form')

                # Wait for the form to load
                WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.XPATH, "//label[text()='Name']/following-sibling::input"))
                )
                log.info('Form loaded')

                # Fill address fields using label-based selectors
                fill_field_by_label(driver, 'Name', ship_to.get('name', ''))
                time.sleep(0.3)
                try:
                    driver.find_element(By.XPATH, "//label[text()='Name']/following-sibling::input").send_keys(Keys.ESCAPE)
                except:
                    pass
                time.sleep(0.3)

                fill_field_by_label(driver, 'Company (optional)', ship_to.get('company', ''))
                time.sleep(0.2)

                fill_field_by_label(driver, 'Address', ship_to.get('address', ''))
                time.sleep(0.3)
                try:
                    driver.find_element(By.XPATH, "//label[text()='Address']/following-sibling::input").send_keys(Keys.ESCAPE)
                except:
                    pass
                time.sleep(0.3)

                fill_field_by_label(driver, 'Apt / Unit / Suite / etc. (optional)', ship_to.get('address2', ''))
                fill_field_by_label(driver, 'City', ship_to.get('city', ''))
                fill_field_by_label(driver, 'State', ship_to.get('state', ''))
                fill_field_by_label(driver, 'Zipcode', ship_to.get('zipcode', ''))
                log.info('Address fields filled')

                if ship_to.get('phone'):
                    fill_field_by_label(driver, 'Phone (optional)', ship_to['phone'])

                if ship_to.get('email'):
                    fill_field_by_label(driver, 'Email (optional)', ship_to['email'])
                    time.sleep(0.2)
                    try:
                        driver.find_element(By.XPATH, "//label[text()='Email (optional)']/following-sibling::input").send_keys(Keys.ESCAPE)
                    except:
                        pass

                if package:
                    time.sleep(0.5)
                    if package.get('length'):
                        fill_field_by_label(driver, 'Length', str(package['length']))
                    if package.get('width'):
                        fill_field_by_label(driver, 'Width', str(package['width']))
                    if package.get('height'):
                        fill_field_by_label(driver, 'Height', str(package['height']))
                    if package.get('weight_lbs'):
                        fill_field_by_label(driver, 'Pounds', str(package['weight_lbs']))
                    if package.get('weight_oz'):
                        fill_field_by_label(driver, 'Ounces', str(package['weight_oz']))
                    log.info(f'Filled package dimensions: {package}')

                log.info('Label draft created successfully - ready for review on PirateShip')
                return {'success': True, 'message': 'Label draft created on PirateShip. Review and finalize it there.'}

            except Exception as e:
                err_msg = str(e).lower()
                # Check if this is any kind of browser/session death
                is_browser_dead = any(phrase in err_msg for phrase in [
                    'invalid session id', 'no such session', 'session not created',
                    'max retries exceeded', 'newconnectionerror', 'connectionrefused',
                    'target machine actively refused', 'chrome not reachable',
                    'unable to connect', 'connection was refused'
                ])
                if is_browser_dead:
                    log.warning(f'Browser died (attempt {attempt + 1}) - reinitializing...')
                    try:
                        init_browser()
                        log.info('Browser reinitialized')
                    except:
                        pass
                    if attempt == 0:
                        continue
                    return {'success': False, 'error': 'Browser keeps crashing. Restart the bot and try again.'}
                log.error(f'Error creating label: {e}')
                return {'success': False, 'error': 'Label creation failed. Check the bot log for details.'}
        return {'success': False, 'error': 'Failed after retries. Restart the bot.'}


def fill_field_by_label(drv, label_text, value):
    """Find an input by its associated label text and fill it.
    PirateShip uses <label>text</label> followed by <input> as siblings."""
    if not value:
        return
    try:
        # Try exact label match first, then partial
        field = None
        try:
            field = drv.find_element(By.XPATH,
                f"//label[text()='{label_text}']/following-sibling::input[1]")
        except:
            pass
        if not field:
            try:
                field = drv.find_element(By.XPATH,
                    f"//label[contains(text(),'{label_text}')]/following-sibling::input[1]")
            except:
                pass
        if not field:
            # Fallback: search all inputs by placeholder or aria-label
            inputs = drv.find_elements(By.TAG_NAME, 'input')
            for inp in inputs:
                ph = inp.get_attribute('placeholder') or ''
                aria = inp.get_attribute('aria-label') or ''
                if label_text.lower() in ph.lower() or label_text.lower() in aria.lower():
                    field = inp
                    break

        if field and field.is_displayed():
            safe_clear_and_type(field, str(value))
            log.info(f'Filled "{label_text}" = {value}')
        else:
            log.warning(f'Field "{label_text}" not found or not visible')
    except Exception as e:
        log.warning(f'Could not fill "{label_text}": {e}')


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
    browser_ok = False
    try:
        if driver and driver.service.is_connectable():
            # Test the actual session — current_url throws if Chrome died
            driver.current_url
            browser_ok = True
    except:
        browser_ok = False
    return jsonify({
        'status': 'ready' if browser_ok else 'offline',
        'browser': browser_ok,
        'ready': browser_ok,
        'version': BOT_VERSION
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


# ========== HEARTBEAT ==========
def start_heartbeat():
    """Send periodic heartbeat to Kassets server so it knows the bot is alive."""
    def heartbeat_loop():
        while True:
            try:
                cfg = load_config()
                kassets_url = cfg.get('kassets_url', '').rstrip('/')
                bot_secret = cfg.get('bot_secret', '')
                if kassets_url and bot_secret:
                    import urllib.request
                    import urllib.error
                    # Check if browser session is actually alive
                    browser_alive = False
                    try:
                        if driver and driver.service.is_connectable():
                            driver.current_url
                            browser_alive = True
                    except:
                        pass
                    req = urllib.request.Request(
                        f'{kassets_url}/api/bot/heartbeat',
                        data=json.dumps({'secret': bot_secret, 'browser': browser_alive, 'version': BOT_VERSION}).encode('utf-8'),
                        headers={
                            'Content-Type': 'application/json',
                            'User-Agent': 'KassetsBot/1.0'
                        },
                        method='POST'
                    )
                    try:
                        resp = urllib.request.urlopen(req, timeout=5)
                        if resp.status == 200:
                            log.info('Heartbeat OK')
                        else:
                            log.warning(f'Heartbeat response: {resp.status}')
                    except urllib.error.HTTPError as he:
                        body = he.read().decode('utf-8', errors='replace')[:200]
                        log.warning(f'Heartbeat HTTP {he.code}: {body}')
                    except urllib.error.URLError as e:
                        log.warning(f'Heartbeat failed: {e.reason}')
                else:
                    log.debug('No kassets_url or bot_secret configured - skipping heartbeat')
            except Exception as e:
                log.warning(f'Heartbeat error: {e}')
            time.sleep(30)

    t = threading.Thread(target=heartbeat_loop, daemon=True)
    t.start()
    log.info('Heartbeat thread started')


# ========== MAIN ==========
if __name__ == '__main__':
    print(f"""
 =============================================
   Kassets PirateShip Label Bot v{BOT_VERSION}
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
    start_heartbeat()
    log.info('=============================================')
    log.info('  READY TO GO - Bot is ready to create labels')
    log.info('=============================================')
    log.info(f'Bot API running on http://localhost:{port}')
    log.info(f'Set this URL and secret in Kassets Settings to connect.')

    app.run(host='0.0.0.0', port=port, debug=False)
