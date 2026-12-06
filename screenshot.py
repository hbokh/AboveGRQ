#
# screenshot.py
#
# kevinabrandon@gmail.com
#
# edit by simon@sandm.co.uk to use Chromedriver
# edit by scott@ladewig.com to work for either Selenium 4.3.0+ or older version originally used
# edit by hbokh
# - to use geckodriver
# - DesiredCapabilities.FIREFOX is deprecated in Selenium 4.3.0+
# - Fixed Nimbus experiment errors and PrivateBrowsingUtils errors (2026)

import os

for var in (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
):
    os.environ.pop(var, None)

import time
from configparser import ConfigParser

from selenium import webdriver
from selenium.common import exceptions as seleniumexceptions
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait

import datasource
import util

# Read the configuration file for this application.
parser = ConfigParser()
parser.read("config.ini")

# Assign AboveMe variables.
aboveme_image_width = int(parser.get("aboveme", "image_width"))
aboveme_image_height = int(parser.get("aboveme", "image_height"))
sleep_time = int(parser.get("aboveme", "sleep_time"))
wait_time = int(parser.get("aboveme", "wait_time"))
request_timeout = int(parser.get("aboveme", "request_timeout"))
driver_path = parser.get("apps", "driver_path")
browser_path = parser.get("apps", "browser_path")

# Using geckodriver with enhanced options to suppress console errors
options = webdriver.FirefoxOptions()
options.add_argument("--headless")

# Fix for Nimbus experiment "unknown featureId" console errors
# Disable all experiment-related features to suppress error messages
options.set_preference("app.normandy.enabled", False)
options.set_preference("app.normandy.api_url", "")
options.set_preference("app.shield.optoutstudies.enabled", False)
options.set_preference("nimbus.debug", False)

# Disable telemetry and data reporting to reduce console noise
options.set_preference("datareporting.healthreport.uploadEnabled", False)
options.set_preference("datareporting.policy.dataSubmissionEnabled", False)
options.set_preference("toolkit.telemetry.enabled", False)
options.set_preference("toolkit.telemetry.unified", False)
options.set_preference("browser.ping-centre.telemetry", False)

# Suppress console logging to reduce error output
options.set_preference("devtools.console.stdout.content", False)

# Additional preferences to prevent PrivateBrowsingUtils errors
options.set_preference("browser.privatebrowsing.autostart", False)

# Suppress specific Firefox warnings and errors in automation
options.set_preference("browser.tabs.remote.autostart", True)
options.set_preference("browser.tabs.remote.autostart.2", True)

# Firefox: no proxy
options.set_preference("network.proxy.type", 0)

# Check for Crop settings
if parser.has_section("crop"):
    do_crop = parser.getboolean("crop", "do_crop")
    crop_x = parser.getint("crop", "crop_x")
    crop_y = parser.getint("crop", "crop_y")
    crop_width = parser.getint("crop", "crop_width")
    crop_height = parser.getint("crop", "crop_height")
    if do_crop:
        try:
            from io import BytesIO

            from PIL import Image

            print("Will crop")
        except ImportError:
            print('Image manipulation module "Pillow" not found, cropping disabled')
            do_crop = False
else:
    do_crop = False

# Assign dump1090 variables.
g_request_timeout = float(parser.get("aboveme", "request_timeout"))


def create_firefox_driver():
    """
    Helper function to create a Firefox WebDriver instance with consistent settings.
    This centralizes the driver creation and ensures all instances use the same preferences.
    """
    # Create service object if driver_path is specified
    service = None
    if driver_path and driver_path.strip():
        service = Service(executable_path=driver_path)

    # Create driver with or without service
    if service:
        browser = webdriver.Firefox(service=service, options=options)
    else:
        browser = webdriver.Firefox(options=options)

    browser.set_window_size(aboveme_image_width, aboveme_image_height)
    browser.set_page_load_timeout(15)

    return browser


class AircraftDisplay:
    def __init__(self, url):
        self.url = url
        self.browser = None
        self.loadmap()

    def loadmap(self):
        raise NotImplementedError

    def reload(self):
        if self.browser:
            self.browser.quit()
        self.browser = None
        self.loadmap()

    def screenshot(self, name):
        """
        screenshot()
        Takes a screenshot of the browser
        """
        if do_crop:
            print("Cropping screenshot")
            # Grab screenshot rather than saving
            im = self.browser.get_screenshot_as_png()
            im = Image.open(BytesIO(im))

            # Crop to specifications
            im = im.crop((crop_x, crop_y, crop_width, crop_height))
            im.save(name)
        else:
            self.browser.save_screenshot(name)
        print(f"Success saving screenshot: {name}")
        return name

    def ClickOnAirplane(self, ident):
        raise NotImplementedError


