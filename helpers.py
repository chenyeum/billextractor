import os
import re
from io import BytesIO
from datetime import datetime
import pandas as pd
from pypdf import PdfReader



# ============================================================
# PDF TEXT EXTRACTION
# ============================================================

def get_pdf_text(pdf_file):
    """
    Extract raw text from a PDF file.

    Supports:
    - Local file paths (string)
    - Streamlit UploadedFile objects
    """

    if hasattr(pdf_file, "read") and not isinstance(pdf_file, str):
        # Streamlit UploadedFile
        pdf_reader = PdfReader(BytesIO(pdf_file.read()))
    else:
        # Local file path
        pdf_reader = PdfReader(pdf_file)

    text = ""
    for page in pdf_reader.pages:
        extracted = page.extract_text()
        if extracted:
            text += extracted + "\n"

    return text



# ============================================================
# BILL FIELD EXTRACTION HELPERS
# ============================================================

def _find_account_name(text: str) -> str:
    """
    Extract the account name (usually an uppercase entity name).
    """
    match = re.search(r"(?m)^([A-Z0-9 ].*(?:LLC|INC|CORP))$", text)
    if match:
        return match.group(1).strip()

    # fallback: choose the longest ALL CAPS line
    lines = [line.strip() for line in text.splitlines() if line.strip().isupper()]
    return max(lines, key=len) if lines else ""


def _find_service_address(text: str) -> str:
    """
    Extract service address, e.g. "Service: 164 NE 9TH ST".
    """
    match = re.search(r"Service:\s*([^\n]+)", text)
    return match.group(1).strip() if match else ""


def _find_account_number(text: str) -> str:
    """
    Extract the MDWS account number.
    """
    match = re.search(r"Account\s*Number:\s*([0-9]+)", text)
    return match.group(1) if match else ""


def _find_month_year(text: str) -> str:
    """
    Extract Month/Year using the START date ("From").

    Returns format "MM/YYYY".
    """

    match = re.search(r"From\s+(\d{2}/\d{2}/\d{2})\s+To", text)
    if not match:
        match = re.search(r"From\s+(\d{2}/\d{2}/\d{2})", text)
    if not match:
        match = re.search(r"(\d{2}/\d{2}/\d{2})\s+\d{2}/\d{2}/\d{2}", text)

    if not match:
        return ""

    start_date = match.group(1)
    dt = datetime.strptime(start_date, "%m/%d/%y")
    return dt.strftime("%m/%Y")



# ============================================================
# METER USAGE EXTRACTION (SUPPORTS MULTIPLE METERS)
# ============================================================

def _find_all_meter_gallons(text: str) -> int:
    """
    Extract gallons from all meters in the bill.
    Automatically deduplicates rows to avoid double counting.
    """

    pattern = re.compile(
        r"(\d{2}/\d{2}/\d{2})\s+"     # From date
        r"(\d{2}/\d{2}/\d{2})\s+"     # To date
        r"(\d+)\s+"                   # Meter number
        r"(\d+)\s+"                   # Days
        r"(\d+)\s+"                   # Prior reading
        r"(\d+)\s+"                   # Current reading
        r"(\d+)\s+"                   # CCF
        r"(\d+)"                      # Gallons
    )

    seen = set()
    total = 0

    for m in pattern.finditer(text):
        key = (m.group(1), m.group(2), m.group(3), m.group(7), m.group(8))
        if key in seen:
            continue
        seen.add(key)
        total += int(m.group(8))

    return total



# ============================================================
# COST EXTRACTION (WATER + OPTIONAL SEWER)
# ============================================================

def _find_cost(text: str, regex: str):
    """
    Extract all monetary values matching `regex`.
    Returns:
        float total, or None if not found.
    """
    matches = re.findall(regex, text)
    if not matches:
        return None
    return sum(float(x.replace(",", "")) for x in matches)



