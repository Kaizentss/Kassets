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

BOT_VERSION = '2.10.0'

import json
import os
import sys
import time
import threading
import logging
from flask import Flask, request, jsonify
from flask_cors import CORS
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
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
# Persistent Chrome browser — stays logged in between label requests
label_driver = None
PROFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'chrome-profile')


def get_or_create_browser():
    """Get the existing Chrome browser or open a new one with persistent profile."""
    global label_driver

    # Check if existing browser is still alive
    if label_driver:
        try:
            label_driver.current_url
            log.info('Reusing existing Chrome browser')
            return label_driver
        except:
            log.info('Previous Chrome session dead — opening fresh')
            label_driver = None

    # Clean up before opening Chrome — kill both chromedriver AND chrome
    import subprocess as _sp
    try:
        _sp.run(['taskkill', '/f', '/im', 'chromedriver.exe'], capture_output=True)
        time.sleep(0.3)
    except:
        pass
    try:
        _sp.run(['taskkill', '/f', '/im', 'chrome.exe'], capture_output=True)
        time.sleep(3)  # Give Windows time to release profile locks
        log.info('Killed existing Chrome processes')
    except:
        pass

    # Clean Chrome profile lock files so it doesn't conflict
    os.makedirs(PROFILE_DIR, exist_ok=True)
    for lockfile in ['SingletonLock', 'SingletonSocket', 'SingletonCookie', 'lockfile']:
        p = os.path.join(PROFILE_DIR, lockfile)
        try:
            os.remove(p)
        except:
            pass
    # Also check Default subfolder
    default_dir = os.path.join(PROFILE_DIR, 'Default')
    if os.path.exists(default_dir):
        for lockfile in ['lockfile', 'LOCK']:
            p = os.path.join(default_dir, lockfile)
            try:
                os.remove(p)
            except:
                pass

    options = ChromeOptions()
    options.add_argument(f'--user-data-dir={PROFILE_DIR}')
    options.add_argument('--no-first-run')
    options.add_argument('--no-default-browser-check')
    options.add_argument('--hide-crash-restore-bubble')  # Suppress "Chrome didn't shut down correctly"
    options.add_argument('--disable-session-crashed-bubble')
    # Anti-detection flags to reduce Cloudflare triggers
    options.add_argument('--disable-blink-features=AutomationControlled')
    options.add_experimental_option('excludeSwitches', ['enable-automation'])
    options.add_experimental_option('useAutomationExtension', False)

    # Prevent "Restore pages?" dialog by marking clean exit in profile
    prefs_file = os.path.join(PROFILE_DIR, 'Default', 'Preferences')
    try:
        if os.path.exists(prefs_file):
            with open(prefs_file, 'r', encoding='utf-8') as pf:
                prefs = json.load(pf)
            if prefs.get('profile', {}).get('exit_type') == 'Crashed':
                prefs['profile']['exit_type'] = 'Normal'
                prefs['profile']['exited_cleanly'] = True
                with open(prefs_file, 'w', encoding='utf-8') as pf:
                    json.dump(prefs, pf)
                log.info('Fixed Chrome profile exit_type to suppress restore dialog')
    except:
        pass

    service = ChromeService(ChromeDriverManager().install())
    label_driver = webdriver.Chrome(service=service, options=options)
    # Hide webdriver flag from JavaScript
    label_driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
        'source': 'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'
    })
    label_driver.set_window_size(1400, 900)
    log.info('Chrome opened with persistent profile + anti-detection')
    return label_driver


