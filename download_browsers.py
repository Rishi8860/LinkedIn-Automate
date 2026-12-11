"""Download the Playwright Chromium browser for the portable build.

Run once after unpacking the portable app if Chromium is not installed yet:
    download_browsers.exe install chromium
"""

from playwright.__main__ import main

if __name__ == "__main__":
    main()
