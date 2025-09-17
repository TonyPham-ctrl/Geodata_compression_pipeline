from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
import time
import os

# SIMPLE SCRIPT TO SELECT "THE INTRO ONE" ONLY
INTRO_ONE_ID = "de4de845-183e-40b1-b4fa-d3a1fda5e8a4"

chrome_options = Options()
temp_dir = os.path.join(os.getcwd(), "temp_selenium_cache")
chrome_options.add_argument(f"--user-data-dir={temp_dir}")


while True:
    driver = webdriver.Chrome(options=chrome_options)
    try:
        print("=== UPLOADING TO 'THE INTRO ONE' COMPETITION ===")
        print(f"Target Competition ID: {INTRO_ONE_ID}")
        # Step 1: Navigate to dashboard
        driver.get("https://my.titan.maptek.cloud/Dashboard")
        time.sleep(3)
        # Step 2: Find and upload file
        print("Looking for file input...")
        file_input = driver.find_element(By.CSS_SELECTOR, 'input[type="file"]')
        file_path = os.path.abspath("debug.exe")
        file_input.send_keys(file_path)
        print(f"Uploaded: {file_path}")
        time.sleep(2)
        # Step 3: Click Upload Entry to load competitions
        print("Looking for Upload Entry button...")
        all_buttons = driver.find_elements(By.TAG_NAME, "button")
        for button in all_buttons:
            button_text = button.text or ""
            if "upload" in button_text.lower():
                print(f"Clicking: '{button_text}'")
                button.click()
                break
        # Step 4: Wait for competitions to load
        print("Waiting for competitions to load...")
        time.sleep(5)
        # Step 5: List all competitions and select ONLY "The Intro One"
        checkboxes = driver.find_elements(By.CSS_SELECTOR, 'input[name="CompetitionIds"]')
        print(f"Found {len(checkboxes)} competitions:")
        selected_competition = None
        for i, cb in enumerate(checkboxes):
            value = cb.get_attribute('value')
            try:
                parent = cb.find_element(By.XPATH, "./parent::label")
                name = parent.find_element(By.CSS_SELECTOR, '.competition-name strong').text
            except:
                name = "Unknown"
            is_selected = cb.is_selected()
            print(f"  {i+1}. {name}: {value} (Selected: {is_selected})")
            # Clear any existing selections first
            if is_selected:
                print(f"    -> Deselecting {name}")
                cb.click()
                time.sleep(1)
            # Select ONLY "The Intro One"
            if value == INTRO_ONE_ID and name == "The Intro One":
                print(f"    -> Selecting 'The Intro One' (ID: {value})")
                cb.click()
                time.sleep(1)
                selected_competition = name
        # Step 6: Verify selection and check styling
        print("\nVerifying selection and styling:")
        for cb in driver.find_elements(By.CSS_SELECTOR, 'input[name="CompetitionIds"]'):
            value = cb.get_attribute('value')
            try:
                parent = cb.find_element(By.XPATH, "./parent::label")
                name = parent.find_element(By.CSS_SELECTOR, '.competition-name strong').text
                # Check the order span styling
                order_spans = parent.find_elements(By.CSS_SELECTOR, '.competition-order')
                for span in order_spans:
                    classes = span.get_attribute('class')
                    style = span.get_attribute('style')
                    text = span.text
                    print(f"    Order span: class='{classes}', style='{style}', text='{text}'")
            except:
                name = "Unknown"
            if cb.is_selected():
                print(f"✓ SELECTED: {name} ({value})")
        # Step 7: Submit
        if selected_competition:
            print(f"\nSubmitting entry for: {selected_competition}")
            time.sleep(2)
            submit_buttons = driver.find_elements(By.CSS_SELECTOR, 'button[type="submit"], input[type="submit"]')
            for btn in submit_buttons:
                if btn.is_displayed() and btn.is_enabled():
                    btn.click()
                    print("Submitted!")
                    break
            time.sleep(5)
            print("Upload process completed")
        else:
            print("ERROR: No competition was selected")
    finally:
        driver.quit()
        print("Waiting 10 seconds before next run...")
        time.sleep(10)