"""
Builds the FICTIONAL sample lease documents in samples/leases/ that the
extraction is tested against. Every party, building and figure is made up;
each page says so. The correct answer for every field is in
samples/leases/expected.json, which is what makes accuracy measurable.

Run: python samples/make_samples.py   (needs the dev extras: reportlab, Pillow)
"""
import subprocess
import tempfile
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).parent / "leases"
NOTICE = "FICTIONAL SAMPLE DOCUMENT FOR SOFTWARE TESTING - NOT A REAL OFFER. All names and figures are invented."

KING_ST = ("Offer to Lease", [
    ("Landlord", "Northbridge Realty Holdings Inc."),
    ("Tenant", "Sample Tenant Ltd."),
    ("Premises", "Suite 1400, Harbourline Centre, King Street West, Toronto, Ontario."),
    ("Area", "The Rentable Area of the Premises is 10,000 square feet. The Usable Area of the Premises is 8,500 square feet."),
    ("Currency", "All amounts in this Offer are in Canadian dollars."),
    ("Term", "Ten (10) years, commencing on the Commencement Date."),
    ("Basic Rent", "$30.00 per square foot of Rentable Area per annum, net, payable in equal monthly instalments in advance on the first day of each month."),
    ("Rent Escalation", "Basic Rent shall increase by three percent (3%) on each anniversary of the Commencement Date."),
    ("Additional Rent", "The Tenant shall pay its proportionate share of Operating Costs and Realty Taxes, estimated for the first lease year at $18.00 per square foot of Rentable Area per annum. The Landlord estimates that Additional Rent will increase by approximately 2.5% per annum."),
    ("Free Rent", "Basic Rent shall be abated for the first four (4) months of the Term. In addition, both Basic Rent and Additional Rent shall be abated for months 61 and 62 of the Term."),
    ("Tenant Allowance", "The Landlord shall provide a tenant improvement allowance of $50.00 per square foot of Rentable Area towards the Tenant's Work."),
    ("Early Termination", "The Tenant may terminate this Lease effective on or after the last day of the 60th month of the Term, upon nine (9) months' prior written notice and payment of a termination fee of $150,000."),
])

BAY_ST = ("Summary of Terms", [
    ("Landlord", "Lakeview Commerce Place Ltd."),
    ("Premises", "Floor 22, Lakeview Commerce Place, Bay Street, Toronto, Ontario."),
    ("Rentable Area", "8,000 square feet."),
    ("Usable Area", "7,000 square feet."),
    ("Currency", "Canadian dollars."),
    ("Term", "60 months."),
    ("Gross Rent", "$52.00 per square foot of Rentable Area per annum, full service gross, inclusive of Operating Costs and Realty Taxes for the 2027 Base Year. Payable monthly in advance."),
    ("Base Year", "The Landlord's estimate of 2027 Operating Costs and Realty Taxes is $19.50 per square foot. The Tenant shall pay its proportionate share of any increase over the Base Year."),
    ("Rent Increases", "Gross Rent shall increase by $1.00 per square foot per annum on each anniversary of the Commencement Date."),
    ("Rent-Free Period", "The Tenant shall receive three (3) months of net rent free at the start of the Term."),
    ("Improvement Allowance", "The Landlord shall contribute a fixed allowance of $200,000 towards the Tenant's leasehold improvements."),
])

GURUGRAM = ("Term Sheet - Commercial Office Space", [
    ("Lessor", "Aravali Tech Parks Pvt. Ltd."),
    ("Lessee", "Sample Tenant India Pvt. Ltd."),
    ("Premises", "8th Floor, Tower B, Aravali Business Park, Golf Course Road, Gurugram, Haryana."),
    ("Super Built-up Area", "20,000 sq. ft. (chargeable area)."),
    ("Carpet Area", "14,000 sq. ft."),
    ("Currency", "Indian Rupees (INR)."),
    ("Lease Term", "9 years from the Rent Commencement Date."),
    ("Lock-in Period", "36 months for the Lessee. After the lock-in, the Lessee may terminate by giving 3 months' written notice."),
    ("Monthly Rent", "Rs. 125 per sq. ft. per month on the Super Built-up Area, payable quarterly in advance."),
    ("Escalation", "15% on the last paid rent every 3 years."),
    ("CAM Charges", "Rs. 20 per sq. ft. per month on the Super Built-up Area, payable separately, escalating at 5% per annum."),
    ("Security Deposit", "Interest-free refundable security deposit equivalent to 6 months' rent, refundable on expiry of the lease."),
])


def build_pdf(path: Path, title: str, rows) -> None:
    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    story = [Paragraph(f"<i>{NOTICE}</i>", styles["Normal"]), Spacer(1, 12),
             Paragraph(title, styles["Title"]), Spacer(1, 6)]
    table = Table([[Paragraph(f"<b>{k}</b>", body), Paragraph(v, body)] for k, v in rows],
                  colWidths=[1.7 * inch, 5.0 * inch])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LINEBELOW", (0, 0), (-1, -1), 0.25, "#999999"),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(table)
    SimpleDocTemplate(str(path), pagesize=LETTER, title=title).build(story)


def make_scanned_copy(source: Path, target: Path) -> None:
    """Render each page to a picture, tilt it slightly and add grain, then
    save the pictures as a PDF - which, like a real scan, has no text layer."""
    from PIL import Image, ImageChops, ImageFilter

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", "150", "-gray", "-png", str(source), f"{tmp}/page"], check=True)
        pages = []
        for png in sorted(Path(tmp).glob("page*.png")):
            img = Image.open(png).convert("L").rotate(0.8, expand=True, fillcolor=255)
            # Grain: mostly white, with light-grey specks. ImageChops.darker keeps the darker
            # pixel of the two images, so the text stays black and only the background gets grain.
            noise = Image.effect_noise(img.size, 40).point(lambda v: 255 if v > 70 else 205)
            img = ImageChops.darker(img, noise).filter(ImageFilter.GaussianBlur(0.5))
            pages.append(img.convert("RGB"))
        pages[0].save(target, save_all=True, append_images=pages[1:], resolution=150)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for name, (title, rows) in {"king-st-net-offer": KING_ST, "bay-st-gross-term-sheet": BAY_ST,
                                "gurugram-term-sheet": GURUGRAM}.items():
        build_pdf(OUT / f"{name}.pdf", title, rows)
    make_scanned_copy(OUT / "gurugram-term-sheet.pdf", OUT / "gurugram-term-sheet-scanned.pdf")
    print("Wrote", ", ".join(p.name for p in sorted(OUT.glob("*.pdf"))))