def safe_clear_and_type(element, text, driver=None):
    """Clear a field and enter text using varied methods to look human.
    Randomly picks between: char-by-char typing, clipboard paste,
    chunk typing, or JS value set — with inconsistent timing."""
    import random
    text = str(text)

    # Random pre-click behavior — sometimes click, sometimes tab into field
    if random.random() < 0.7:
        element.click()
    else:
        element.click()
        time.sleep(random.uniform(0.05, 0.15))
        element.click()  # Double-click to select existing text

    time.sleep(random.uniform(0.1, 0.6))

    # Clear field — vary the method
    clear_method = random.choice(['ctrl_a', 'triple_click', 'select_all'])
    if clear_method == 'ctrl_a':
        element.send_keys(Keys.CONTROL + 'a')
        time.sleep(random.uniform(0.03, 0.12))
        element.send_keys(Keys.DELETE)
    elif clear_method == 'triple_click':
        from selenium.webdriver.common.action_chains import ActionChains
        try:
            ActionChains(driver or label_driver).triple_click(element).perform()
            time.sleep(random.uniform(0.05, 0.15))
            element.send_keys(Keys.BACKSPACE)
        except:
            element.send_keys(Keys.CONTROL + 'a')
            element.send_keys(Keys.DELETE)
    else:
        element.send_keys(Keys.HOME)
        element.send_keys(Keys.SHIFT + Keys.END)
        time.sleep(random.uniform(0.03, 0.1))
        element.send_keys(Keys.DELETE)

    time.sleep(random.uniform(0.1, 0.5))

    # Pick an input method — weighted random
    # Short values (zip, numbers): mostly fast type or paste
    # Medium: mix of everything
    # Long: favor chunks or paste
    if len(text) <= 3:
        method = random.choices(['fast_type', 'paste', 'type'], weights=[50, 30, 20])[0]
    elif len(text) <= 8:
        method = random.choices(['type', 'fast_type', 'paste', 'chunks'], weights=[30, 30, 25, 15])[0]
    else:
        method = random.choices(['type', 'chunks', 'paste', 'fast_type'], weights=[25, 35, 25, 15])[0]

    if method == 'paste' and driver:
        # Clipboard paste — instant like a real copy-paste
        try:
            import subprocess as _sp
            _sp.run(['clip'], input=text.encode('utf-8'), check=True)
            time.sleep(random.uniform(0.1, 0.3))
            element.send_keys(Keys.CONTROL + 'v')
            log.debug(f'Pasted: {text}')
        except:
            # Fallback to typing
            for char in text:
                element.send_keys(char)
                time.sleep(random.uniform(0.02, 0.08))
    elif method == 'chunks':
        # Type in random-length chunks with pauses between
        i = 0
        while i < len(text):
            chunk_len = random.randint(2, min(6, len(text) - i))
            chunk = text[i:i+chunk_len]
            for char in chunk:
                element.send_keys(char)
                time.sleep(random.uniform(0.015, 0.06))
            # Pause between chunks like looking at source
            time.sleep(random.uniform(0.2, 0.7))
            i += chunk_len
    elif method == 'fast_type':
        # Quick confident typing — like you've typed this 100 times
        for char in text:
            element.send_keys(char)
            time.sleep(random.uniform(0.01, 0.04))
    else:
        # Normal varied typing with human quirks
        for i, char in enumerate(text):
            element.send_keys(char)
            if char == ' ':
                time.sleep(random.uniform(0.06, 0.25))
            elif char in '.,@-':
                time.sleep(random.uniform(0.08, 0.18))
            elif random.random() < 0.08:
                # Occasional long pause — looking at the screen
                time.sleep(random.uniform(0.3, 0.8))
            elif random.random() < 0.12:
                # Brief hesitation
                time.sleep(random.uniform(0.1, 0.25))
            else:
                # Normal keystroke — vary the base speed per field
                base = random.uniform(0.02, 0.07)
                time.sleep(base + random.uniform(-0.01, 0.03))

    # Verify what was typed matches — quick read-back check
    try:
        actual = element.get_attribute('value') or ''
        if actual.strip() != text.strip():
            log.warning(f'Verify mismatch: expected="{text}" got="{actual}" — retrying')
            # Clear and use direct JS to set the value as fallback
            element.clear()
            time.sleep(random.uniform(0.1, 0.2))
            if driver:
                driver.execute_script("""
                    var el = arguments[0];
                    var val = arguments[1];
                    var nativeSet = Object.getOwnPropertyDescriptor(
                        window.HTMLInputElement.prototype, 'value').set;
                    nativeSet.call(el, val);
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                """, element, text)
            else:
                element.send_keys(text)
            time.sleep(random.uniform(0.1, 0.3))
            actual2 = element.get_attribute('value') or ''
            if actual2.strip() == text.strip():
                log.info(f'Verify retry OK: "{text}"')
            else:
                log.warning(f'Verify retry still wrong: expected="{text}" got="{actual2}"')
    except:
        pass

    # Random post-field behavior
    post = random.random()
    if post < 0.3:
        time.sleep(random.uniform(0.1, 0.3))
    elif post < 0.5:
        time.sleep(random.uniform(0.4, 1.0))  # Longer pause sometimes
    else:
        time.sleep(random.uniform(0.15, 0.45))


