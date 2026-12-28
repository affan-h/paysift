"""Analysis settings and the standard payment schema.

Every threshold the tests use lives here, so an auditor can see (and change)
exactly what drives each exception.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

# The standard structure every input file is mapped to.
# Required fields are the minimum needed to run the tests.
REQUIRED_FIELDS = ("vendor", "amount", "date")
OPTIONAL_FIELDS = (
    "payment_id",
    "invoice_number",
    "department",
    "contract",
    "reference",
    "payment_method",
    "description",
    "status",
)
STANDARD_FIELDS = REQUIRED_FIELDS + OPTIONAL_FIELDS

FIELD_DESCRIPTIONS = {
    "vendor": "Payee / vendor / claimant name",
    "amount": "Amount paid for this row (not a header total repeated on every line)",
    "date": "Payment, check or posting date",
    "payment_id": "Voucher, check or payment document number",
    "invoice_number": "Vendor invoice or claim number",
    "department": "Department, cost centre or business unit",
    "contract": "Contract number, blank if the payment had none",
    "reference": "PO or other reference",
    "payment_method": "ACH, check, wire, card...",
    "description": "Expense account or free-text description",
    "status": "Paid, cleared, void, cancelled...",
}


# Main tests point at one specific problem (paid twice, split, far too large).
# Supporting tests are weak on their own: plenty of normal payments are round numbers.
# A payment goes on the review list only if a main test flags it.
MAIN_TESTS = ("duplicate_exact", "duplicate_invoice", "duplicate_near", "duplicate_lookalike", "split_payment",
              "vendor_outlier")
SUPPORTING_TESTS = ("just_below_threshold", "new_vendor_large", "round_amount", "weekend_holiday",
                    "negative_amount", "name_variant")
MAIN_POINTS, SUPPORTING_POINTS = 2, 1
SEVERAL_SIGNALS = 3  # points: a payment flagged by a main test and at least one other test


class AnalysisConfig(BaseModel):
    """Settings for one analysis run. Defaults are deliberately conservative."""

    model_config = ConfigDict(validate_default=True)  # 10_000 becomes 10000.0 for float fields

    approval_threshold: float = Field(
        10_000,
        description=(
            "Approval / purchasing limit that splitting would try to avoid. "
            "Public datasets rarely state one, so this is an assumption the "
            "user should set to their organisation's real limit."
        ),
    )
    materiality: float = Field(
        1_000, description="Ignore look-alike vendor payments and outliers below this amount."
    )
    near_duplicate_min: float = Field(250, description="Ignore near-duplicates below this amount.")
    invoice_amount_tolerance: float = Field(
        0.05, description="A repeated invoice number counts only if the two amounts are within this share of each other."
    )
    near_duplicate_days: int = Field(30, description="Window for same vendor + same amount.")
    split_window_days: int = Field(5, description="Window for split-payment grouping (days after the first part).")
    split_min_fraction: float = Field(
        0.25, description="Split parts must each be at least this share of the threshold."
    )
    split_max_probability: float = Field(
        0.005, description="Flag a group of payments only if chance alone would produce it less often than this."
    )
    just_below_band: float = Field(0.05, description="'Just below' = within 5% under the threshold.")
    just_below_min_count: int = Field(2, description="Vendor needs this many just-below payments.")
    round_amount_unit: float = Field(1_000, description="Round amount = exact multiple of this.")
    round_amount_min: float = Field(5_000, description="Only flag round amounts at least this large.")
    outlier_min_history: int = Field(10, description="Vendor needs this many payments for outlier test.")
    outlier_z: float = Field(3.5, description="Modified z-score cut-off (Iglewicz & Hoaglin).")
    new_vendor_grace_days: int = Field(
        60, description="Vendors first seen in this many days after the data starts are not 'new'."
    )
    new_vendor_percentile: float = Field(
        0.95, description="'Large' first payment = above this percentile of all payments."
    )
    name_similarity: float = Field(92, description="Fuzzy similarity (0-100) for name variants.")
    standing_price_days: int = Field(
        3, description="An amount paid to a vendor on this many different days is a standing price, not a duplicate."
    )
    normal_day_share: float = Field(
        0.5, description="A weekend or holiday this busy, compared with a typical day, is a normal payment run."
    )
