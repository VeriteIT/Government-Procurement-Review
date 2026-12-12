"""Selenium browser set-up."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service


def make_driver(
    download_dir: str | Path,
    headless: bool = True,
    user_agent: str = "",
    page_timeout: int = 45,
) -> webdriver.Chrome:
    """Start Chrome.

    Selenium 4 finds or downloads a matching chromedriver by itself, so a
    normal Chrome installation is all that is needed. Set CHROME_BINARY and
    CHROMEDRIVER to force specific executables (for example on a server).
    """
    download_dir = Path(download_dir).resolve()
    download_dir.mkdir(parents=True, exist_ok=True)

    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1400,1000")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--lang=en-GB")
    if user_agent:
        options.add_argument(f"--user-agent={user_agent}")
    options.add_experimental_option(
        "prefs",
        {
            "download.default_directory": str(download_dir),
            "download.prompt_for_download": False,
            "plugins.always_open_pdf_externally": True,
            "profile.default_content_setting_values.automatic_downloads": 1,
        },
    )
    binary = os.environ.get("CHROME_BINARY")
    if binary:
        options.binary_location = binary

    driver_path = os.environ.get("CHROMEDRIVER")
    if driver_path and not shutil.which(driver_path) and not Path(driver_path).exists():
        raise FileNotFoundError(f"CHROMEDRIVER points to a missing file: {driver_path}")
    service = Service(executable_path=driver_path) if driver_path else Service()

    driver = webdriver.Chrome(options=options, service=service)
    driver.set_page_load_timeout(page_timeout)
    return driver