class Dump1090Display(AircraftDisplay):
    def loadmap(self):
        """
        loadmap()
        Creates a browser object and loads the webpage.
        It sets up the map to the proper zoom level.

        Returns the browser on success, None on fail.
        """

        browser = create_firefox_driver()

        print(f"Getting web page {self.url}")
        browser.get(self.url)

        # Need to wait for the page to load
        timeout = g_request_timeout
        print("Waiting for page to load...")
        wait = WebDriverWait(browser, timeout)
        try:
            wait.until(EC.element_to_be_clickable((By.ID, "webinterface_link")))
        except seleniumexceptions.TimeoutException:
            util.error(
                f"Loading {self.url} timed out. Check that you're using the "
                "correct driver in the .ini file."
            )
            browser.save_screenshot("timeout.png")
            util.error("Saved screenshot at timeout.png")
            raise

        print("Reset map")
        resetbutton = browser.find_elements(
            By.XPATH, '//*[contains(@title,"Reset Map")]'
        )
        resetbutton[0].click()

        # Zoom in on the map. If you need more zoom, uncomment some of the zoomin.click().
        print("Zoom in")
        try:
            # First look for the Open Layers map zoom button.
            zoomin = browser.find_element(By.CLASS_NAME, "ol-zoom-in")
            # print("Zoom: ", zoomin)
        except seleniumexceptions.NoSuchElementException:
            # Doesn't seem to be Open Layers, so look for the Google
            # maps zoom button.
            zoomin = browser.find_elements(By.XPATH, '//*[@title="Zoom in"]')
            if zoomin:
                zoomin = zoomin[0]
        zoomin.click()
        zoomin.click()
        # zoomin.click()
        self.browser = browser

    # Screen capture only tracked plane
    # Image grabbed at time of alert not on preload

    def clickOnAirplane(self, hex):
        """
        clickOnAirplane()
        Clicks on the airplane with the name text, and then takes a screenshot
        """
        browser = create_firefox_driver()
        self.browser = browser

        try:
            url = f"{self.url}?icao={hex}"
            url += datasource.g_map_parameters
            print(f"Opening {url}")
            self.browser.get(url)
            try:
                time.sleep(wait_time)
                WebDriverWait(self.browser, request_timeout).until(
                    EC.presence_of_element_located((By.ID, "selected_icao"))
                )
            except (
                seleniumexceptions.TimeoutException,
                seleniumexceptions.NoSuchElementException,
            ) as err:
                print(f"Exception: {err}")
            if self.browser:
                time.sleep(wait_time)
                self.screenshot("screenshot.png")
                browser.quit()
            else:
                print("Could not find browser")
                return
        except (
            seleniumexceptions.WebDriverException,
            seleniumexceptions.TimeoutException,
        ) as err:
            print(f"Exception: {err}")
            if browser:
                browser.quit()
            return


class VRSDisplay(AircraftDisplay):
    def loadmap(self):
        """
        loadmap()
        Creates a browser object and loads the webpage.
        It sets up the map to the proper zoom level.

        Returns the browser on success, None on fail.
        """

        browser = create_firefox_driver()

        print(f"Getting web page {self.url}")
        browser.get(self.url)

        # Need to wait for the page to load
        timeout = g_request_timeout
        print("Waiting for page to load...")
        wait = WebDriverWait(browser, timeout)
        wait.until(EC.element_to_be_clickable((By.CLASS_NAME, "vrsMenu")))
        self.browser = browser

    def clickOnAirplane(self, text):
        """
        clickOnAirplane()
        Clicks on the airplane with the name text, and then takes a screenshot
        """
        try:
            aircraft = self.browser.find_element(By.XPATH, f"//tr[@id='{text}']")
            aircraft.click()
            time.sleep(
                0.5
            )  # if we don't wait a little bit the airplane icon isn't drawn.
            show_on_map = self.browser.find_element(By.LINK_TEXT, "Show on map")
            show_on_map.click()
            time.sleep(3.0)
            return self.screenshot("screenshot.png")
        except (
            seleniumexceptions.NoSuchElementException,
            seleniumexceptions.ElementNotInteractableException,
        ) as e:
            util.error(f"Unable to click on airplane: {e}'")
            return None
