"""Opera PDF debug — ham metni göster"""
import sys
import pdfplumber

path = r"C:\Users\pc\Downloads\History and Forecast.PDF"
if len(sys.argv) > 1:
    path = sys.argv[1]

with pdfplumber.open(path) as pdf:
    for i, page in enumerate(pdf.pages):
        text = page.extract_text() or ""
        print(f"\n=== SAYFA {i+1} ===")
        for j, line in enumerate(text.splitlines()):
            print(f"{j:3d}: {repr(line)}")
        if i >= 1:
            break  # ilk 2 sayfa yeter