def create_label_draft(ship_to, package):
    """
    Navigate to PirateShip, create a single label, fill in all fields,
    and leave it as a draft for manual review.

    Args:
        ship_to: dict with name, company, address, address2, city, state, zipcode, country, phone, email
        package: dict with length, width, height, weight_lbs, weight_oz
    """
    log.info(f'Creating label draft for: {ship_to.get("name")} in {ship_to.get("city")}, {ship_to.get("state")}')

    try:
        drv = get_or_create_browser()
    except Exception as e:
        log.error(f'Could not open Chrome: {e}')
        # Clipboard fallback
        try:
            import webbrowser, subprocess as _sp
            addr_lines = [ship_to.get('name', ''), ship_to.get('company', ''), ship_to.get('address', ''),
                          ship_to.get('address2', ''), f"{ship_to.get('city', '')}, {ship_to.get('state', '')} {ship_to.get('zipcode', '')}",
                          ship_to.get('phone', ''), ship_to.get('email', '')]
            _sp.run(['clip'], input='\n'.join(a for a in addr_lines if a).encode('utf-8'), check=True)
            webbrowser.open('https://ship.pirateship.com/ship/single')
            return {'success': False, 'error': 'Chrome failed to open. Address copied to clipboard.', 'fallback': True}
        except:
            pass
        return {'success': False, 'error': 'Chrome failed to open. Restart the bot.'}

    label_driver = drv
    try:
        # Navigate to the label form
        label_driver.get('https://ship.pirateship.com/ship/single')
        time.sleep(3)
        log.info(f'Navigated to PirateShip — URL: {label_driver.current_url}')

        # Check if login is needed (persistent profile should stay logged in)
        try:
            label_driver.find_element(By.CSS_SELECTOR, 'input[type="password"]')
            log.warning('Login page detected — log in manually in the Chrome window, then try again')
            return {'success': False, 'error': 'PirateShip needs login. Log in manually in the Chrome window that opened, then click Create Label again.'}
        except:
            pass  # No password field = already logged in

        # Dismiss cookie consent banner if present
        try:
            cookie_btns = label_driver.find_elements(By.XPATH,
                "//button[contains(text(),'Reject')] | //button[contains(text(),'Close Cookie')] | //button[contains(text(),'Accept')]")
            for btn in cookie_btns:
                if btn.is_displayed():
                    btn.click()
                    log.info('Dismissed cookie banner')
                    time.sleep(1)
                    break
        except:
            pass

        log.info(f'Current URL before form fill: {label_driver.current_url}')

        # Wait for the form to load — use broad selector (any text input or Get Rates button)
        WebDriverWait(label_driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="text"], input[type="tel"], button[type="submit"]'))
        )
        log.info('Form loaded')

        # Log ALL available inputs for debugging
        try:
            inputs = label_driver.find_elements(By.CSS_SELECTOR, 'input[type="text"], input[type="tel"], input[type="email"], input[type="number"]')
            for inp in inputs:
                nm = inp.get_attribute('name') or ''
                if nm:
                    log.info(f'  Input: name="{nm}"')
        except:
            pass

        # Fill fields using exact name attributes — with varied human-like behavior
        import random
        def fill_by_name(name_attr, value):
            if not value: return
            try:
                field = label_driver.find_element(By.CSS_SELECTOR, f'input[name="{name_attr}"]')
                if field.is_displayed():
                    # Random scroll jitter before some fields
                    if random.random() < 0.25:
                        label_driver.execute_script(f"window.scrollBy(0, {random.randint(-30, 30)})")
                        time.sleep(random.uniform(0.1, 0.3))
                    safe_clear_and_type(field, str(value), driver=label_driver)
                    # Vary post-field behavior
                    if random.random() < 0.6:
                        field.send_keys(Keys.ESCAPE)  # Dismiss autocomplete
                    elif random.random() < 0.5:
                        field.send_keys(Keys.TAB)  # Tab to next field
                    time.sleep(random.uniform(0.3, 1.5))  # Varied pause between fields
                    log.info(f'Filled {name_attr} = {value}')
                else:
                    log.warning(f'{name_attr} not visible')
            except Exception as e:
                # Try partial name match as fallback
                try:
                    short = name_attr.split('.')[-1]
                    fields = label_driver.find_elements(By.CSS_SELECTOR, 'input')
                    for f in fields:
                        n = f.get_attribute('name') or ''
                        if short.lower() in n.lower() and f.is_displayed():
                            safe_clear_and_type(f, str(value), driver=label_driver)
                            f.send_keys(Keys.ESCAPE)
                            time.sleep(random.uniform(0.3, 0.8))
                            log.info(f'Filled {n} = {value} (fuzzy match for {name_attr})')
                            return
                except:
                    pass
                log.warning(f'Could not fill {name_attr}')

        fill_by_name('shipToAddress.fullName', ship_to.get('name', ''))
        fill_by_name('shipToAddress.company', ship_to.get('company', ''))
        fill_by_name('shipToAddress.address1', ship_to.get('address', ''))
        fill_by_name('shipToAddress.address2', ship_to.get('address2', ''))
        fill_by_name('shipToAddress.city', ship_to.get('city', ''))
        fill_by_name('shipToAddress.regionCode', ship_to.get('state', ''))
        fill_by_name('shipToAddress.postcode', ship_to.get('zipcode', ''))
        log.info('Address fields filled')
        time.sleep(1)

        fill_by_name('shipToAddress.phone', ship_to.get('phone', ''))
        fill_by_name('shipToAddress.email', ship_to.get('email', ''))
        time.sleep(1)

        if package:
            # Scroll down to package section first
            try:
                label_driver.execute_script("window.scrollBy(0, 400)")
                time.sleep(0.5)
            except:
                pass
            fill_by_name('packagePreset.packageDetails.package.dimensionX', package.get('length', ''))
            fill_by_name('packagePreset.packageDetails.package.dimensionY', package.get('width', ''))
            fill_by_name('packagePreset.packageDetails.package.dimensionZ', package.get('height', ''))
            fill_by_name('packagePreset.packageDetails.package.weightPounds', package.get('weight_lbs', ''))
            fill_by_name('packagePreset.packageDetails.package.weightOunces', package.get('weight_oz', ''))
            log.info(f'Filled package dimensions: {package}')

        # Dismiss "Save address?" popup if it appeared
        try:
            no_thanks = label_driver.find_elements(By.XPATH,
                "//button[contains(text(),'No thanks')] | //button[contains(text(),'No Thanks')]")
            for btn in no_thanks:
                if btn.is_displayed():
                    btn.click()
                    log.info('Dismissed "Save address?" popup')
                    time.sleep(1)
                    break
        except:
            pass

        # Click "Get Rates" to save as draft
        time.sleep(1)
        try:
            get_rates_btn = label_driver.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
            label_driver.execute_script("arguments[0].scrollIntoView(true);", get_rates_btn)
            time.sleep(0.5)
            get_rates_btn.click()
            log.info('Clicked Get Rates — label saved as draft')
            time.sleep(3)

            # Dismiss "Save address?" popup if it appears after Get Rates
            try:
                no_thanks = label_driver.find_elements(By.XPATH,
                    "//button[contains(text(),'No thanks')] | //button[contains(text(),'No Thanks')]")
                for btn in no_thanks:
                    if btn.is_displayed():
                        btn.click()
                        log.info('Dismissed "Save address?" popup after Get Rates')
                        time.sleep(1)
                        break
            except:
                pass
        except Exception as btn_err:
            log.warning(f'Could not click Get Rates: {btn_err}')

        log.info('Label draft created on PirateShip')
        return {'success': True, 'message': 'Label draft created on PirateShip! Open PirateShip to review and finalize.'}

    except Exception as e:
        err_str = str(e)
        log.error(f'Label creation error: {err_str}')

        # Fallback: copy address to clipboard and open PirateShip in default browser
        try:
            import webbrowser
            addr_lines = [ship_to.get('name', '')]
            if ship_to.get('company'): addr_lines.append(ship_to['company'])
            addr_lines.append(ship_to.get('address', ''))
            if ship_to.get('address2'): addr_lines.append(ship_to['address2'])
            addr_lines.append(f"{ship_to.get('city', '')}, {ship_to.get('state', '')} {ship_to.get('zipcode', '')}")
            if ship_to.get('phone'): addr_lines.append(ship_to['phone'])
            if ship_to.get('email'): addr_lines.append(ship_to['email'])
            addr_text = '\n'.join(addr_lines)

            # Copy to Windows clipboard
            import subprocess as _sp
            _sp.run(['clip'], input=addr_text.encode('utf-8'), check=True)
            log.info('Address copied to clipboard as fallback')

            # Open PirateShip in default browser
            webbrowser.open('https://ship.pirateship.com/ship/single')
            log.info('Opened PirateShip in default browser')

            return {'success': False, 'error': 'Chrome automation failed. Address copied to clipboard — paste it into PirateShip (opened in your browser).', 'fallback': True}
        except Exception as fb_err:
            log.error(f'Fallback also failed: {fb_err}')

        return {'success': False, 'error': 'Chrome could not start. Check bot log for details.'}
    # NOTE: Don't quit label_driver — leave Chrome open so user can review/finalize


