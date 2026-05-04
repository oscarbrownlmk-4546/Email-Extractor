import os.path
import base64
import re
from bs4 import BeautifulSoup
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# If modifying these scopes, delete the file token.json.
SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/spreadsheets'
]

# --- CONFIGURATION ---
# Replace with your actual Google Sheet ID
# You can find this in the URL of your Google Sheet:
# https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID_HERE/edit
SPREADSHEET_ID = 'YOUR_SPREADSHEET_ID_HERE'
# The range where you want to append data (e.g., Sheet1!A:D)
RANGE_NAME = 'Sheet1!A:D'
# The search query to filter emails (e.g., 'subject:"New Customer"' or 'from:noreply@example.com')
# Leave empty '' to process the most recent emails.
SEARCH_QUERY = ''
# Number of emails to process at a time
MAX_RESULTS = 10
# ---------------------

def get_service():
    """Authenticates and returns the Gmail and Sheets services."""
    creds = None
    # The file token.json stores the user's access and refresh tokens, and is
    # created automatically when the authorization flow completes for the first time.
    if os.path.exists('token.json'):
        creds = Credentials.from_authorized_user_file('token.json', SCOPES)
    # If there are no (valid) credentials available, let the user log in.
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                'credentials.json', SCOPES)
            creds = flow.run_local_server(port=0)
        # Save the credentials for the next run
        with open('token.json', 'w') as token:
            token.write(creds.to_json())

    gmail_service = build('gmail', 'v1', credentials=creds)
    sheets_service = build('sheets', 'v4', credentials=creds)
    return gmail_service, sheets_service

def extract_data_from_text(text):
    """
    Extracts Name, Email, Phone, and Address using Regular Expressions.
    NOTE: You may need to adjust these regex patterns based on the exact format of your emails.
    """
    # Extract Email
    email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', text)
    email = email_match.group(0) if email_match else "Not Found"

    # Extract Phone (basic US/International formats)
    phone_match = re.search(r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', text)
    phone = phone_match.group(0) if phone_match else "Not Found"

    # Extract Name (Assumes format like "Name: John Doe" or "Customer: John Doe")
    name_match = re.search(r'(?i)(?:Name|Customer):\s*([A-Za-z\s]+)', text)
    name = name_match.group(1).strip() if name_match else "Not Found"

    # Extract Address (Assumes format like "Address: 123 Main St...")
    address_match = re.search(r'(?i)Address:\s*(.+?)(?=\n|$)', text)
    address = address_match.group(1).strip() if address_match else "Not Found"

    return [name, email, phone, address]

def get_email_body(payload):
    """Extracts the plain text body from the email payload."""
    if 'parts' in payload:
        for part in payload['parts']:
            if part['mimeType'] == 'text/plain':
                data = part['body'].get('data')
                if data:
                    return base64.urlsafe_b64decode(data).decode('utf-8')
            elif part['mimeType'] == 'text/html':
                data = part['body'].get('data')
                if data:
                    html = base64.urlsafe_b64decode(data).decode('utf-8')
                    soup = BeautifulSoup(html, 'html.parser')
                    return soup.get_text(separator='\n')
    else:
        data = payload['body'].get('data')
        if data:
            if payload['mimeType'] == 'text/html':
                html = base64.urlsafe_b64decode(data).decode('utf-8')
                soup = BeautifulSoup(html, 'html.parser')
                return soup.get_text(separator='\n')
            else:
                return base64.urlsafe_b64decode(data).decode('utf-8')
    return ""

def main():
    try:
        gmail_service, sheets_service = get_service()

        print(f"Searching for emails with query: '{SEARCH_QUERY}'...")
        results = gmail_service.users().messages().list(userId='me', maxResults=MAX_RESULTS, q=SEARCH_QUERY).execute()
        messages = results.get('messages', [])

        if not messages:
            print('No messages found matching the query.')
            return

        print(f'Found {len(messages)} messages. Extracting data...')
        values_to_append = []
        
        for message in messages:
            msg = gmail_service.users().messages().get(userId='me', id=message['id'], format='full').execute()
            payload = msg['payload']
            
            body = get_email_body(payload)
            if body:
                extracted_data = extract_data_from_text(body)
                # Only append if we found at least an email or phone number
                if extracted_data[1] != "Not Found" or extracted_data[2] != "Not Found":
                    values_to_append.append(extracted_data)

        if values_to_append:
            print(f"Appending {len(values_to_append)} rows to Google Sheets...")
            body = {
                'values': values_to_append
            }
            result = sheets_service.spreadsheets().values().append(
                spreadsheetId=SPREADSHEET_ID, range=RANGE_NAME,
                valueInputOption='RAW', body=body).execute()
            print(f"Success! {result.get('updates').get('updatedCells')} cells appended to Google Sheet.")
        else:
            print("No relevant data (Email or Phone) found in the processed emails.")

    except HttpError as error:
        print(f'An API error occurred: {error}')
    except Exception as e:
        print(f'An unexpected error occurred: {e}')

if __name__ == '__main__':
    main()
