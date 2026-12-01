"""The fixed 5x5 floor."""

COLUMNS = "ABCDE"
ROWS = range(1, 6)
TRANSFER_CODE = "A1"
ALL_CODES = [f"{column}{row}" for row in ROWS for column in COLUMNS]
STORAGE_CODES = [code for code in ALL_CODES if code != TRANSFER_CODE]
STORAGE_CAPACITY = len(STORAGE_CODES)