def create_return_label_draft(ship_from, ship_to, package):
    """
    Create a RETURN label on PirateShip.
    ship_from = client's info (used to match Ship From dropdown by company/name)
    ship_to = your return address (typed into Ship To fields)

    PirateShip's Ship From is a <select> dropdown of saved warehouse addresses
    (name="shipFromAddress.warehouseId"). The bot matches the client's company
    or name against the dropdown options and selects the best match.
    """
    client_name = ship_from.get('name', '')
    client_company = ship_from.get('company', '')
    log.info(f'Creating RETURN label: Ship From="{client_company or client_name}" → Ship To="{ship_to.get("name", "")}"')

    try:
        drv = get_or_create_browser()
    except Exception as e:
        log.error(f'Could not open Chrome: {e}')
        return {'success': False, 'error': 'Chrome failed to open. Restart the bot.'}

    try:
        # Navigate to the single shipment form
        drv.get('https://ship.pirateship.com/ship/single')
        time.sleep(3)
        log.info(f'Navigated to PirateShip — URL: {drv.current_url}')

        # Check if login is needed
        try:
            drv.find_element(By.CSS_SELECTOR, 'input[type="password"]')
            log.warning('Login page detected — log in manually')
            return {'success': False, 'error': 'PirateShip needs login. Log in manually.'}
        except:
            pass

        # Dismiss cookie consent banner
        try:
            cookie_btns = drv.find_elements(By.XPATH,
                "//button[contains(text(),'Reject')] | //button[contains(text(),'Close Cookie')] | //button[contains(text(),'Accept')]")
            for btn in cookie_btns:
                if btn.is_displayed():
                    btn.click()
                    time.sleep(1)
                    break
        except:
            pass

        # Wait for the form to load
        WebDriverWait(drv, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[type="text"], input[type="tel"], button[type="submit"]'))
        )
        log.info('Form loaded')

        import random
        def fill_by_name(name_attr, value):
            if not value: return
            try:
                field = drv.find_element(By.CSS_SELECTOR, f'input[name="{name_attr}"]')
                if field.is_displayed():
                    if random.random() < 0.25:
                        drv.execute_script(f"window.scrollBy(0, {random.randint(-30, 30)})")
                        time.sleep(random.uniform(0.1, 0.3))
                    safe_clear_and_type(field, str(value), driver=drv)
                    if random.random() < 0.6:
                        field.send_keys(Keys.ESCAPE)
                    elif random.random() < 0.5:
                        field.send_keys(Keys.TAB)
                    time.sleep(random.uniform(0.3, 1.5))
                    log.info(f'Filled {name_attr} = {value}')
                else:
                    log.warning(f'{name_attr} not visible')
            except Exception as e:
                try:
                    short = name_attr.split('.')[-1]
                    fields = drv.find_elements(By.CSS_SELECTOR, 'input')
                    for f in fields:
                        n = f.get_attribute('name') or ''
                        if short.lower() in n.lower() and f.is_displayed():
                            safe_clear_and_type(f, str(value), driver=drv)
                            f.send_keys(Keys.ESCAPE)
                            time.sleep(random.uniform(0.3, 0.8))
                            log.info(f'Filled {n} = {value} (fuzzy match for {name_attr})')
                            return
                except:
                    pass
                log.warning(f'Could not fill {name_attr}')

        # === STEP 1: Select "Create New Ship From Address" and fill client's address ===
        from_filled = False
        try:
            select_el = drv.find_element(By.CSS_SELECTOR, 'select[name="shipFromAddress.warehouseId"]')
            # Select "Create New Ship From Address" (value="0") via JavaScript
            drv.execute_script("""
                var sel = arguments[0];
                var nativeSet = Object.getOwnPropertyDescriptor(
                    window.HTMLSelectElement.prototype, 'value').set;
                nativeSet.call(sel, '0');
                sel.dispatchEvent(new Event('input', { bubbles: true }));
                sel.dispatchEvent(new Event('change', { bubbles: true }));
            """, select_el)
            log.info('Selected "Create New Ship From Address" from dropdown')
            time.sleep(2)  # Wait for the form to appear

            # Fill the Ship From address fields with the client's info
            sf_prefix = 'shipFromAddress.warehouse.originAddress.'
            fill_by_name(f'{sf_prefix}fullName', client_name)
            fill_by_name(f'{sf_prefix}company', client_company)
            fill_by_name(f'{sf_prefix}address1', ship_from.get('address', ''))
            fill_by_name(f'{sf_prefix}address2', ship_from.get('address2', ''))
            fill_by_name(f'{sf_prefix}city', ship_from.get('city', ''))

            # State is a <select> dropdown, not a text input
            client_state = ship_from.get('state', '')
            if client_state:
                try:
                    state_sel = drv.find_element(By.CSS_SELECTOR, f'select[name="{sf_prefix}regionCode"]')
                    drv.execute_script("""
                        var sel = arguments[0];
                        var val = arguments[1].toUpperCase();
                        var nativeSet = Object.getOwnPropertyDescriptor(
                            window.HTMLSelectElement.prototype, 'value').set;
                        nativeSet.call(sel, val);
                        sel.dispatchEvent(new Event('input', { bubbles: true }));
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                    """, state_sel, client_state)
                    log.info(f'Set Ship From state: {client_state}')
                    time.sleep(0.5)
                except Exception as se:
                    log.warning(f'Could not set Ship From state dropdown: {se}')

            fill_by_name(f'{sf_prefix}postcode', ship_from.get('zipcode', ''))
            fill_by_name(f'{sf_prefix}phone', ship_from.get('phone', ''))
            log.info(f'Ship From address filled: {client_name}, {client_company}')
            from_filled = True
            time.sleep(1)
        except Exception as e:
            log.error(f'Could not fill Ship From: {e}')
            import traceback
            log.error(traceback.format_exc())

        # === STEP 2: Fill Ship To with the RETURN address ===
        fill_by_name('shipToAddress.fullName', ship_to.get('name', ''))
        fill_by_name('shipToAddress.company', ship_to.get('company', ''))
        fill_by_name('shipToAddress.address1', ship_to.get('address', ''))
        fill_by_name('shipToAddress.address2', ship_to.get('address2', ''))
        fill_by_name('shipToAddress.city', ship_to.get('city', ''))
        fill_by_name('shipToAddress.regionCode', ship_to.get('state', ''))
        fill_by_name('shipToAddress.postcode', ship_to.get('zipcode', ''))
        fill_by_name('shipToAddress.phone', ship_to.get('phone', ''))
        fill_by_name('shipToAddress.email', ship_to.get('email', ''))
        log.info('Ship To (return address) filled')
        time.sleep(1)

        # Dismiss "Save address?" popup if it appears
        try:
            no_thanks = drv.find_elements(By.XPATH,
                "//button[contains(text(),'No thanks')] | //button[contains(text(),'No Thanks')]")
            for btn in no_thanks:
                if btn.is_displayed():
                    btn.click()
                    log.info('Dismissed "Save address?" popup')
                    time.sleep(1)
                    break
        except:
            pass

        # === STEP 3: Fill package dimensions ===
        if package:
            try:
                drv.execute_script("window.scrollBy(0, 400)")
                time.sleep(0.5)
            except:
                pass
            fill_by_name('packagePreset.packageDetails.package.dimensionX', package.get('length', ''))
            fill_by_name('packagePreset.packageDetails.package.dimensionY', package.get('width', ''))
            fill_by_name('packagePreset.packageDetails.package.dimensionZ', package.get('height', ''))
            fill_by_name('packagePreset.packageDetails.package.weightPounds', package.get('weight_lbs', ''))
            fill_by_name('packagePreset.packageDetails.package.weightOunces', package.get('weight_oz', ''))
            log.info(f'Filled package dimensions: {package}')

        # Dismiss any popup
        try:
            no_thanks = drv.find_elements(By.XPATH,
                "//button[contains(text(),'No thanks')] | //button[contains(text(),'No Thanks')]")
            for btn in no_thanks:
                if btn.is_displayed():
                    btn.click()
                    time.sleep(1)
                    break
        except:
            pass

        # === STEP 4: Click Get Rates ===
        time.sleep(1)
        try:
            get_rates_btn = drv.find_element(By.CSS_SELECTOR, 'button[type="submit"]')
            drv.execute_script("arguments[0].scrollIntoView(true);", get_rates_btn)
            time.sleep(0.5)
            get_rates_btn.click()
            log.info('Clicked Get Rates — return label saved as draft')
            time.sleep(3)

            # Dismiss popup after
            try:
                no_thanks = drv.find_elements(By.XPATH,
                    "//button[contains(text(),'No thanks')] | //button[contains(text(),'No Thanks')]")
                for btn in no_thanks:
                    if btn.is_displayed():
                        btn.click()
                        time.sleep(1)
                        break
            except:
                pass
        except Exception as btn_err:
            log.warning(f'Could not click Get Rates: {btn_err}')

        msg = 'Return label draft created!'
        if not from_filled:
            msg += ' WARNING: Could not fill Ship From address — uses default.'
        log.info(msg)
        return {'success': True, 'message': msg}

    except Exception as e:
        log.error(f'Return label error: {e}')
        return {'success': False, 'error': f'Return label failed: {str(e)}'}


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
        if label_driver:
            label_driver.current_url
            browser_ok = True
    except:
        pass
    return jsonify({
        'status': 'ready' if browser_ok else 'running',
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
    """Bot status — always ready since Chrome is opened per request."""
    return jsonify({
        'status': 'ready',
        'version': BOT_VERSION
    })


# ========== HEARTBEAT ==========
def start_heartbeat():
    """Send periodic heartbeat to Kassets server so it knows the bot is alive."""
    def heartbeat_loop():
        global label_driver
        while True:
            try:
                cfg = load_config()
                kassets_url = cfg.get('kassets_url', '').rstrip('/')
                bot_secret = cfg.get('bot_secret', '')
                if kassets_url and bot_secret:
                    import urllib.request
                    import urllib.error
                    # Check browser status
                    browser_alive = False
                    try:
                        if label_driver:
                            cur = label_driver.current_url
                            browser_alive = True
                        else:
                            log.warning('Browser check: label_driver is None')
                    except Exception as bex:
                        log.warning(f'Browser check failed: {bex}')
                    hb_data = {'secret': bot_secret, 'browser': browser_alive, 'version': BOT_VERSION}
                    # Include job result if we have one
                    if hasattr(start_heartbeat, '_job_result') and start_heartbeat._job_result:
                        hb_data['job_result'] = start_heartbeat._job_result
                        start_heartbeat._job_result = None
                    req = urllib.request.Request(
                        f'{kassets_url}/api/bot/heartbeat',
                        data=json.dumps(hb_data).encode('utf-8'),
                        headers={
                            'Content-Type': 'application/json',
                            'User-Agent': 'KassetsBot/1.0'
                        },
                        method='POST'
                    )
                    try:
                        resp = urllib.request.urlopen(req, timeout=10)
                        if resp.status == 200:
                            resp_data = json.loads(resp.read().decode('utf-8'))
                            # Check for pending job from server
                            # Handle reset command from server
                            if resp_data.get('command') == 'reset':
                                log.info('⚡ RESET command received from server — restarting Chrome...')
                                try:
                                    if label_driver:
                                        label_driver.quit()
                                except:
                                    pass
                                label_driver = None
                                import subprocess as _sp
                                try:
                                    _sp.run(['taskkill', '/f', '/im', 'chromedriver.exe'], capture_output=True)
                                    _sp.run(['taskkill', '/f', '/im', 'chrome.exe'], capture_output=True)
                                    time.sleep(2)
                                except:
                                    pass
                                try:
                                    drv = get_or_create_browser()
                                    drv.get('https://ship.pirateship.com/ship')
                                    log.info('Chrome restarted and navigated to PirateShip')
                                except Exception as re:
                                    log.error(f'Reset failed: {re}')
                                continue

                            if resp_data.get('job'):
                                job = resp_data['job']
                                job_type = job.get('type', 'label')
                                log.info(f'Received {job_type} job {job["id"]} from server')
                                # Process the job in a separate thread
                                def process_job(j):
                                    if j.get('type') == 'return':
                                        result = create_return_label_draft(j['ship_from'], j['ship_to'], j.get('package', {}))
                                    else:
                                        result = create_label_draft(j['ship_to'], j.get('package', {}))
                                    start_heartbeat._job_result = {
                                        'id': j['id'],
                                        'success': result.get('success', False),
                                        'message': result.get('message', ''),
                                        'error': result.get('error', '')
                                    }
                                    log.info(f'Job {j["id"]} done: {"success" if result.get("success") else "failed"}')
                                threading.Thread(target=process_job, args=(job,), daemon=True).start()
                            else:
                                log.info(f'Heartbeat OK (browser={browser_alive})')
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
            time.sleep(5)  # Poll every 5s so label jobs are picked up fast

    t = threading.Thread(target=heartbeat_loop, daemon=True)
    t.start()
    log.info('Heartbeat thread started')


# ========== MAIN ==========
if __name__ == '__main__':
    print(f"""
 =============================================
   Kassets PirateShip Label Bot v{BOT_VERSION}
 =============================================
   Opening Chrome and logging into PirateShip...
   Keep this running - Kassets sends labels.
   Labels are saved as DRAFTS for review.
 =============================================
    """)

    # Open Chrome and navigate to PirateShip on startup — retry up to 3 times
    chrome_ok = False
    for attempt in range(1, 4):
        try:
            log.info(f'Opening Chrome (attempt {attempt}/3)...')
            drv = get_or_create_browser()
            drv.get('https://ship.pirateship.com/ship')
            log.info('Chrome opened — navigating to PirateShip...')
            time.sleep(3)

            # Check if login is needed
            try:
                drv.find_element(By.CSS_SELECTOR, 'input[type="password"]')
                log.info('Login page detected — log in manually in the Chrome window')
                log.info('Chrome will stay open. Once logged in, the bot is ready.')
            except:
                log.info('Already logged into PirateShip — ready for labels!')

            # Dismiss cookie banner
            try:
                cookie_btns = drv.find_elements(By.XPATH,
                    "//button[contains(text(),'Reject')] | //button[contains(text(),'Close Cookie')] | //button[contains(text(),'Accept')]")
                for btn in cookie_btns:
                    if btn.is_displayed():
                        btn.click()
                        break
            except:
                pass
            chrome_ok = True
            break
        except Exception as e:
            log.error(f'Chrome attempt {attempt} failed: {e}')
            import traceback
            log.error(traceback.format_exc())
            if attempt < 3:
                log.info(f'Waiting {attempt * 3} seconds before retry...')
                time.sleep(attempt * 3)
    if not chrome_ok:
        log.warning('All Chrome attempts failed — Chrome will open on first Create Label request instead.')

    port = config.get('bot_port', 5555)
    start_heartbeat()
    log.info('=============================================')
    log.info('  READY TO GO - Bot is ready to create labels')
    log.info('=============================================')
    log.info(f'Bot API running on http://localhost:{port}')
    log.info(f'Set this URL and secret in Kassets Settings to connect.')

    app.run(host='0.0.0.0', port=port, debug=False)