def parse_bill_text(text: str) -> dict:
    """
    Parse a water/sewer bill and extract all key fields.

    Supports:
    - Water-only bills
    - Water + Sewer bills
    - Multi-meter bills
    """

    account_name = _find_account_name(text)
    service_address = _find_service_address(text)
    account_number = _find_account_number(text)

    month_year = _find_month_year(text)

    # Usage
    total_gallons = _find_all_meter_gallons(text)
    water_tgal = total_gallons / 1000.0

    # ---------------------------
    # WATER COST
    # ---------------------------
    water_charges = _find_cost(text, r"Water Charges Subtotal\s*\$?\s*([0-9,]+\.\d{2})")
    water_fees = _find_cost(text, r"Water Fees and Taxes Subtotal\s*\$?\s*([0-9,]+\.\d{2})")

    if water_charges is None and water_fees is None:
        water_cost = ""
    else:
        water_cost = (water_charges or 0) + (water_fees or 0)

    # ---------------------------
    # SEWER COST (optional)
    # ---------------------------
    sewer_charges = _find_cost(text, r"Sewer Charges Subtotal\s*\$?\s*([0-9,]+\.\d{2})")
    sewer_fees = _find_cost(text, r"Sewer Fees Subtotal\s*\$?\s*([0-9,]+\.\d{2})")

    if sewer_charges is None and sewer_fees is None:
        sewer_cost = ""
        sewer_gal = ""
    else:
        sewer_cost = (sewer_charges or 0) + (sewer_fees or 0)
        sewer_gal = total_gallons

    return {
        "Account Name": account_name,
        "Service Address": service_address,
        "Account Number": account_number,
        "Month/Year": month_year,
        "Water Amount (Tgal)": water_tgal,
        "Sewer Amount (Gal)": sewer_gal,
        "Water Cost": water_cost,
        "Sewer Cost": sewer_cost,
    }



# ============================================================
# OPTIONAL AUTO-RENAME (LOCAL + UPLOADEDFILE SUPPORTED)
# ============================================================

def rename_pdf_file(pdf_input, month_year: str):
    """
    Rename a PDF file based on the extracted Month/Year (MM/YYYY -> YYYY-MM.pdf).

    Supports:
    - Local file paths (rename in place)
    - Streamlit UploadedFile (saved into ./renamed_pdfs/)
    """

    if not month_year:
        return pdf_input

    mm, yyyy = month_year.split("/")
    new_filename = f"{yyyy}-{mm}.pdf"

    # Case 1: Local file path (string)
    if isinstance(pdf_input, str):
        folder = os.path.dirname(pdf_input)
        new_path = os.path.join(folder, new_filename)

        base, ext = os.path.splitext(new_filename)
        counter = 1
        while os.path.exists(new_path):
            new_path = os.path.join(folder, f"{base}_{counter}{ext}")
            counter += 1

        try:
            os.rename(pdf_input, new_path)
            return new_path
        except Exception:
            return pdf_input

    # Case 2: UploadedFile (Streamlit)
    folder = "./renamed_pdfs"
    os.makedirs(folder, exist_ok=True)

    new_path = os.path.join(folder, new_filename)

    base, ext = os.path.splitext(new_filename)
    counter = 1
    while os.path.exists(new_path):
        new_path = os.path.join(folder, f"{base}_{counter}{ext}")
        counter += 1

    with open(new_path, "wb") as f:
        f.write(pdf_input.getbuffer())

    return new_path



# ============================================================
# MAIN: PROCESS MULTIPLE PDF FILES
# ============================================================

def create_docs(user_pdf_list, rename_enabled=False):
    """
    Process multiple PDF files and produce a DataFrame.

    Parameters
    ----------
    user_pdf_list : list
        List of PDF file paths or UploadedFile objects.
    rename_enabled : bool
        If True, rename files based on extracted Month/Year.

    Returns
    -------
    pandas.DataFrame
        Sorted bill data.
    """

    rows = []

    for pdf in user_pdf_list:
        text = get_pdf_text(pdf)
        row = parse_bill_text(text)

        # Optional auto-renaming
        if rename_enabled:
            renamed_path = rename_pdf_file(pdf, row["Month/Year"])
        else:
            renamed_path = pdf if isinstance(pdf, str) else "Not renamed"

        row["Renamed File"] = renamed_path
        rows.append(row)

    df = pd.DataFrame(rows)

    # Sort by month
    if "Month/Year" in df.columns:
        df["sort_key"] = pd.to_datetime(df["Month/Year"], format="%m/%Y", errors="coerce")
        df = df.sort_values("sort_key").drop(columns=["sort_key"])

    return df.reset_index(drop=True)
